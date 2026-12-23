"""Check profile requirements, deadlines, and journal readiness."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e
import inventory


def principal_tag_errors(path: str, environment, lane) -> tuple:
    """Check offline that sealed `iam list-role-tags` (or `list-user-tags`) output, one JSON object
    with `Tags` carries this lane's tags.

    It proves what the file says, not that the caller's session holds the role; the owner names the
    credentials.
    Returns (errors, sha256 of the bytes it checked, or None when it could not read them).
    """
    digest = None
    try:
        raw = e.read_bytes(e.safe_path(path))
        digest = e.sha256_hex(raw)
        tags = e.load_json_line(raw).get("Tags")  # one JSON object: what the CLI prints
        if not isinstance(tags, list) or any(
            not isinstance(t, dict) or not all(isinstance(t.get(k), str) for k in ("Key", "Value"))
            for t in tags
        ):
            raise ValueError()
    except (OSError, ValueError):  # load_json_line turns every parse failure into ValueError
        return ["principal tags unreadable"], digest
    found = {}
    for tag in tags:
        if tag["Key"] in found:
            return ["principal tags repeat a key"], digest
        found[tag["Key"]] = tag["Value"]
    return [
        f"principal tag {key} must be {value}"
        for key, value in (("environment", environment), ("lane", lane))
        if found.get(key) != value
    ], digest


SHARED_MAX_AGE_S = 3600


def _newest_shared(journals):
    """Order verified shared journals into one line of chains. A chain is journals that are byte
    prefixes of its longest; a rotation starts a new chain whose line 1 names the sha256 of a
    journal of the old one. Returns the newest journal, or None on a fork."""
    clusters = []  # each: list of (bytes, checked), longest last
    for item in sorted(journals, key=lambda item: len(item[0])):
        for cluster in clusters:
            if item[0].startswith(cluster[0][0]) or cluster[-1][0].startswith(item[0]):
                cluster.append(item)
                cluster.sort(key=lambda x: len(x[0]))
                break
        else:
            clusters.append([item])
    if any(not cluster[-1][0].startswith(data) for cluster in clusters for data, _ in cluster):
        return None  # a fork inside one chain
    owner = {e.sha256_hex(data): i for i, cluster in enumerate(clusters) for data, _ in cluster}
    pred = []
    for cluster in clusters:
        head = e.load_json_line(cluster[0][0].split(b"\n", 1)[0] + b"\n")
        link = owner.get(head.get("archive_sha256"))
        pred.append(link)
        if link is not None and clusters[link][-1][1].info["holds"]:
            return None  # an open hold survives a rotation: release it in the chain first
    roots = [i for i, p in enumerate(pred) if p is None]
    if (
        len(roots) != 1
        or len({p for p in pred if p is not None}) != len([p for p in pred if p is not None])
        or any(p == i for i, p in enumerate(pred))
    ):
        return None
    order, here = [roots[0]], roots[0]
    while True:
        nxt = [i for i, p in enumerate(pred) if p == here]
        if not nxt:
            break
        here = nxt[0]
        order.append(here)
    return clusters[order[-1]][-1] if len(order) == len(clusters) else None


def shared_hold_errors(path, environment, now) -> list:
    """Refuse unless `path` is a fresh pull of the `shared` lane (`records_pull.py --lane shared`)
    in which every sealed shared journal verifies, the journals form one line of chains, and the
    newest journal holds no open hold."""
    if not path:
        return ["records bucket set: pass --shared-pull (records_pull.py --lane shared)"]
    try:
        root = e.safe_path(path)
        if now.timestamp() - root.stat().st_mtime > SHARED_MAX_AGE_S:
            return ["shared pull is older than an hour: pull it again"]
        journals = []
        for seal in sorted(p for p in root.iterdir()):
            if not e.verify_seal(seal).ok:
                return ["shared pull does not verify"]
            subject = e.load_json_line(e.read_bytes(seal / "SEAL.json")).get("subject")
            if not isinstance(subject, str) or not (seal / subject).is_file():
                continue
            data = e.read_bytes(seal / subject)
            try:
                head = e.load_json_line(data.split(b"\n", 1)[0] + b"\n")
            except ValueError:
                continue
            if not (
                head.get("seq") == 1
                and head.get("kind") == "note"
                and head.get("environment") == environment
                and head.get("lane") == "shared"
            ):
                continue  # not a shared journal
            checked = e.verify_journal(seal / subject, environment=environment, lane="shared")
            if not checked.ok:
                return [
                    "shared journal does not verify"
                ]  # a broken newest copy must not fall back to an older one
            journals.append((data, checked))
    except (OSError, ValueError, TypeError):
        return ["shared pull unreadable"]
    if not journals:
        return ["shared pull holds no shared journal"]
    newest = _newest_shared(journals)
    if newest is None:
        return ["shared journals do not form one chain"]
    return ["shared hold: stop"] if newest[1].info["holds"] else []


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    p.add_argument("--profile", required=True)
    p.add_argument("--journal")
    p.add_argument("--principal-tags")
    p.add_argument("--shared-pull")
    args = p.parse_args()
    # timezone.utc, not dt.UTC: dt.UTC needs Python 3.11 and these tools run on 3.9.
    now = dt.datetime.now(dt.timezone.utc)  # noqa: UP017
    report = e.Report(info={"utc": now.strftime("%a %b %e %H:%M:%S UTC %Y")})
    try:
        base = e.safe_path(args.profile).parent
        profile = e.parse_profile(args.profile)
        report.errors.extend("missing required key: " + key for key in profile["missing_required"])
        report.errors.extend(profile["withhold_errors"])
        if profile.get("local_profile_missing"):
            report.errors.append("local profile not found")
        if profile.get("local_profile_mismatch"):
            report.errors.append("local profile belongs to a different environment")
        if profile.get("ignored_local_keys"):
            report.warnings.append("local overrides ignored")
        for deadline in profile["deadline"]:
            stamp = deadline.split("|", 1)[0].strip()
            if not e.valid_time(stamp):
                report.errors.append("invalid deadline")
            elif stamp <= now.strftime("%Y-%m-%dT%H:%M:%SZ"):
                report.warnings.append("deadline passed: " + deadline)
        if profile.get("lanes"):
            report.info["isolation"] = profile.get("isolation", "convention")
            if args.principal_tags or report.info["isolation"] == "abac":
                if not args.principal_tags:
                    report.errors.append("abac isolation needs --principal-tags")
                elif profile.get("lane") and profile.get("environment"):
                    errors, report.info["principal_tags_sha256"] = principal_tag_errors(
                        args.principal_tags, profile["environment"], profile["lane"]
                    )
                    report.errors.extend(errors)
        elif args.principal_tags:
            report.errors.append("--principal-tags applies to a lane profile")
        if profile.get("inventory_max_age_hours") not in (None, ""):
            try:
                hours = float(profile["inventory_max_age_hours"])
                newest = (
                    inventory.newest_inventory_utc(profile) if profile.get("seals_dir") else None
                )
                if not 0 < hours <= 24 * 31:
                    report.errors.append("inventory_max_age_hours must be between 0 and 744")
                elif newest is None:
                    report.errors.append(
                        "no sealed inventory: run the sweep and the diff first (its sweep seals "
                        "must be in seals_dir)"
                    )
                else:
                    age = inventory.age_seconds(newest) / 3600
                    report.info["inventory_age_hours"] = round(age, 2)
                    if not inventory.age_ok(newest, hours):
                        report.errors.append(
                            "newest sealed inventory is older than inventory_max_age_hours"
                        )
            except (ValueError, OSError):
                report.errors.append("inventory_max_age_hours must be between 0 and 744")
        if (
            profile.get("records_bucket")
            and profile.get("lanes")
            and profile.get("lane") != "shared"
        ):
            # The account-wide stop is a hold in the `shared` lane's journal, pulled from the
            # records bucket just before acting.
            if "shared" not in profile["lanes"]:
                report.errors.append("records bucket set: the profile must list a shared lane")
            else:
                report.errors.extend(
                    shared_hold_errors(args.shared_pull, profile.get("environment"), now)
                )
        elif args.shared_pull:
            report.errors.append("--shared-pull applies to a lane profile with a records bucket")
        value = args.journal or profile.get("journal_path")
        if not value or value == "<local>":
            report.errors.append("journal missing")
        else:
            path = Path(value)
            if not path.is_absolute() and not args.journal:
                path = base / path
            if not path.exists():
                report.errors.append("journal missing")
            else:
                checked = e.verify_journal(
                    path,
                    environment=profile.get("environment"),
                    lane=profile.get("lane"),
                    never_touch=profile.get("never_touch", ()),
                )
                report.errors.extend(checked.errors)
                report.info.update(checked.info)
                if checked.info["holds"] or checked.info["in_doubt"]:
                    report.errors.append("holds or in-doubt entries block live action")
                if not checked.ok:
                    archive = e.verify_journal(path, archive=True)
                    if archive.ok and archive.info["legacy_intents"]:
                        report.warnings.append("archive has legacy_intents")
                        report.info["legacy_intents"] = archive.info["legacy_intents"]
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        report.errors.append("invalid input")
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
