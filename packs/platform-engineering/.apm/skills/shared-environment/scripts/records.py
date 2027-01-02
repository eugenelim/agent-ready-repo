"""Records bucket: write-once push of sealed folders, verified pull. It never creates, deletes or
overwrites a bucket or an object."""

from __future__ import annotations

import base64
import hashlib
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aws_adapter as aws
import capture
import envlib as e

BUCKET = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
PART = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._=+@-]{0,127}"
)  # one key segment: no slash, no dot-dot (a leading dot is refused too)
MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES, MAX_SEALS = 2000, 64 << 20, 512 << 20, 500
# The only provider verbs this module may run. Nothing here creates a bucket or deletes, copies or
# overwrites an object.
VERBS = ("put-object", "head-object", "get-object", "list-objects-v2")


class RecordsError(Exception):
    """A refusal. The message is a fixed phrase: it never carries provider output."""


def config(profile: dict) -> dict:
    """The records keys of a parsed profile, validated; RecordsError when one is missing or
    malformed."""
    cfg = {
        k: profile.get(k)
        for k in ("records_bucket", "records_credential_ref", "records_region", "records_identity")
    }
    cfg["records_region"] = cfg["records_region"] or profile.get("region")
    if (
        not isinstance(cfg["records_bucket"], str)
        or not BUCKET.fullmatch(cfg["records_bucket"])
        or ".." in cfg["records_bucket"]
    ):
        raise RecordsError("records_bucket missing or invalid")
    for key in ("records_credential_ref", "records_region"):
        if not isinstance(cfg[key], str) or not cfg[key].strip() or cfg[key] == "<local>":
            raise RecordsError(key + " missing")
    if not isinstance(cfg["records_identity"], str) or not re.fullmatch(
        r"[0-9]{12}/[A-Za-z0-9+=,.@_-]+", cfg["records_identity"]
    ):
        raise RecordsError("records_identity missing or invalid")
    environment = profile.get("environment")
    if not isinstance(environment, str) or not e.ENV_ID.fullmatch(environment):
        raise RecordsError("environment invalid")
    return cfg


def prefix(profile: dict, lane: str | None = None) -> str:
    """`<environment>/<lane>/` (or `<environment>/` for a profile without lanes)."""
    lane = lane or profile.get("lane")
    if lane is not None and not e.LANE_ID.fullmatch(lane):
        raise RecordsError("lane invalid")
    return profile["environment"] + "/" + (lane + "/" if lane else "")


def _aws(cfg, executor, *args, timeout=120):
    argv = [
        "aws",
        "--profile",
        cfg["records_credential_ref"],
        "--region",
        cfg["records_region"],
        "s3api",
        *args,
        "--output",
        "json",
    ]
    code, stdout, _stderr, timed = executor(
        argv, aws.child_env(os.environ), timeout
    )  # stderr is dropped: it names principals
    return (124 if timed else code), stdout, _stderr


def _json(stdout):
    try:
        return e.load_json_line(stdout)
    except ValueError:
        raise RecordsError("provider reply unreadable") from None


def check_cli(executor=capture.default_executor) -> bool:
    """True when the installed AWS CLI documents conditional writes: put-object help must list
    --if-none-match."""
    code, stdout, _, timed = executor(
        ["aws", "s3api", "put-object", "help"], aws.child_env(os.environ), 60
    )
    text = stdout.decode("utf-8", "replace")
    return code == 0 and not timed and "--if-none-match" in text and "--checksum-sha256" in text


def check_identity(cfg, executor):
    """The records credentials must be the named identity (account/role), before any bucket
    call."""
    code, stdout, _, timed = executor(
        aws.build_argv(
            cfg["records_credential_ref"],
            cfg["records_region"],
            {"service": "sts", "verb": "get-caller-identity", "args": []},
        ),
        aws.child_env(os.environ),
        60,
    )
    try:
        who = aws.parse_identity(stdout) if code == 0 and not timed else None
    except ValueError:
        who = None
    if who != cfg["records_identity"]:
        raise RecordsError("records identity mismatch")


def _b64(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


def _head(cfg, executor, key):
    code, stdout, _ = _aws(
        cfg,
        executor,
        "head-object",
        "--bucket",
        cfg["records_bucket"],
        "--key",
        key,
        "--checksum-mode",
        "ENABLED",
    )
    if code != 0:
        return None
    reply = _json(stdout)
    return reply.get("ChecksumSHA256"), reply.get("ContentLength")


def push(profile: dict, seal: str, executor=capture.default_executor) -> e.Report:
    """Upload each file of a verified seal under `<env>/<lane>/<seal name>/`, SEAL.json last.
    Write-once: an existing object is accepted only when its stored SHA-256 equals the local
    file's; nothing is retried, overwritten or deleted."""
    r = e.Report(info={"pushed": [], "existing": []})
    try:
        cfg = config(profile)
        root = e.safe_path(seal)
        verified = e.verify_seal(root) if PART.fullmatch(root.name) else None
        if verified is None or not verified.ok:
            raise RecordsError("seal invalid")
        if verified.info.get("unscanned"):
            raise RecordsError("seal unscanned")  # never shared: the redaction scan did not run
        names = sorted(p.name for p in root.iterdir())
        if (
            not names
            or len(names) > MAX_FILES
            or any(
                not PART.fullmatch(n) or not (root / n).is_file() or (root / n).is_symlink()
                for n in names
            )
            or "SEAL.json" not in names
        ):
            raise RecordsError("seal invalid")
        names.remove("SEAL.json")
        names.append("SEAL.json")  # present only when everything before it is
        if not check_cli(executor):
            raise RecordsError("aws cli lacks conditional writes")
        check_identity(cfg, executor)
        base = prefix(profile) + root.name + "/"
        for name in names:
            data = e.read_bytes(root / name)
            if len(data) > MAX_FILE_BYTES:
                raise RecordsError("file too large")
            digest, key = _b64(data), base + name
            code, _, stderr = _aws(
                cfg,
                executor,
                "put-object",
                "--bucket",
                cfg["records_bucket"],
                "--key",
                key,
                "--body",
                str(root / name),
                "--if-none-match",
                "*",
                "--checksum-algorithm",
                "SHA256",
                "--checksum-sha256",
                digest,
            )
            if code == 0:
                outcome = "pushed"
            elif b"(PreconditionFailed)" in stderr:
                outcome = "existing"  # never retried and never overwritten
            else:
                raise RecordsError("put failed")
            stored = _head(cfg, executor, key)
            if stored is None or stored[0] != digest or stored[1] != len(data):
                raise RecordsError(
                    "read-back mismatch" if outcome == "pushed" else "existing object differs"
                )
            r.info["pushed" if outcome == "pushed" else "existing"].append(name)
    except (RecordsError, OSError, ValueError, capture.OutputLimit) as error:
        r.errors.append(str(error) if isinstance(error, RecordsError) else "invalid input")
    return r


def _list(profile, cfg, executor, lane=None):
    """(seal name, file name, size) for every object under the prefix; RecordsError on any key off
    the layout."""
    code, stdout, _ = _aws(
        cfg,
        executor,
        "list-objects-v2",
        "--bucket",
        cfg["records_bucket"],
        "--prefix",
        prefix(profile, lane),
    )
    if code != 0:
        raise RecordsError("list failed")
    contents = _json(stdout).get("Contents", [])
    if not isinstance(contents, list) or len(contents) > MAX_FILES:
        raise RecordsError("too many objects")
    found, total = [], 0
    for item in contents:
        key, size = (item.get("Key"), item.get("Size")) if isinstance(item, dict) else (None, None)
        parts = (
            key[len(prefix(profile, lane)) :].split("/")
            if isinstance(key, str) and key.startswith(prefix(profile, lane))
            else None
        )
        if (
            parts is None
            or len(parts) != 2
            or not all(PART.fullmatch(x) for x in parts)
            or type(size) is not int
            or not 0 <= size <= MAX_FILE_BYTES
        ):
            raise RecordsError("unexpected object key")
        total += size
        found.append((parts[0], parts[1], size))
    if total > MAX_TOTAL_BYTES or len({s for s, _, _ in found}) > MAX_SEALS:
        raise RecordsError("too many objects")
    return found


def _fetch(cfg, executor, key, out: Path, size: int) -> bytes:
    code, stdout, _ = _aws(
        cfg,
        executor,
        "get-object",
        "--bucket",
        cfg["records_bucket"],
        "--key",
        key,
        "--checksum-mode",
        "ENABLED",
        str(out),
    )
    if code != 0:
        raise RecordsError("get failed")
    if out.stat().st_size != size:
        raise RecordsError("download does not match its stored checksum")
    data = e.read_bytes(out)
    if len(data) != size or _json(stdout).get("ChecksumSHA256") != _b64(data):
        raise RecordsError("download does not match its stored checksum")
    return data


def pull(
    profile: dict, dest: str, executor=capture.default_executor, lane: str | None = None
) -> e.Report:
    """Download every sealed folder of the prefix into a new folder `dest`, verify each, and make
    them read-only. Pulled bytes are untrusted until each seal verifies; on any failure `dest` is
    removed."""
    r = e.Report(info={"seals": []})
    root = None
    try:
        cfg = config(profile)
        target = e.safe_path(dest)
        if not target.parent.is_dir():
            raise RecordsError("destination invalid")
        check_identity(cfg, executor)
        found = _list(profile, cfg, executor, lane)
        complete = {
            s for s, n, _ in found if n == "SEAL.json"
        }  # SEAL.json goes up last: a folder without it is an interrupted push
        r.info["incomplete"] = sorted({s for s, _, _ in found} - complete)
        found = [item for item in found if item[0] in complete]
        Path(target).mkdir(mode=0o700)
        root = target
        for seal in sorted({s for s, _, _ in found}):
            Path(root / seal).mkdir(mode=0o700)
        for seal, name, size in found:
            out = root / seal / name
            _fetch(cfg, executor, prefix(profile, lane) + seal + "/" + name, out, size)
            Path(out).chmod(0o400)
        for seal in sorted({s for s, _, _ in found}):
            Path(root / seal).chmod(0o500)
            verified = e.verify_seal(root / seal)
            if not verified.ok:
                raise RecordsError("pulled seal does not verify")
            if verified.info.get("unscanned"):
                r.warnings.append("unscanned seal: " + seal)
            r.info["seals"].append(seal)
        Path(root).chmod(0o500)
    except (RecordsError, OSError, ValueError, capture.OutputLimit) as error:
        r.errors.append(str(error) if isinstance(error, RecordsError) else "invalid input")
        if root is not None:
            _remove(root)
    return r


def _remove(root: Path) -> None:
    """Remove a pull folder this module created (read-only modes first)."""
    for parent, dirs, _files in os.walk(root):
        for d in dirs:
            Path(Path(parent) / d).chmod(0o700)
    Path(root).chmod(0o700)
    shutil.rmtree(root, ignore_errors=True)


def _chain_headers(profile: dict, cfg: dict, executor, found: list) -> list:
    """(seal name, line-1 header) for every sealed file in the listing whose line 1 is a format-1
    header of this environment and lane."""
    sizes = {(s, n): z for s, n, z in found}
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for seal in sorted({s for s, _, _ in found}):
            if (seal, "SEAL.json") not in sizes:
                continue
            names = sorted(
                n for sl, n, _ in found if sl == seal and n not in ("SEAL.json", "SHA256SUMS")
            )
            for name in names:  # every sealed file counts, not only the subject
                body_file = Path(tmp) / "body"
                data = _fetch(
                    cfg,
                    executor,
                    prefix(profile) + seal + "/" + name,
                    body_file,
                    sizes[(seal, name)],
                )
                body_file.unlink()
                try:
                    header = e.load_json_line(data.split(b"\n", 1)[0] + b"\n")
                except ValueError:
                    continue
                if (
                    (
                        header.get("row") == 0
                        or (header.get("seq") == 1 and header.get("kind") == "note")
                    )
                    and header.get("environment") == profile["environment"]
                    and header.get("lane") == profile["lane"]
                ):
                    out.append((seal, header))
    return out


def has_earlier_chain(
    profile: dict, executor=capture.default_executor, archive: str | None = None
) -> bool:
    """True when the bucket holds an earlier sealed chain (journal or decisions record) of this
    environment and lane.
    With `archive`, only a sealed journal that started after it or that names it as its archive
    counts."""
    cfg = config(profile)
    check_identity(cfg, executor)
    headers = _chain_headers(profile, cfg, executor, _list(profile, cfg, executor))
    if archive is None:
        return bool(headers)
    data = e.read_bytes(e.safe_path(archive))
    own = e.load_json_line(data.split(b"\n", 1)[0] + b"\n")
    digest = e.sha256_hex(data)
    return any(
        "archive_sha256" in h
        and (h["archive_sha256"] == digest or str(h.get("utc")) > str(own.get("utc")))
        for _, h in headers
    )
