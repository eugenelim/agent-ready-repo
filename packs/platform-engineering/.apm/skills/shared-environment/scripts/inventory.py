"""Inventory library: classify every provider ID in a sealed sweep against the journal (offline,
deterministic)."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e

FORMAT = 1
CLASSES = (
    "live-journalled",
    "gone-ok",
    "ghost",
    "derived",
    "protected",
    "provider-default",
    "other-lane",
    "not-covered",
    "ambiguous",
    "deleted-but-present",
    "unexplained",
)
FINDINGS = ("ghost", "derived", "ambiguous", "deleted-but-present", "unexplained")
MAX_SWEEP_FILE = 64 << 20

# (service, verb) -> (list key, id key, parent key or None, ID kind[, parent kind]). IAM users are
# not a family: capture redaction replaces every UserName, UserId and user ARN, so users cannot be
# told apart.
FAMILIES = {
    ("ec2", "describe-volumes"): ("Volumes", "VolumeId", None, "vol-"),
    ("ec2", "describe-snapshots"): ("Snapshots", "SnapshotId", "VolumeId", "snap-", "vol-"),
    ("ec2", "describe-images"): ("Images", "ImageId", None, "ami-"),
    ("ec2", "describe-network-interfaces"): (
        "NetworkInterfaces",
        "NetworkInterfaceId",
        None,
        "eni-",
    ),
    ("ec2", "describe-addresses"): ("Addresses", "AllocationId", None, "eipalloc-"),
    ("ec2", "describe-security-groups"): ("SecurityGroups", "GroupId", None, "sg-"),
    ("ec2", "describe-key-pairs"): ("KeyPairs", "KeyPairId", None, "key-"),
    ("ec2", "describe-vpcs"): ("Vpcs", "VpcId", None, "vpc-"),
    ("ec2", "describe-subnets"): ("Subnets", "SubnetId", None, "subnet-"),
    ("ec2", "describe-internet-gateways"): ("InternetGateways", "InternetGatewayId", None, "igw-"),
    ("logs", "describe-log-groups"): ("logGroups", "logGroupName", None, "log-group"),
    ("rds", "describe-db-instances"): ("DBInstances", "DBInstanceIdentifier", None, "db"),
    ("rds", "describe-db-snapshots"): (
        "DBSnapshots",
        "DBSnapshotIdentifier",
        "DBInstanceIdentifier",
        "db-snapshot",
        "db",
    ),
    ("rds", "describe-db-instance-automated-backups"): (
        "DBInstanceAutomatedBackups",
        "DBInstanceAutomatedBackupsArn",
        "DBInstanceIdentifier",
        "db-backup",
        "db",
    ),
    ("kms", "list-keys"): ("Keys", "KeyId", None, "kms-key"),
    ("s3api", "list-buckets"): ("Buckets", "Name", None, "s3-bucket"),
    ("iam", "list-roles"): ("Roles", "RoleName", None, "iam-role"),
    ("iam", "list-policies"): ("Policies", "PolicyName", None, "iam-policy"),
    ("cloudformation", "list-stacks"): ("StackSummaries", "StackName", None, "stack"),
}
INSTANCE = ("ec2", "describe-instances")
KEY_META = ("kms", "describe-key")
ID_PREFIXES = (
    "i-",
    "vol-",
    "snap-",
    "ami-",
    "eni-",
    "eipalloc-",
    "sg-",
    "key-",
    "vpc-",
    "subnet-",
    "igw-",
)
# a journalled ID is judged absent only when the sweep covered its kind
KIND_BY_PREFIX = {
    "i-": "instance",
    "vol-": "vol-",
    "snap-": "snap-",
    "ami-": "ami-",
    "eni-": "eni-",
    "eipalloc-": "eipalloc-",
    "sg-": "sg-",
    "key-": "key-",
    "vpc-": "vpc-",
    "subnet-": "subnet-",
    "igw-": "igw-",
}
DEAD_STACK = ("DELETE_COMPLETE",)
# the only options a sweep call may carry: anything else (--query, --filters, --max-items ...) can
# drop resources from the listing
ALLOWED_OPTIONS = {"--owner-ids": "self", "--owners": "self", "--scope": "Local"}
TRUNCATED_KEYS = ("NextToken", "nextToken", "Marker", "NextMarker", "IsTruncated", "Truncated")
SKEW_S = 300


class InventoryError(ValueError):
    pass


def _arn(value: str):
    """(kind, name) named by an ARN, or None when it is not a form this module knows."""
    parts = value.split(":", 5)
    if len(parts) != 6 or parts[0] != "arn":
        return None
    service, res = parts[2], parts[5]
    if service == "iam":
        kind = {"role": "iam-role", "user": "iam-user", "policy": "iam-policy"}.get(
            res.split("/", 1)[0]
        )
        return (kind, res.rsplit("/", 1)[-1]) if kind else None
    if service == "s3" and res and "/" not in res:
        return "s3-bucket", res
    if service == "logs" and res.startswith("log-group:"):
        return "log-group", res[len("log-group:") :].removesuffix(":*")
    if service == "rds":
        kind, _, name = res.partition(":")
        kind = {"db": "db", "snapshot": "db-snapshot"}.get(kind)
        return (kind, name) if kind and name else None
    if service == "cloudformation" and res.startswith("stack/"):
        return "stack", res.split("/")[1]
    if service == "kms" and res.startswith("key/"):
        return "kms-key", res[4:]
    if service == "ec2" and "/" in res:
        ident = res.rsplit("/", 1)[-1]
        return _kind_of(ident), ident
    return None


def _kind_of(ident: str):
    """The sweep kind an ID names by shape, or None for a bare name."""
    for prefix, kind in KIND_BY_PREFIX.items():
        if ident.startswith(prefix):
            return kind
    parsed = _arn(ident) if ident.startswith("arn:") else None
    return parsed[0] if parsed else None


def _hit(journal_id: str, kind: str, ident: str, dupes: set):
    """'exact', 'ambiguous' (a bare name that two kinds of swept item share) or None: does this
    journalled ID name this swept item?"""
    if journal_id == ident:
        return "ambiguous" if ident in dupes and _kind_of(ident) is None else "exact"
    parsed = _arn(journal_id) if journal_id.startswith("arn:") else None
    return "exact" if parsed == (kind, ident) else None


def read_sweep(seal, environment=None, lane=None) -> tuple:
    """(seal sha256, {(kind, id): dict(parent, parent_kind, default)}, covered kinds, begin utc,
    'service verb' list) from one sealed sweep."""
    root = e.safe_path(seal)
    checked = e.verify_seal(root)
    if not checked.ok:
        raise InventoryError("sweep seal does not verify")
    items, covered, calls, begin, observers = {}, set(), [], None, []
    for line in e.read_bytes(root / "chain.jsonl").split(b"\n"):
        if not line:
            continue
        row = e.load_json_line(line + b"\n")
        if row.get("kind") == "begin":
            begin = row.get("utc")
            if (environment is not None and row.get("environment") != environment) or row.get(
                "lane"
            ) not in (None, lane):  # an account-wide sweep has no lane
                raise InventoryError("sweep belongs to another environment or lane")
            observers.append(row.get("observer_identity"))
        if row.get("kind") != "call" or row.get("exit_code") != 0:
            continue
        key = (row.get("service"), row.get("verb"))
        _check_argv(row.get("argv"), key)
        name = row.get("stdout_file")
        if not isinstance(name, str) or Path(name).name != name:
            raise InventoryError("sweep seal does not verify")
        body = e.read_bytes(root / name)
        if e.sha256_hex(body) != row.get("stdout_sha256"):
            raise InventoryError("sweep seal does not verify")
        doc = e.load_json_line(body.replace(b"\n", b" ") + b"\n") if body.strip() else {}
        if not isinstance(doc, dict):
            raise InventoryError("unexpected sweep output")
        if any(doc.get(k) not in (None, False, "") for k in TRUNCATED_KEYS):
            raise InventoryError("sweep reply is truncated")
        calls.append("{} {}".format(*key))
        _collect(key, doc, items, covered)
    if not e.valid_time(begin):
        raise InventoryError("sweep seal does not verify")
    if any("<redacted" in ident for _, ident in items):
        raise InventoryError(
            "sweep ids were redacted: key the family on an ID that redaction keeps"
        )
    return (
        checked.info["seal_sha256"],
        items,
        covered,
        begin,
        calls,
        sorted({x for x in observers if isinstance(x, str)}),
    )


def _check_argv(argv, key) -> None:
    """A sweep call lists everything: only the documented ownership options may narrow it."""
    if not isinstance(argv, list) or argv[:1] != ["aws"]:
        raise InventoryError("sweep seal does not verify")
    try:
        rest = argv[argv.index(key[1]) + 1 :]
    except ValueError:
        raise InventoryError("sweep seal does not verify") from None
    rest = [x for x in rest if x != "--debug"]
    if rest[-2:] == ["--output", "json"]:
        rest = rest[:-2]
    i = 0
    while i < len(rest):
        flag = rest[i]
        if ALLOWED_OPTIONS.get(flag) is None or rest[i + 1 : i + 2] != [ALLOWED_OPTIONS[flag]]:
            raise InventoryError("sweep call narrows the listing")
        i += 2


def _list(doc: dict, name: str) -> list:
    value = doc.get(name, [])
    if not isinstance(value, list) or any(not isinstance(x, dict) for x in value):
        raise InventoryError("unexpected sweep output")
    return value


def _collect(key, doc, items, covered) -> None:
    def put(ident, kind, parent=None, parent_kind=None, default=False):
        if isinstance(ident, str) and ident:
            items[(kind, ident)] = {
                "parent": parent if isinstance(parent, str) else None,
                "parent_kind": parent_kind,
                "default": default,
            }

    if key == INSTANCE:
        covered.add("instance")
        for reservation in _list(doc, "Reservations"):
            for inst in _list(reservation, "Instances"):
                if (inst.get("State") or {}).get("Name") != "terminated":
                    put(inst.get("InstanceId"), "instance")
        return
    if key == KEY_META:
        meta = doc.get("KeyMetadata")
        if (
            isinstance(meta, dict)
            and meta.get("KeyManager") == "AWS"
            and isinstance(meta.get("KeyId"), str)
        ):
            put(meta["KeyId"], "kms-key", default=True)
        return
    if key not in FAMILIES:
        return
    list_key, id_key, parent_key, kind, *parent_kind = FAMILIES[key]
    covered.add(kind)
    for item in _list(doc, list_key):
        if key == ("cloudformation", "list-stacks") and item.get("StackStatus") in DEAD_STACK:
            continue
        default = bool(
            item.get("IsDefault")
            or item.get("DefaultForAz")
            or (key == ("ec2", "describe-security-groups") and item.get("GroupName") == "default")
            or (
                key == ("iam", "list-roles")
                and (
                    str(item.get("Path", "")).startswith("/aws-service-role/")
                    or str(item.get("RoleName", "")).startswith("AWSServiceRole")
                )
            )
        )
        existing = items.get((kind, item.get(id_key)))
        put(
            item.get(id_key),
            kind,
            item.get(parent_key) if parent_key else None,
            parent_kind[0] if parent_kind else None,
            default or bool(existing and existing["default"]),
        )


def replay(journal_bytes: bytes) -> dict:
    """Journal facts used by the diff: ids created (ok), adopted, deleted (ok). The journal must
    already verify."""
    opened, live, gone, created = {}, set(), set(), set()
    for line in journal_bytes.split(b"\n"):
        if not line:
            continue
        row = e.load_json_line(line + b"\n")
        kind, seq = row.get("kind"), row.get("seq")
        if kind == "before":
            opened[seq] = row
        elif kind == "adopt":
            live.update(row.get("ids", []))
        elif kind in ("after", "resolve"):
            before = opened.pop(row.get("ref"), None)
            if before is not None and kind == "after" and row.get("result") == "ok":
                ids = before.get("ids", [])
                if before.get("op") == "create":
                    live.update(ids)
                    created.update(ids)
                elif before.get("op") == "delete":
                    live.difference_update(ids)
                    gone.update(ids)
    return {"live": live, "gone": gone, "created": created}


def classify(items: dict, covered: set, journal: dict, others: set, never_touch=()) -> dict:
    """Put every swept item, and every journalled ID the sweep should have seen, in exactly one
    class."""
    classes = {name: [] for name in CLASSES}
    live, gone = journal["live"], journal["gone"]
    kinds_of = {}
    for kind, ident in items:
        kinds_of.setdefault(ident, set()).add(kind)
    dupes = {ident for ident, kinds in kinds_of.items() if len(kinds) > 1}

    def hits(ids, kind, ident):
        found = {_hit(j, kind, ident, dupes) for j in ids}
        return "ambiguous" if "ambiguous" in found else ("exact" if "exact" in found else None)

    for kind, ident in sorted(items):
        item = items[kind, ident]
        label = ident if ident not in dupes else kind + ":" + ident
        relation = [hits(group, kind, ident) for group in (never_touch, live, gone, others)]
        if "ambiguous" in relation:
            cls = "ambiguous"
        elif relation[0]:
            cls = "protected"
        elif relation[1]:
            cls = "live-journalled"
        elif relation[2]:
            cls = "deleted-but-present"
        elif relation[3]:
            cls = "other-lane"
        elif (
            item["parent"]
            and any(_hit(j, item["parent_kind"], item["parent"], set()) for j in live)
        ) or _derived_by_name(kind, ident, live):
            cls = "derived"
        elif item["default"]:
            cls = "provider-default"
        else:
            cls = "unexplained"
        classes[cls].append(label)
    for ident in sorted(live | gone):
        if any(_hit(ident, kind, swept, dupes) for kind, swept in items):
            continue
        kind = _kind_of(ident)
        if kind is None or kind not in covered:
            classes["not-covered"].append(ident)
        elif ident in gone and ident not in live:
            classes["gone-ok"].append(ident)
        else:
            classes["ghost"].append(ident)
    return {k: sorted(set(v)) for k, v in classes.items()}


def _derived_by_name(kind: str, ident: str, live: set) -> bool:
    """A Lambda log group `/aws/lambda/<name>` is derived from a journalled function of that
    name."""
    return (
        kind == "log-group"
        and ident.startswith("/aws/lambda/")
        and any(j == ident.rsplit("/", 1)[-1] for j in live)
    )


def build(
    sweeps: list,
    journal_bytes: bytes,
    environment: str,
    lane: str | None,
    others_bytes: list = (),
    never_touch=(),
) -> dict:
    items, covered, hashes, begins, calls, observers = {}, set(), [], [], [], set()
    for seal in sweeps:
        digest, got, cov, begin, made, who = read_sweep(seal, environment, lane)
        observers.update(who)
        hashes.append(digest)
        begins.append(begin)
        items.update(got)
        covered |= cov
        calls += made
    others = set()
    for data in others_bytes:
        facts = replay(data)
        others |= facts["live"] | facts["created"]
    classes = classify(items, covered, replay(journal_bytes), others, set(never_touch))
    return {
        "format": FORMAT,
        "environment": environment,
        "lane": lane,
        "sweep_seal_sha256": sorted(hashes),
        "sweep_begin_utc": sorted(begins),
        "sweep_observer": sorted(observers),
        "families": sorted(set(calls)),
        "journal_head_sha256": e.sha256_hex(journal_bytes.rstrip(b"\n").split(b"\n")[-1] + b"\n"),
        "classes": classes,
    }


def findings(inventory: dict) -> dict:
    return {k: inventory["classes"][k] for k in FINDINGS if inventory["classes"][k]}


def age_seconds(utc: str) -> float:
    """Seconds since a `YYYY-MM-DDTHH:MM:SSZ` time."""
    # timezone.utc, not dt.UTC: dt.UTC needs Python 3.11 and these tools run on 3.9.
    then = dt.datetime.strptime(utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)  # noqa: UP017
    return (dt.datetime.now(dt.timezone.utc) - then).total_seconds()  # noqa: UP017


def age_ok(utc: str, hours: float) -> bool:
    """Not older than `hours`, and not stamped in the future (beyond a small clock skew)."""
    return -SKEW_S <= age_seconds(utc) <= hours * 3600


def newest_inventory_utc(profile: dict):
    """When the newest sealed inventory's sweeps began: the oldest sweep's begin time, for the
    newest inventory of this environment and lane under `seals_dir` whose named sweep seals are all
    there and verify. None when there is none."""
    root = Path(profile["seals_dir"])
    if not root.is_dir():
        return None
    candidates, chains = [], []
    for meta in root.rglob("SEAL.json"):
        try:
            subject = e.load_json_line(e.read_bytes(meta)).get("subject")
        except (OSError, ValueError, TypeError, RecursionError):
            continue
        if (
            subject == "inventory.json"
        ):  # only inventory seals, and the sweep seals they name, are verified in full
            candidates.append(meta.parent)
        elif subject == "chain.jsonl":
            chains.append(meta.parent)
    docs = []
    for seal in candidates:
        try:
            if not e.verify_seal(seal).ok:
                continue
            doc = e.load_json_line(e.read_bytes(seal / "inventory.json"))
            hashes, begins = doc.get("sweep_seal_sha256"), doc.get("sweep_begin_utc")
            if (
                doc.get("format") != FORMAT
                or doc.get("environment") != profile.get("environment")
                or doc.get("lane") != profile.get("lane")
                or not isinstance(hashes, list)
                or not hashes
                or not isinstance(begins, list)
                or len(begins) != len(hashes)
                or not all(isinstance(h, str) for h in hashes)
                or not all(e.valid_time(x) for x in begins)
            ):
                continue
            docs.append((hashes, begins))
        except (OSError, ValueError, TypeError, RecursionError):
            continue
    wanted = {h for hashes, _ in docs for h in hashes}
    # sweep seal sha256 -> its own begin time, for sweeps of this environment and lane
    present = {}
    for seal in chains:
        try:
            digest = e.sha256_hex(e.read_bytes(seal / "SHA256SUMS"))
            if digest not in wanted or not e.verify_seal(seal).ok:
                continue
            first = e.load_json_line(e.read_bytes(seal / "chain.jsonl").split(b"\n", 1)[0] + b"\n")
            if (
                first.get("kind") == "begin"
                and first.get("environment") == profile.get("environment")
                and first.get("lane") in (None, profile.get("lane"))
                and e.valid_time(first.get("utc"))
            ):
                present[digest] = first["utc"]
        except (OSError, ValueError, TypeError, RecursionError):
            continue
    best = None
    for hashes, _ in docs:
        if all(
            h in present for h in hashes
        ):  # the time comes from the sweeps' own begin lines, not from inventory.json
            basis = min(present[h] for h in hashes)
            if age_seconds(basis) >= -SKEW_S:  # a future stamp is no freshness
                best = max(best or "", basis)
    return best or None
