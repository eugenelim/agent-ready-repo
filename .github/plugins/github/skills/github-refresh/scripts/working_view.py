"""Preview and verify one approved GitHub issue or Project relationship."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from collections.abc import Callable, Generator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

OPERATIONS = {"issue", "content", "project", "parent"}
ACTIONS = {"create", "update-content", "project-membership", "parent-link"}
PROTECTED = ["title on adopted issues", "assignees", "labels", "state", "milestone",
             "Project fields", "issue body"]
NODE = re.compile(r"[A-Za-z0-9_-]{1,200}")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


class Refusal(ValueError):
    """Carry one bounded refusal without echoing provider text."""


class NotSent(Refusal):
    """The authority checks proved that no provider request was sent."""


def digest(value: object) -> str:
    """Bind a JSON value to its exact canonical content."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    allow_nan=False, ensure_ascii=False).encode()).hexdigest()


def safe(value: object) -> None:
    """Apply the shared preview screen, reporting a provider-specific refusal."""
    try:
        _content.safe(value)
    except ValueError:
        raise Refusal("restricted content") from None


def marker(repository: str, identity: str) -> str:
    """Identify a canonical floor without relying on mutable issue text."""
    return digest([repository, identity])


def region(repository: str, item: dict) -> tuple[str, str, str]:
    """Build a managed region with stable, independently matched boundaries."""
    key = marker(repository, item["identity"])
    begin, end = f"<!-- working-view:{key} -->", f"<!-- /working-view:{key} -->"
    return begin, end, begin + "\n" + item["body"] + "\n" + end


def splice(body: str | None, begin: str, end: str, projected: str) -> str:
    """Preserve authored bytes and replace only one recognized region."""
    body = body or ""
    if begin not in body and end not in body:
        return body + ("\n\n" if body else "") + projected
    if body.count(begin) != 1 or body.count(end) != 1 or body.index(begin) > body.index(end):
        raise Refusal("ambiguous projected region")
    left, right = body.index(begin), body.index(end) + len(end)
    return body[:left] + projected + body[right:]


def _remember_comment(record: dict, version: str, comment: dict) -> None:
    """Retain each verified comment's identity and exact content digest."""
    record.setdefault("comments", {})[version] = {
        "id": str(comment["id"]), "creator": comment["creator"],
        "body_digest": digest(comment["body"]),
    }
    record.update(projection_version=version, comment_id=comment["id"],
                  comment_creator=comment["creator"])
    record.pop("pending_content", None)


def prepare(
    repository: str, item: dict, state: dict, board: Any, operation: str,
    *, link: int | None = None, project_id: str | None = None, revision: str = "",
) -> dict:
    """Resolve remote observations into one exact effect or a verified no-op."""
    if operation not in OPERATIONS or not REPO.fullmatch(repository):
        raise Refusal("invalid operation or repository")
    if set(item) != {"identity", "title", "body", "parent", "source_path"}:
        raise Refusal("invalid canonical item")
    safe(item)
    key = marker(repository, item["identity"])
    begin, end, projected = region(repository, item)
    record = state.get(key)
    issues = board.search()
    comment_claims = {comment["number"] for comment in board.claim_comments()
                      if begin in comment["body"]}
    matches = [issue for issue in issues if begin in (issue.get("body") or "")
               or issue["number"] in comment_claims]
    if len(matches) > 1:
        raise Refusal("duplicate claims " + ",".join(str(i["number"]) for i in matches))
    if record is not None and link is not None and record.get("number") != link:
        raise Refusal("explicit link conflicts with saved mapping")
    if record is None and matches and link is None:
        raise Refusal("unrecorded claim " + str(matches[0]["number"]))
    if record is None and link is not None:
        issue = board.issue(link)
        if matches and matches[0]["id"] != issue["id"]:
            raise Refusal("selected issue conflicts with existing claim")
        record = {"number": issue["number"], "issue_id": issue["id"], "state": "linked"}
        state[key] = record
    if record is None:
        collisions = [i for i in board.search() if i["title"] == item["title"]]
        if collisions:
            raise Refusal("unlinked counterpart " + ",".join(str(i["number"]) for i in collisions))
        if operation != "issue":
            raise Refusal("create or link the issue first")
        payload = {"title": item["title"], "body": projected}
        return _preview(key, "create", payload, repository, record)
    if record["state"] == "pending":
        if not matches:
            raise Refusal("unknown create outcome requires reconciliation")
        issue = matches[0]
        expected = record["payload"]
        if (issue["title"] != expected["title"] or issue.get("body") != expected["body"]
                or issue.get("creator") != record.get("creator")):
            raise Refusal("pending create content differs")
        record.update(number=issue["number"], issue_id=issue["id"], state="verified",
                      body=issue["body"])
    issue = board.issue(record["number"])
    if issue["id"] != record["issue_id"]:
        raise Refusal("issue identity changed")
    if matches and matches[0]["id"] != record["issue_id"]:
        raise Refusal("mapping conflicts with remote claim")
    if operation in {"issue", "content"}:
        observed_comments = board.comments(issue["number"])
        pending = record.get("pending_content")
        if pending:
            original = pending.get("payload")
            if (not isinstance(original, dict) or pending.get("issue_id") != issue["id"]
                    or pending.get("payload_digest") != digest(original)
                    or original.get("version") != pending.get("version")):
                raise Refusal("pending content reservation differs")
            old_marker = f"<!-- working-view-update:{pending['version']} -->"
            candidates = [c for c in observed_comments if old_marker in c["body"]]
            if len(candidates) != 1:
                raise Refusal("unknown or duplicate original content requires reconciliation")
            if (candidates[0]["body"] != original["body"]
                    or candidates[0].get("creator") != pending.get("creator")):
                raise Refusal("pending comment content or author differs")
            _remember_comment(record, pending["version"], candidates[0])
        if issue.get("body") == projected and record.get("body") == projected:
            return {"action": "verified", "issue_id": issue["id"], "number": issue["number"]}
        version = digest([key, revision, projected])
        comment_marker = f"<!-- working-view-update:{version} -->"
        text = comment_marker + "\nSource revision " + revision + "\n" + projected
        comments = [c for c in observed_comments if comment_marker in c["body"]]
        if len(comments) > 1:
            raise Refusal("duplicate projected comments")
        if comments:
            known = record.get("comments", {}).get(version, {})
            authorized = (
                str(known.get("id")) == str(comments[0]["id"])
                and known.get("creator") == comments[0].get("creator")
                and known.get("body_digest") == digest(comments[0]["body"])
            ) or (
                record.get("projection_version") == version
                and str(comments[0]["id"]) == str(record.get("comment_id"))
                and comments[0].get("creator") == record.get("comment_creator")
            )
            if not authorized:
                raise Refusal("unrecorded projected comment")
            if comments[0]["body"] != text:
                raise Refusal("projected comment differs from approved content")
            _remember_comment(record, version, comments[0])
            return {"action": "verified", "issue_id": issue["id"],
                    "number": issue["number"], "comment_id": comments[0]["id"]}
        if record.get("pending_content"):
            raise Refusal("unknown content outcome requires reconciliation")
        return _preview(key, "update-content",
                        {"number": issue["number"], "issue_id": issue["id"], "body": text,
                         "version": version, "prior_revision": issue["updated_at"]},
                        str(issue["number"]), record)
    if operation == "project":
        if not isinstance(project_id, str) or not NODE.fullmatch(project_id):
            raise Refusal("select a Project identity")
        items = [i for i in board.project_items(project_id) if i["content"]["id"] == issue["id"]]
        if len(items) > 1:
            raise Refusal("duplicate Project membership")
        if items:
            record.setdefault("projects", {})[project_id] = items[0]["id"]
            return {"action": "verified", "issue_id": issue["id"], "project_item_id":
                    items[0]["id"]}
        if record.get("pending_project") == project_id:
            raise Refusal("unknown Project outcome requires reconciliation")
        return _preview(key, "project-membership",
                        {"project_id": project_id, "issue_id": issue["id"]},
                        project_id, record)
    parent = state.get(marker(repository, item["parent"])) if item["parent"] else None
    if parent is None or not parent.get("issue_id"):
        raise Refusal("parent issue mapping required")
    board.check_parent(parent["number"], issue["number"])
    current = board.parent(issue["number"])
    if current is not None:
        if current["id"] != parent["issue_id"]:
            raise Refusal("issue already has a different parent")
        return {"action": "verified", "issue_id": issue["id"], "parent_id": current["id"]}
    if record.get("pending_parent"):
        raise Refusal("unknown parent outcome requires reconciliation")
    return _preview(key, "parent-link",
                    {"number": parent["number"], "issue_number": issue["number"],
                     "issue_id": issue["id"], "parent_id": parent["issue_id"]},
                    str(parent["number"]), record)


def _preview(key: str, action: str, payload: dict, target: str, prior: dict | None) -> dict:
    """Return only the precise effect and fields that the approver reviews."""
    safe(payload)
    return {"key": key, "action": action, "payload": payload, "target": target,
            "digest": digest(payload), "protected_fields": PROTECTED, "prior": prior}


async def perform(
    preview: dict, state: dict, send: Callable, board: Any,
    persist: Callable[[], None] = lambda: None,
) -> dict:
    """Reserve before one approved effect and verify its identity and content."""
    action = preview["action"]
    if action == "verified":
        return preview
    key, payload = preview["key"], preview["payload"]
    record = state.get(key)
    if action == "create":
        state[key] = {"state": "pending", "payload": payload, "creator": board.actor()}
    elif action == "update-content":
        record["pending_content"] = {
            "version": payload["version"], "creator": board.actor(),
            "issue_id": payload["issue_id"], "payload": dict(payload),
            "payload_digest": digest(payload),
        }
    elif action == "project-membership":
        record["pending_project"] = payload["project_id"]
    elif action == "parent-link":
        record["pending_parent"] = payload["parent_id"]
    persist()
    try:
        result = await send(action, payload)
    except NotSent:
        if action == "create":
            state.pop(key, None)
        elif action == "update-content":
            record.pop("pending_content", None)
        elif action == "project-membership":
            record.pop("pending_project", None)
        elif action == "parent-link":
            record.pop("pending_parent", None)
        persist()
        raise
    if action == "create":
        issue = board.issue(result["number"])
        if (issue.get("creator") != state[key]["creator"]
                or issue["id"] != result["id"] or issue["title"] != payload["title"]) or (
            issue.get("body") != payload["body"]
        ):
            raise Refusal("created issue readback differs")
        state[key] = {"number": issue["number"], "issue_id": issue["id"], "state": "verified",
                      "body": issue["body"], "creator": issue["creator"]}
    elif action == "update-content":
        comments = [c for c in board.comments(payload["number"]) if c["id"] == result["id"]]
        if (len(comments) != 1 or comments[0]["body"] != payload["body"]
                or comments[0].get("creator") != record["pending_content"]["creator"]):
            raise Refusal("projected comment readback differs")
        _remember_comment(record, payload["version"], comments[0])
    elif action == "project-membership":
        matches = [i for i in board.project_items(payload["project_id"])
                   if i["content"]["id"] == payload["issue_id"]]
        if len(matches) != 1 or matches[0]["id"] != result["id"]:
            raise Refusal("Project membership readback differs")
        record.setdefault("projects", {})[payload["project_id"]] = result["id"]
        record.pop("pending_project", None)
    else:
        current = board.parent(payload["issue_number"])
        if current is None or current["id"] != payload["parent_id"]:
            raise Refusal("parent relationship readback differs")
        record.pop("pending_parent", None)
    persist()
    return {"action": "verified", **state[key],
            **({"project_item_id": result["id"]} if action == "project-membership" else {})}


def _load(path: Path) -> Any:
    """Import a fixed installed runtime without accepting source text as code."""
    name = "_github_working_view_" + hashlib.sha256(str(path).encode()).hexdigest()
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None or path.resolve(strict=True) != path:
        raise Refusal("trusted runtime unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_content = _load(Path(__file__).with_name("projection_content.py"))


def core_runtime(repository: Path | None = None) -> Any:
    """Resolve core from the independent trusted installation."""
    sibling = Path(__file__).resolve().parents[2] / "work-intake/scripts/refresh.py"
    candidates = [sibling, Path.home() / ".agents/skills/work-intake/scripts/refresh.py",
                  Path.home() / ".codex/skills/work-intake/scripts/refresh.py"]
    with contextlib.suppress(importlib.metadata.PackageNotFoundError):
        dist = importlib.metadata.distribution("agentbundle")
        candidates.append(Path(str(dist.locate_file("agentbundle/_data/work_intake_refresh.py"))))
    for candidate in candidates:
        if candidate != sibling and candidate.is_relative_to(repository or Path.cwd()):
            continue
        if candidate.is_file() and candidate.resolve(strict=True) == candidate:
            return _load(candidate)
    raise Refusal("install the core work-intake runtime")


def _git(root: Path, *args: str) -> str:
    """Read verified checkout metadata without inherited Git overrides."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.check_output(["git", "-C", str(root), *args], env=env,
                                   text=True, stderr=subprocess.DEVNULL, timeout=10).strip()


@contextlib.contextmanager
def ledger(root: Path) -> Generator[tuple[dict, Callable[[], None]], None, None]:
    """Serialize checked claims in common Git metadata and fsync each reservation."""
    import fcntl

    common = Path(_git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with contextlib.ExitStack() as stack:
        fd = os.open("/", flags)
        stack.callback(os.close, fd)
        ancestry = []
        for part in common.parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            ancestry.append((fd, part, child))
            fd = child
            stack.callback(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        name = "github-working-view.json"
        try:
            source = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        except FileNotFoundError:
            data = {}
            expected = None
        else:
            with os.fdopen(source, "rb") as stream:
                info = os.fstat(stream.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or info.st_size > 4 * 1024 * 1024 or info.st_uid != os.getuid()):
                    raise Refusal("unsafe mapping ledger")
                data = json.loads(stream.read(4 * 1024 * 1024 + 1))
                expected = info
        if not isinstance(data, dict):
            raise Refusal("invalid mapping ledger")

        def persist() -> None:
            """Commit the locked mapping with an exclusive file and atomic rename."""
            nonlocal expected
            for parent, part, child in ancestry:
                if not os.path.samestat(os.stat(part, dir_fd=parent, follow_symlinks=False),
                                       os.fstat(child)):
                    raise Refusal("mapping directory changed")
            try:
                named = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                named = None
            if ((expected is None) != (named is None)
                    or expected is not None and not os.path.samestat(expected, named)):
                raise Refusal("mapping ledger changed")
            raw = json.dumps(data, sort_keys=True).encode()
            if len(raw) > 4 * 1024 * 1024:
                raise Refusal("mapping ledger full")
            temporary = "github-working-view-" + uuid4().hex
            output = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=fd)
            try:
                with os.fdopen(output, "wb") as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
                os.fsync(fd)
                expected = os.stat(name, dir_fd=fd, follow_symlinks=False)
            finally:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(temporary, dir_fd=fd)

        yield data, persist


class Github:
    """Use fixed-host shell-free gh API requests with bounded paginated reads."""

    def __init__(self, repository: str, runner: Callable | None = None) -> None:
        if not REPO.fullmatch(repository) or any(p in {".", ".."} for p in repository.split("/")):
            raise Refusal("invalid repository")
        self.repository = repository
        self.runner = runner or self._run

    @staticmethod
    def _run(argv: list[str], **kwargs: Any) -> Any:
        """Reuse intake's bounded two-pipe command boundary for provider calls."""
        path = (Path(__file__).resolve().parents[2]
                / "github-brief-intake/scripts/intake_adapter.py")
        result = _load(path)._run_gh_bounded(
            argv, timeout=30, max_bytes=8 * 1024 * 1024, input=kwargs.get("input"))
        return subprocess.CompletedProcess(argv, result.returncode,
                                           result.stdout.encode(), result.stderr.encode())

    def request(self, path: str, *, method: str = "GET", payload: dict | None = None,
                pages: bool = False) -> Any:
        """Send JSON through stdin to a fixed GitHub destination."""
        argv = ["gh", "api", "--hostname", "github.com", "--method", method, path]
        if pages:
            argv.extend(["--paginate", "--slurp"])
        if payload is not None:
            argv.extend(["--input", "-"])
        result = self.runner(argv, input=json.dumps(payload).encode() if payload else None,
                             capture_output=True, check=True, timeout=30, shell=False)
        if len(result.stdout) > 8 * 1024 * 1024:
            raise Refusal("provider response exceeds limit")
        data = json.loads(result.stdout)
        if isinstance(data, dict) and data.get("errors"):
            raise Refusal("provider returned incomplete data")
        return data

    def actor(self) -> str:
        """Read the authenticated immutable node identity without retaining account data."""
        value = self.request("user").get("node_id")
        if not isinstance(value, str) or not NODE.fullmatch(value):
            raise Refusal("authenticated identity unavailable")
        return value

    def search(self) -> list[dict]:
        """Acquire complete repository issue pages before deciding to create."""
        pages = self.request(f"repos/{self.repository}/issues?state=all&per_page=100", pages=True)
        issues = [i for page in pages for i in page if "pull_request" not in i]
        if len(issues) > 100000:
            raise Refusal("repository issue scope too large")
        return [self._issue(i) for i in issues]

    def _issue(self, value: dict) -> dict:
        """Retain only immutable identity, title, body and observed revision."""
        number, identity = value.get("number"), value.get("node_id")
        if value.get("repository_url", "").lower() != (
            f"https://api.github.com/repos/{self.repository}".lower()
        ):
            raise Refusal("issue left the selected repository")
        if (not isinstance(number, int) or isinstance(number, bool) or number < 1
                or not isinstance(identity, str) or not NODE.fullmatch(identity)
                or not isinstance(value.get("title"), str)
                or value.get("body") is not None and not isinstance(value["body"], str)
                or not isinstance(value.get("updated_at"), str)):
            raise Refusal("invalid issue readback")
        return {"number": number, "id": identity, "title": value["title"],
                "body": value.get("body") or "", "updated_at": value["updated_at"],
                "creator": value.get("user", {}).get("node_id")}

    def issue(self, number: int) -> dict:
        """Read one repository-scoped issue by its validated local number."""
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            raise Refusal("invalid issue number")
        issue = self._issue(self.request(f"repos/{self.repository}/issues/{number}"))
        if issue["number"] != number:
            raise Refusal("issue number changed")
        return issue

    def claim_comments(self) -> list[dict]:
        """Acquire all repository comment carriers with verified repository issue URLs."""
        pages = self.request(
            f"repos/{self.repository}/issues/comments?per_page=100", pages=True)
        rows = [comment for page in pages for comment in page]
        if len(rows) > 100000:
            raise Refusal("repository comment scope too large")
        result = []
        issue_url = re.compile(
            rf"https://api\.github\.com/repos/{re.escape(self.repository)}/issues/([1-9][0-9]*)",
            re.I,
        )
        for comment in rows:
            match = issue_url.fullmatch(comment.get("issue_url", ""))
            if match is None or not isinstance(comment.get("body"), str):
                raise Refusal("invalid repository comment scope")
            result.append({"number": int(match[1]), "body": comment["body"]})
        return result

    def comments(self, number: int) -> list[dict]:
        """Acquire all comment pages to reconcile one versioned projection."""
        pages = self.request(
            f"repos/{self.repository}/issues/{number}/comments?per_page=100", pages=True)
        rows = [comment for page in pages for comment in page]
        if len(rows) > 100000:
            raise Refusal("comment scope too large")
        result = []
        for comment in rows:
            if (not isinstance(comment["id"], int) or comment["id"] < 1
                    or not isinstance(comment["body"], str)):
                raise Refusal("invalid comment identity")
            result.append({"id": str(comment["id"]), "body": comment["body"],
                           "creator": comment.get("user", {}).get("node_id")})
        return result

    def project_items(self, project: str) -> list[dict]:
        """Read each selected Project page and retain issue membership identity."""
        if not NODE.fullmatch(project):
            raise Refusal("invalid Project identity")
        result: list[dict] = []
        cursor = None
        page_count = 0
        while True:
            page_count += 1
            if page_count > 1000:
                raise Refusal("Project page budget exceeded")
            query = """query($id:ID!,$cursor:String){node(id:$id){... on ProjectV2{
id items(first:100,after:$cursor){nodes{id content{... on Issue{id}}}
pageInfo{hasNextPage endCursor}}}}}"""
            data = self.request("graphql", method="POST",
                                payload={"query": query, "variables":
                                         {"id": project, "cursor": cursor}})
            node = data.get("data", {}).get("node")
            if not isinstance(node, dict) or node.get("id") != project:
                raise Refusal("Project unavailable")
            items = node["items"]
            for item in items["nodes"]:
                if item.get("content") is None:
                    continue
                if not isinstance(item["id"], str) or not NODE.fullmatch(item["id"]):
                    raise Refusal("invalid Project item identity")
                content = item["content"]
                if not isinstance(content, dict):
                    raise Refusal("invalid Project item content")
                if "id" not in content:
                    continue
                if not isinstance(content["id"], str) or not NODE.fullmatch(content["id"]):
                    raise Refusal("invalid Project content identity")
                result.append(item)
            info = items["pageInfo"]
            if not info["hasNextPage"]:
                return result
            if not info.get("endCursor") or info["endCursor"] == cursor or len(result) > 100000:
                raise Refusal("incomplete Project pagination")
            cursor = info["endCursor"]

    def parent(self, number: int) -> dict | None:
        """Read a native parent relationship, preserving denied reads as refusals."""
        try:
            raw = self.request(f"repos/{self.repository}/issues/{number}/parent")
        except subprocess.CalledProcessError as exc:
            # gh uses stderr for a 404. Do not expose the response body.
            diagnostic = exc.stderr or ""
            if isinstance(diagnostic, bytes):
                diagnostic = diagnostic.decode("utf-8", errors="replace")
            if re.search(r"\(HTTP 404\)\s*$", diagnostic.strip()):
                return None
            raise
        return self._issue(raw)

    def check_parent(self, parent: int, child: int) -> None:
        """Check selected native depth and capacity against complete remote observations."""
        path = Path(__file__).resolve().parents[1] / "references/sub-issue-limits.json"
        if path.resolve(strict=True) != path:
            raise Refusal("unsafe vendor limits")
        limits = json.loads(path.read_text())
        maximum, capacity = limits["nested_levels"], limits["children_per_parent"]
        pages = self.request(
            f"repos/{self.repository}/issues/{parent}/sub_issues?per_page=100", pages=True)
        children = [self._issue(issue) for page in pages for issue in page]
        if len(children) >= capacity and child not in {i["number"] for i in children}:
            raise Refusal(f"parent child capacity {capacity} exceeded")
        seen, current, depth = {child}, parent, 1
        while True:
            if current in seen:
                raise Refusal("parent relationship cycle")
            seen.add(current)
            ancestor = self.parent(current)
            if ancestor is None:
                break
            current = ancestor["number"]
            depth += 1
            if depth > maximum:
                raise Refusal(f"native nesting depth {maximum} exceeded")
        frontier, walked = [child], set(seen) - {child}
        while frontier:
            next_level: list[int] = []
            for number in frontier:
                if number in walked or len(walked) > 100000:
                    raise Refusal("invalid or oversized child hierarchy")
                walked.add(number)
                pages = self.request(
                    f"repos/{self.repository}/issues/{number}/sub_issues?per_page=100",
                    pages=True,
                )
                next_level.extend(self._issue(i)["number"] for page in pages for i in page)
            if not next_level:
                return
            depth += 1
            if depth > maximum:
                raise Refusal(f"native nesting depth {maximum} exceeded")
            frontier = next_level

    async def send(self, action: str, payload: dict) -> dict:
        """Execute one effect after the shared core dispatcher persisted its grant."""
        if action == "create":
            return self._issue(self.request(f"repos/{self.repository}/issues", method="POST",
                                            payload=payload))
        if action == "update-content":
            try:
                current = self.issue(payload["number"])
                if (current["id"] != payload["issue_id"]
                        or current["updated_at"] != payload["prior_revision"]):
                    raise NotSent("issue changed since preview")
            except Exception:
                raise NotSent("content preflight refused before transport") from None
            result = self.request(
                f"repos/{self.repository}/issues/{payload['number']}/comments", method="POST",
                payload={"body": payload["body"]},
            )
            if not isinstance(result.get("id"), int) or result["id"] < 1:
                raise Refusal("invalid created comment identity")
            return {"id": str(result["id"])}
        if action == "project-membership":
            query = """mutation($project:ID!,$issue:ID!){
addProjectV2ItemById(input:{projectId:$project,contentId:$issue}){item{id}}}"""
            response = self.request("graphql", method="POST",
                                    payload={"query": query, "variables": {
                                        "project": payload["project_id"],
                                        "issue": payload["issue_id"]}})
            return response["data"]["addProjectV2ItemById"]["item"]
        if action == "parent-link":
            try:
                self.check_parent(payload["number"], payload["issue_number"])
                parent = self.issue(payload["number"])
                child = self.request(f"repos/{self.repository}/issues/{payload['issue_number']}")
                observed = self._issue(child)
                if (parent["id"] != payload["parent_id"]
                        or observed["id"] != payload["issue_id"]
                        or observed["number"] != payload["issue_number"]
                        or not isinstance(child.get("id"), int)):
                    raise Refusal("parent or child identity changed")
            except Exception:
                raise NotSent("parent preflight refused before transport") from None
            raw = self.request(f"repos/{self.repository}/issues/{payload['number']}/sub_issues",
                               method="POST", payload={"sub_issue_id": child["id"]})
            return {"id": raw.get("node_id", payload["issue_id"])}
        raise Refusal("unsupported capability")


def _dispatch(
    root: Path, args: argparse.Namespace, tree: dict, preview: dict, board: Github,
) -> Callable:
    """Prepare all local grant inputs before reserving the provider operation."""
    if not args.authority or not args.confirmation:
        raise NotSent("authority ledger and confirmation required")
    core = core_runtime(root)
    authority = core._confined_existing_file(root, args.authority)
    policy_file = core._policy_file(root)
    policy_raw = policy_file.read_bytes()
    store = core.RemoteReceiptStore.open(
        repository_root=root, artifact_path=args.authority,
        expected_artifact_digest=core.digest_bytes(authority.read_bytes()),
        expected_policy_digest=core.digest_bytes(policy_raw),
    )
    policy = core.parse_refresh_authorization_policy(policy_raw.decode())
    confirmation_data = json.loads(
        core._confined_existing_file(root, args.confirmation).read_text()
    )
    approval = core.RemoteConfirmation.issue(
        confirmation_id=confirmation_data["confirmation_id"],
        binding=core.ConfirmationBinding(**confirmation_data["binding"]),
        approver=core.ApproverEvidence(**confirmation_data["approver"]),
        confirmed_at=datetime.fromisoformat(
            confirmation_data["confirmed_at"].replace("Z", "+00:00")),
    )
    profile_path = Path(__file__).resolve().parents[1] / "references/working-view-profile.json"
    if profile_path.resolve(strict=True) != profile_path:
        raise NotSent("unsafe provider profile")
    profile = json.loads(profile_path.read_text())
    if (profile.get("id") != "github-default" or profile.get("version") != "1.0"
            or set(profile.get("capabilities", [])) != ACTIONS
            or profile.get("host") != "github.com"
            or profile.get("create_fields") != ["title", "body"]
            or profile.get("return_carrier") != "versioned-comment"):
        raise NotSent("unsupported provider profile")
    registry = core.RefreshProcessorRegistry()

    async def handler(_target: str, payload: dict, _receipt: Any) -> dict:
        """Re-verify the canonical checkout immediately before provider transport."""
        try:
            _canonical(root, args, tree)
        except Exception:
            raise core.RemoteActionNotSent() from None
        try:
            return await board.send(preview["action"], payload)
        except NotSent:
            raise core.RemoteActionNotSent() from None

    registry.register(core.ProcessorRegistration(
        name="github-working-view", profile_id="github-default", profile_version="1.0",
        capabilities=frozenset(ACTIONS), create=handler,
        projection_handlers=dict.fromkeys(ACTIONS - {"create"}, handler),
    ))
    binding = core.ConfirmationBinding(
        args.authority, tree["revision"], "github-default", "1.0",
        f"gh://github.com/{tree['repository']}", preview["action"],
        preview["target"], core.canonical_payload_digest(preview["payload"]),
    )

    async def send(action: str, payload: dict) -> dict:
        """Distinguish refused grants from effects that require remote reconciliation."""
        try:
            _canonical(root, args, tree)
            if action == "update-content":
                current = board.issue(payload["number"])
                if (current["id"] != payload["issue_id"]
                        or current["updated_at"] != payload["prior_revision"]):
                    raise NotSent("issue changed before dispatch")
            return await core.dispatch_remote_action(
                registry, binding, payload, approval, policy, store, datetime.now(UTC))
        except core.RefreshRefusal as exc:
            if str(exc) == "remote_effect_unknown":
                raise Refusal("remote outcome requires reconciliation") from None
            raise NotSent("confirmation refused before transport") from None
    return send


def _export(exporter: Any, root: Path, args: argparse.Namespace) -> dict:
    """Carry only named, screened export diagnostics through the public provider."""
    try:
        return exporter.export(root, args.source, args.source_repository or None)
    except ValueError as exc:
        reason = str(exc)
        if isinstance(exc, exporter.ProjectionRefusal) and len(reason) <= 300:
            safe(reason)
            raise Refusal(reason) from None
        raise Refusal("canonical export refused") from None


def _canonical(root: Path, args: argparse.Namespace, supplied: dict) -> None:
    """Re-export from trusted invocation paths and compare all projected source fields."""
    exporter = _load(Path(__file__).resolve().with_name("export_working_view.py"))
    actual = _export(exporter, root, args)
    if actual != supplied:
        raise Refusal("canonical export changed")


def main(argv: list[str] | None = None, *, runner: Callable | None = None) -> int:
    """Print one exact preview or verified result from the installed command."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("preview", "apply", "report-evidence"))
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--source", action="append", required=True)
    parser.add_argument("--source-repository", type=Path, action="append")
    parser.add_argument("--tree", type=Path)
    parser.add_argument("--item")
    parser.add_argument("--operation", choices=sorted(OPERATIONS), default="issue")
    parser.add_argument("--link", type=int)
    parser.add_argument("--project-id")
    parser.add_argument("--authority")
    parser.add_argument("--confirmation")
    parser.add_argument("--approved-digest")
    args = parser.parse_args(argv)
    try:
        root = args.repository.resolve(strict=True)
        if Path(_git(root, "rev-parse", "--show-toplevel")).resolve() != root:
            raise Refusal("select repository root")
        exporter = _load(Path(__file__).resolve().with_name("export_working_view.py"))
        tree = _export(exporter, root, args)
        if args.tree:
            core = core_runtime(root)
            supplied = json.loads(core._confined_existing_file(
                root, args.tree.as_posix()).read_text())
            if supplied != tree:
                raise Refusal("tree differs from canonical records")
        if args.command == "report-evidence":
            repo = tree["repository"]
            mappings = {}
            with ledger(root) as (state, _):
                for row in tree["items"]:
                    record = state.get(marker(repo, row["identity"]), {})
                    linked = (record.get("state") == "linked"
                              and record.get("projection_version") in record.get("comments", {}))
                    if record.get("state") != "verified" and not linked:
                        continue
                    key = f"github:{repo}#{record['number']}"
                    if key in mappings:
                        raise Refusal("ambiguous verified mapping")
                    mappings[key] = {"canonical_id": row["identity"],
                                     "issue_id": record["issue_id"],
                                     "disposition": "at-or-above", "intent_backed": True}
            print(json.dumps({"scope": {"provider": "github", "repository": repo},
                              "items": mappings}, sort_keys=True))
            return 0
        if not args.item:
            raise Refusal("select a canonical item")
        item = next(i for i in tree["items"] if i["identity"] == args.item)
        board = Github(tree["repository"], runner)
        with ledger(root) as (state, persist):
            result = prepare(tree["repository"], item, state, board, args.operation,
                             link=args.link, project_id=args.project_id, revision=tree["revision"])
            if args.command == "apply" and result["action"] != "verified":
                if result["digest"] != args.approved_digest:
                    raise NotSent("approved payload digest differs")
                send = _dispatch(root, args, tree, result, board)
                result = asyncio.run(perform(result, state, send, board, persist))
            if args.command == "apply":
                persist()
        safe(result)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Refusal as exc:
        print(json.dumps({"action": "refused", "code": 2, "reason": str(exc)[:300]}))
        return 2
    except (Exception, KeyboardInterrupt):
        print(json.dumps({"action": "refused", "code": 2}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
