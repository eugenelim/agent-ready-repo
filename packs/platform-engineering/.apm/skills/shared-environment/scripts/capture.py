"""Record a frozen metadata plan using the profile's observer credentials."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aws_adapter as aws
import capture_verify
import envlib as e

Report = e.Report


def load_plan(path):
    raw = e.read_bytes(e.safe_path(path))
    plan = e.load_json_line(raw)
    if (
        type(plan.get("format")) is not int
        or plan["format"] != 1
        or not isinstance(plan.get("environment"), str)
        or not plan["environment"].strip()
        or not isinstance(plan.get("steps"), list)
        or len(plan["steps"]) > 200
        or "expectations_sha256" in plan
        and (
            not isinstance(plan["expectations_sha256"], str)
            or not re.fullmatch("[0-9a-fA-F]{64}", plan["expectations_sha256"])
        )
    ):
        raise ValueError("invalid input")
    return plan, raw


def plan_check(plan):
    r = Report(info={"refusals": []})
    for step in plan["steps"]:
        ok, reason = aws.check_step(step)
        if not ok:
            label = step.get("label") if isinstance(step, dict) else None
            r.info["refusals"].append({
                "label": label if isinstance(label, str) and len(label) <= 80 else None,
                "reason": reason,
            })
    if r.info["refusals"]:
        r.errors.append("plan refused")
    return r


def exclusive(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400)
    with os.fdopen(fd, "wb") as stream:
        os.fchmod(stream.fileno(), 0o400)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def plan_freeze(path, out, expectations_seal=None):
    plan, _ = load_plan(path)
    r = plan_check(plan)
    if not r.ok:
        return r
    digest = plan.get("expectations_sha256")
    if digest:
        if expectations_seal is None or not e.verify_seal(expectations_seal).ok:
            raise ValueError("invalid input")
        root = e.safe_path(expectations_seal)
        if not any(
            p.is_file() and not p.is_symlink() and e.sha256_hex(e.read_bytes(p)) == digest.lower()
            for p in root.iterdir()
        ):
            raise ValueError("invalid input")
    raw = e.canonical(plan) + b"\n"
    exclusive(out, raw)
    r.info["sha256"] = e.sha256_hex(raw)
    return r


STDOUT_LIMIT = e.CAPTURE_STDOUT_LIMIT
STDERR_LIMIT = 16 << 20
# Only the CLI's own `Response headers:` log record is read, never the response body that follows
# it in the same stream, and only values shaped like an AWS request ID (a UUID, or 16 to 24
# upper-case letters and digits).
HEADERS_LINE = re.compile(
    r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} - [\w.-]+ - [\w.]+"
    r" - DEBUG - Response headers: (\{.*\})$",
    re.M,
)
REQUEST_ID = re.compile(
    r"""['"](?i:x-amzn-requestid|x-amz-request-id)['"]\s*:\s*['"]([0-9a-fA-F]{8}-[0-9a-fA-F]{4}"""
    r"""-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[A-Z0-9]{16,24})['"]"""
)


class OutputLimit(Exception):
    """A call wrote more than its byte limit to stdout or stderr."""


def request_ids(stderr):
    """The AWS request IDs, in order, from a debug stream. Nothing else from the stream is kept."""
    text = stderr.decode("utf-8", "replace")
    return [i[1] for line in HEADERS_LINE.finditer(text) for i in REQUEST_ID.finditer(line[1])][
        :200
    ]


def _kill_group(proc):
    """Signal the CLI's whole process group: it may have started a credential helper that outlives
    it."""
    with contextlib.suppress(OSError):
        # a live helper keeps the group id reserved, so it cannot name another group
        os.killpg(proc.pid, 9)


def _reap(proc):
    _kill_group(proc)
    proc.wait()


def default_executor(argv, env, timeout):
    """Run argv with both pipes held in memory under a byte limit; raise OutputLimit over it."""
    import selectors
    import time

    deadline = time.monotonic() + timeout
    proc = subprocess.Popen(
        argv,
        shell=False,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    bufs, limits = (
        {proc.stdout: bytearray(), proc.stderr: bytearray()},
        {proc.stdout: STDOUT_LIMIT, proc.stderr: STDERR_LIMIT},
    )
    sel = selectors.DefaultSelector()
    for stream in bufs:
        sel.register(stream, selectors.EVENT_READ)
    try:
        ended = False
        while sel.get_map():
            left = deadline - time.monotonic()
            if left <= 0:
                return 124, b"", b"", True
            if not ended and proc.poll() is not None:
                ended = True
                # the CLI has exited: a helper still holding the pipes must not turn the call into
                # a timeout
                _kill_group(proc)
            for key, _ in sel.select(min(left, 0.2)):
                chunk = os.read(key.fileobj.fileno(), 1 << 16)
                if not chunk:
                    sel.unregister(key.fileobj)
                    continue
                bufs[key.fileobj] += chunk
                if len(bufs[key.fileobj]) > limits[key.fileobj]:
                    raise OutputLimit()
        proc.wait(timeout=max(deadline - time.monotonic(), 0.1))
        return proc.returncode, bytes(bufs[proc.stdout]), bytes(bufs[proc.stderr]), False
    except subprocess.TimeoutExpired:
        return 124, b"", b"", True
    finally:
        # every exit, including an exception in the read loop, ends the CLI and any helper it
        # started
        _reap(proc)
        sel.close()
        proc.stdout.close()
        proc.stderr.close()


def has_query_flag(args):
    """True when any arg is `--query` or a prefix of it from `--q` up, with or without `=value`:
    the CLI accepts a unique prefix of a long option."""
    return any(x.startswith("--q") and "--query".startswith(x.split("=", 1)[0]) for x in args)


def is_lane_profile(profile):
    """A profile with lanes, or one the parser marked as a lane profile because its lane lines are
    malformed."""
    return bool(profile.get("lanes")) or "lane" in (profile.get("missing_required") or ())


def check_binding_row(profile, row, base=None):
    """Row `row` of the profile's decisions record must be a role-binding row with role observer,
    in this lane's record."""
    if is_lane_profile(profile) and profile.get("lane") not in (profile.get("lanes") or ()):
        # a lane profile needs a lane of its own, one the tracked profile defines
        raise ValueError()

    def resolve(key):
        path = Path(str(profile.get(key, ""))).expanduser()
        if not path.is_absolute():
            if base is None:
                raise ValueError()
            path = Path(base) / path
        return path

    checked = e.verify_decisions(resolve("decisions_path"), lane=profile.get("lane"))
    if (
        not checked.ok
        or checked.info["environment"] != profile.get("environment")
        or type(row) is not int
        or (checked.info["bindings"].get(row) or {}).get("role") != "observer"
    ):
        raise ValueError()
    # A binding does not outlive the owner who recorded it: it must date from the journal's
    # current epoch.
    if is_lane_profile(profile) and not capture_verify.binding_in_force(
        e.read_bytes(e.safe_path(resolve("journal_path"))),
        profile["lane"],
        e.utc_now(),
        checked.info["rows"][row],
        profile.get("environment"),
    ):
        raise ValueError()


def run_capture(
    plan, profile, run_dir, executor=default_executor, timeout=60, binding_row=None, on_head=None
):
    r = Report()
    try:
        plan_path = e.safe_path(plan)
        obj, raw = load_plan(plan_path)
        if plan_path.stat().st_mode & 0o022 or not 0 < timeout <= 600:
            raise ValueError()
        base = None if isinstance(profile, dict) else e.safe_path(profile).parent
        profile = e.parse_profile(profile) if not isinstance(profile, dict) else profile
        if profile.get("withhold_errors"):
            # A bad setting could withhold less than the owner meant, so no plan runs under it.
            return Report(errors=list(profile["withhold_errors"]))
        # A lane profile needs the user's observer binding row before any call; a named row is
        # always checked.
        if binding_row is not None or is_lane_profile(profile):
            check_binding_row(profile, binding_row, base)
        for key in ("observer_identity", "observer_credential_ref", "region"):
            if (
                not isinstance(profile.get(key), str)
                or not profile[key].strip()
                or profile[key] == "<local>"
            ):
                raise ValueError()
        observer = profile["observer_identity"]
        if (
            not re.fullmatch(r"[0-9]{12}/[A-Za-z0-9+=,.@_-]+", observer)
            or observer == profile.get("expected_identity")
            or obj["environment"] != profile.get("environment")
            or profile.get("local_profile_mismatch")
            or profile.get("local_profile_missing")
            or "keep_session_prefix" in profile.get("missing_required", ())
        ):
            raise ValueError()
        keep_prefix = e.check_keep_prefix(profile.get("keep_session_prefix"))
        root = e.safe_path(run_dir)
        Path(root).mkdir(mode=0o700)
    except (OSError, ValueError, TypeError, KeyError):
        return Report(errors=["invalid input"])
    seq, prev, calls, refused, valid = 0, "0" * 64, 0, 0, True
    withhold = profile.get("withhold") or {}

    def append(kind, **fields):
        nonlocal seq, prev
        seq += 1
        line = (
            e.canonical(dict(format=1, seq=seq, prev=prev, utc=e.utc_now(), kind=kind, **fields))
            + b"\n"
        )
        with Path(root / "chain.jsonl").open("ab") as stream:
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())
        prev = e.sha256_hex(line)
        if on_head is not None:
            on_head(
                seq, prev
            )  # the chain head, so another session can pin a run while it is going

    def identity(phase):
        nonlocal valid
        code, stdout, stderr, timed = executor(
            aws.build_argv(
                profile["observer_credential_ref"],
                profile["region"],
                {"service": aws.IDENTITY_ARGV[0], "verb": aws.IDENTITY_ARGV[1], "args": []},
            ),
            aws.child_env(os.environ),
            timeout,
        )
        try:
            who = aws.parse_identity(stdout) if code == 0 and not timed else "<invalid>"
        except ValueError:
            who = "<invalid>"
        match = who == observer
        append("identity", phase=phase, identity=who, match=match)
        valid = valid and match
        return match

    try:
        append(
            "begin",
            plan_sha256=e.sha256_hex(raw),
            environment=obj["environment"],
            observer_identity=observer,
            runner="capture/1",
            **({"withhold_sha256": e.sha256_hex(e.canonical(withhold))} if withhold else {}),
            **({} if binding_row is None else {"binding_row": binding_row}),
            **({"lane": profile["lane"]} if is_lane_profile(profile) else {}),
        )
        exclusive(root / "plan.json", raw)
        Path(root / "out").mkdir(mode=0o700)
        if not identity("start"):
            refused += 1
            append("refused", label="identity", reason="identity-mismatch")
        else:
            for index, step in enumerate(obj["steps"]):
                ok, reason = aws.check_step(step)
                label = step.get("label", "") if isinstance(step, dict) else ""
                if not ok:
                    refused += 1
                    append("refused", label=label, reason=reason)
                    continue
                paths = withhold.get(step["service"] + " " + step["verb"], [])
                if paths and has_query_flag(step["args"]):
                    # --query reshapes the output, so a listed path could no longer be found. The
                    # step's evidence is missing, so the run stops and cannot be valid.
                    valid = False
                    refused += 1
                    append("refused", label=label, reason="query-with-withholding")
                    break
                argv = aws.build_argv(profile["observer_credential_ref"], profile["region"], step)
                started = time.monotonic()
                try:
                    # The runner, never a plan, adds --debug: the debug stream is the only place
                    # the CLI shows its request IDs. It also carries the session token and
                    # signature, so it stays in memory and only the IDs leave it.
                    code, stdout, stderr, timed = executor(
                        argv + ["--debug"], aws.child_env(os.environ), timeout
                    )
                except OutputLimit:
                    valid = False
                    refused += 1
                    append("refused", label=label, reason="output-limit")
                    break
                elapsed_ms = int((time.monotonic() - started) * 1000)
                if timed:
                    valid = False
                    append("timeout", label=label)
                    continue
                # Redact in memory: no credential or person name from a response reaches the run
                # folder (the plan text and argv are the owner's own words and are read, not
                # redacted). A response that cannot be cleaned (or is not UTF-8) is withheld,
                # recorded as refused, and the run stops.
                reason = None
                try:
                    text = stdout.decode("utf-8")
                    withheld = None
                    if paths:
                        # first, so a withheld value never reaches the redaction pass or a count
                        text, withheld = e.withhold_output(text, paths)
                    if e.PRIVATE_KEY.search(text):
                        # a read-only response never holds a key; cutting it would seal damaged
                        # JSON
                        raise ValueError("invalid input")
                    clean, redactions = e.redact_text(text, keep_prefix=keep_prefix)
                    stdout = clean.encode("utf-8")
                    ids = request_ids(stderr)
                    stderr = b""  # dropped: nothing derived from it but the IDs, not even a hash
                except e.UnwithholdableOutput:
                    reason = "unwithholdable-output"
                except (ValueError, UnicodeError):
                    reason = "unredactable-output"
                if reason:
                    valid = False
                    refused += 1
                    append("refused", label=label, reason=reason)
                    break
                name = str(seq + 1) + ".json"
                exclusive(root / "out" / name, stdout)
                calls += 1
                valid = valid and code == 0
                append(
                    "call",
                    label=label,
                    service=step["service"],
                    verb=step["verb"],
                    argv=argv,
                    exit_code=code,
                    stdout_sha256=e.sha256_hex(stdout),
                    stdout_file=name,
                    bytes=len(stdout),
                    redactions=redactions,
                    request_ids=ids,
                    **({} if withheld is None else {"withheld": withheld}),
                    step=index,
                    elapsed_ms=elapsed_ms,
                    **({"request_ids_missing": True} if code == 0 and not ids else {}),
                    **({"purpose": step["purpose"]} if "purpose" in step else {}),
                )
            identity("end")
    except BaseException:
        valid = False
        refused += 1
        append("refused", label="runner", reason="execution-error")
    finally:
        append("end", calls=calls, refused=refused, status="valid" if valid else "invalid")
    if not valid:
        r.errors.append("capture invalid")
    r.info.update(calls=calls, refused=refused, status="valid" if valid else "invalid", head=prev)
    return r


def _ran_as_planned(argv, step: dict) -> bool:
    """True when a call row's recorded argv is the command the runner builds from `step`: `aws`,
    its credential and region options, the step's read and args, then `--output json`."""
    return (
        isinstance(argv, list)
        and all(isinstance(x, str) for x in argv)
        and len(argv) == len(step["args"]) + 9
        and argv[0] == "aws"
        and argv[1] == "--profile"
        and argv[3] == "--region"
        and argv[5:] == [step["service"], step["verb"], *step["args"], "--output", "json"]
    )


def _call_errors(rows: list, plan: dict, profile: dict) -> list[str]:
    """One message per call row that is not a read this skill captures in a plan step that says
    the same, as the runner would have run it.

    A message names the chain line and the fault; only the off-list message names the read, and
    only when both its parts match `[a-z0-9-]{2,40}`.
    """
    errors = []
    steps = plan["steps"]
    withhold = profile.get("withhold") or {}
    # the runner builds argv from these two profile values (see `aws.build_argv`)
    observer = [profile.get("observer_credential_ref"), profile.get("region")]
    for row in rows:
        if row["kind"] != "call":
            continue
        where = "chain.jsonl line " + str(row["seq"]) + ": "
        read = (row["service"], row["verb"])
        step = row.get("step")
        planned = steps[step] if type(step) is int and 0 <= step < len(steps) else None
        if read not in aws.ALLOW:
            shown = e.shown_read(*read)
            errors.append(
                where
                + "call to a read a capture never makes"
                + ("" if shown == "<read>" else " (" + shown + ")")
            )
        elif planned is None:
            errors.append(where + "call has no valid plan step")
        elif not isinstance(planned, dict) or (
            planned.get("service"),
            planned.get("verb"),
        ) != read:
            errors.append(where + "plan step names another read")
        elif not aws.check_step(planned)[0]:
            errors.append(where + "plan step fails the plan check")
        elif withhold.get(read[0] + " " + read[1]) and has_query_flag(planned["args"]):
            # --query reshapes the output so a withheld path matches nothing; the runner refuses it
            errors.append(where + "a read with withheld fields is planned with --query")
        elif not _ran_as_planned(row.get("argv"), planned):
            errors.append(where + "recorded command differs from its plan step")
        elif [row["argv"][2], row["argv"][4]] != observer or "<local>" in observer:
            errors.append(where + "recorded credential or region differs from the profile's")
    return errors


def seal_capture(
    run_dir: str | Path, dest: str | Path, allow_unscanned: bool = False, profile=None
) -> Report:
    """Seal a capture run after rechecking it against the current tracked profile.

    Refuses, naming the file, line and check but never a captured value, when a file is not
    UTF-8, no profile is given or it does not match the run, a call row's output is not withheld
    as the profile says, a call is to a read a capture never makes, or (unless `allow_unscanned`)
    stored text decodes to a public address. A refusal leaves no seal folder unless it also says
    `seal folder may remain`.
    """
    import envwrite

    root = e.safe_path(run_dir)
    files = [root / "chain.jsonl", root / "plan.json", *sorted((root / "out").iterdir())]
    texts = {}
    for path in files:
        try:
            texts[path] = e.read_bytes(e.safe_path(path, root)).decode("utf-8")
        except UnicodeDecodeError:
            return Report(errors=[e.shown_file(path.name) + ": not UTF-8"])
    if profile is None:
        return Report(errors=["chain.jsonl line 1: profile required"])
    settings = e.parse_profile(profile)
    keep_prefix, profile_sha256 = e.prefix_and_digest(profile)
    plan, raw = load_plan(root / "plan.json")
    checked = capture_verify.verify_capture(
        root, root / "plan.json", sealing=True, profile=settings
    )
    if "rows" not in checked.info:
        return Report(errors=checked.errors or ["invalid input"])
    errors = list(checked.errors)
    if checked.info["end"]["status"] != "valid":
        errors.append("invalid input")
    if checked.info["begin"]["environment"] != settings.get("environment"):
        errors.append("chain.jsonl line 1: environment differs from the profile's")
    errors += _call_errors(checked.info["rows"], plan, settings)
    if not allow_unscanned:
        for path, text in texts.items():
            for line, step, kind in e.decoded_address_hits(text):
                errors.append(
                    e.shown_file(path.name)
                    + " line "
                    + str(line)
                    + " ("
                    + step
                    + "): "
                    + (kind or "text is still encoded after three decoding steps")
                )
    if errors:
        return Report(errors=errors)
    return envwrite.write_seal(
        dest,
        files,
        subject=str(root / "chain.jsonl"),
        allow_unscanned=allow_unscanned,
        capture_plan_sha256=checked.info["begin"]["plan_sha256"],
        expectations_sha256=plan.get("expectations_sha256"),
        keep_prefix=keep_prefix,
        profile_sha256=profile_sha256,
    )


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    subs = p.add_subparsers(dest="command", required=True)
    for name in ("check", "plan-check", "plan-freeze", "run", "seal"):
        sub = subs.add_parser(name, allow_abbrev=False)
        sub.error = p.error
        sub.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        if name in ("plan-check", "plan-freeze", "run"):
            sub.add_argument("--plan", required=True)
        if name == "plan-freeze":
            sub.add_argument("--out", required=True)
            sub.add_argument("--expectations-seal")
        if name in ("run", "seal"):
            sub.add_argument("--run-dir", required=True)
        if name == "run":
            sub.add_argument("--profile", required=True)
            sub.add_argument("--plan-sha256")
            sub.add_argument("--binding-row", type=int)
            sub.add_argument("--timeout", type=float, default=60)
        if name == "seal":
            sub.add_argument("--dest", required=True)
            sub.add_argument("--allow-unscanned", action="store_true")
            sub.add_argument(
                "--profile",
                required=True,
                help="the current tracked profile, never an older one "
                "(`formats.md` § `Seal-time checks`)",
            )
    args = p.parse_args()
    try:
        if args.command in ("check", "run") and shutil.which("aws") is None:
            print(Report(errors=[aws.INSTALL_HINT]).to_json())
            return 2
        if args.command == "check":
            r = Report()
        elif args.command == "plan-check":
            r = plan_check(load_plan(args.plan)[0])
        elif args.command == "plan-freeze":
            r = plan_freeze(args.plan, args.out, args.expectations_seal)
        elif args.command == "run":
            if (
                args.plan_sha256
                and e.sha256_hex(e.read_bytes(e.safe_path(args.plan))) != args.plan_sha256
            ):
                raise ValueError()
            if not 0 < args.timeout <= 600:
                p.error("timeout")
            r = run_capture(
                args.plan,
                args.profile,
                args.run_dir,
                timeout=args.timeout,
                binding_row=args.binding_row,
                on_head=lambda seq, head: print(
                    json.dumps({"seq": seq, "head": head}, sort_keys=True, separators=(",", ":")),
                    file=sys.stderr,
                ),
            )
        else:
            r = seal_capture(args.run_dir, args.dest, args.allow_unscanned, args.profile)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        r = Report(errors=["invalid input"])
    print(r.to_json())
    return int(not r.ok)


if __name__ == "__main__":
    raise SystemExit(main())
