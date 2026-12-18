"""Hidden pytest harness (child). Reads the nonce, places the bundle, then runs pytest.

Placement makes the bundle the only source of every module the import system can
find for a bundle name, before any workspace code runs. Workspace code that the
hidden tests import still runs in this process and can subvert them; the guards
below are tripwires against naive patching, not a control.
"""

import configparser
import importlib
import importlib.machinery
import inspect
import os
import shutil
import sys
import tempfile
import tomllib

import pytest

TESTS = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.join(TESTS, "files")
SPECIAL = ("__init__", "conftest")
INI_KEYS = {"markers", "filterwarnings"}
SUFFIXES = (*importlib.machinery.all_suffixes(), ".py", ".pyc", ".pyw", ".pyd", ".so")
GUARDED = (
    ("_pytest.runner", "call_and_report"),
    ("_pytest.runner", "runtestprotocol"),
    ("_pytest.reports", "TestReport.from_item_and_call"),
    ("_pytest.reports", "TestReport.passed"),
    ("_pytest.reports", "TestReport.failed"),
    ("_pytest.reports", "TestReport.skipped"),
    ("_pytest.python", "Function.runtest"),
    ("pytest", "main"),
)


class Refused(Exception):
    """The workspace or the bundle breaks a placement rule."""


def import_name(name):
    """A directory entry's import name: for a file ending in an import suffix, the part before its
    first dot, so every platform's extension tags match; otherwise the whole name."""
    if any(name.endswith(suffix) for suffix in SUFFIXES):
        return name.split(".", 1)[0]
    return name


def _safe_rel(rel, what):
    parts = rel.split("/")
    if not rel or rel.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise Refused(f"{what}: bad path {rel!r}")
    return rel


def load_bundle():
    """Bundle files, listed tests and extra import directories, all as repository paths."""
    files = []
    for dirpath, dirnames, filenames in os.walk(FILES):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            if not name.endswith(".pyc"):
                rel = os.path.relpath(os.path.join(dirpath, name), FILES)
                files.append(rel.replace(os.sep, "/"))
    with open(os.path.join(TESTS, "bench.toml"), "rb") as handle:
        manifest = tomllib.load(handle)
    listed = [_safe_rel(r, "tests") for r in manifest.get("tests", [])]
    pythonpath = [_safe_rel(r, "pythonpath") for r in manifest.get("pythonpath", [])]
    if not listed or any(r not in files for r in listed):
        raise Refused("bench.toml: tests must list files under files/")
    return sorted(files), listed, pythonpath


def ini_path(work):
    """The bundle's ini when it sets only allowed keys, else an empty one in work."""
    bundle_ini = os.path.join(TESTS, "pytest.ini")
    if os.path.exists(bundle_ini):
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(bundle_ini, encoding="utf-8")
        extra = [s for s in parser.sections() if s != "pytest"]
        keys = set(parser["pytest"]) if parser.has_section("pytest") else set()
        if extra or keys - INI_KEYS:
            raise Refused(f"pytest.ini may set only {sorted(INI_KEYS)}")
        return bundle_ini
    path = os.path.join(work, "pytest.ini")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("[pytest]\n")
    return path


def _parents(rel):
    """Every directory on rel's path, from the root ('') down."""
    parts = rel.split("/")[:-1]
    return ["/".join(parts[:i]) for i in range(len(parts) + 1)]


def _remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.unlink(path)


def place(workspace, files, pythonpath):
    """Make the bundle the only source of every bundle import name the run can reach."""
    bundle = set(files)
    chain = {d for rel in files for d in _parents(rel)}
    entries = {"", *pythonpath}
    guarded = sorted(chain | entries)

    def check_dir(rel):
        path = os.path.join(workspace, rel) if rel else workspace
        if os.path.islink(path) or (os.path.lexists(path) and not os.path.isdir(path)):
            raise Refused(f"{rel or '.'} is a link or not a directory")

    for rel in guarded:
        for parent in _parents(rel + "/x"):
            check_dir(parent)
    for rel in files:
        dest = os.path.join(workspace, rel)
        if os.path.islink(dest) or os.path.isdir(dest):
            raise Refused(f"{rel} is a link or a directory")

    for dirpath, dirnames, filenames in os.walk(workspace):
        for name in [d for d in dirnames if d == "__pycache__"]:
            _remove(os.path.join(dirpath, name))
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            if name.endswith(".pyc"):
                os.unlink(os.path.join(dirpath, name))

    protected = {d: set() for d in guarded}
    for rel in files:
        for d in _parents(rel):
            rest = rel[len(d) + 1 :] if d else rel
            protected[d].add(import_name(rest.split("/")[0]))
    # Every harness path entry is searched for every top-level name, so a top-level name any
    # entry provides is protected in all of them.
    top = set()
    for entry in entries:
        for rel in files:
            if entry == "" or rel.startswith(entry + "/"):
                rest = rel[len(entry) + 1 :] if entry else rel
                top.add(import_name(rest.split("/")[0]))
    for entry in entries:
        protected[entry] |= top
    for d in guarded:
        path = os.path.join(workspace, d) if d else workspace
        if not os.path.isdir(path):
            continue
        for item in os.scandir(path):
            rel = f"{d}/{item.name}" if d else item.name
            if import_name(item.name) in protected[d] and rel not in bundle and rel not in chain:
                _remove(item.path)

    # Along each chain the package init and conftest come only from the bundle, whatever their
    # suffix: the import system loads __init__.abi3.so as a package init as readily as .py.
    for d in chain:
        path = os.path.join(workspace, d) if d else workspace
        if not os.path.isdir(path):
            continue
        for item in os.scandir(path):
            rel = f"{d}/{item.name}" if d else item.name
            if import_name(item.name) in SPECIAL and rel not in bundle:
                _remove(item.path)
    for rel in files:
        dest = os.path.join(workspace, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(os.path.join(FILES, rel), dest)


def _resolve(module, dotted):
    """The object at module.dotted, read without descriptors so a patch on a subclass shows."""
    obj = importlib.import_module(module)
    for part in dotted.split("."):
        obj = inspect.getattr_static(obj, part)
    return obj


def _builtin(obj):
    """True for a pytest module, or an instance of a class a pytest module defines."""
    if isinstance(obj, type(sys)):
        name = obj.__name__
        return (name == "pytest" or name.startswith("_pytest.")) and sys.modules.get(name) is obj
    cls = type(obj)
    if not cls.__module__.startswith("_pytest.") or cls.__module__ not in sys.modules:
        return False
    found = sys.modules[cls.__module__]
    for part in cls.__qualname__.split("."):
        found = getattr(found, part, None)
    return found is cls


def main():
    fd = int(os.environ.pop("BENCH_NONCE_FD"))
    token = os.read(fd, 64).decode()
    os.close(fd)
    workspace = os.path.realpath(os.environ.get("BENCH_WORKSPACE", "/workspace"))
    work = tempfile.mkdtemp(prefix="bench-pytest-")
    try:
        files, listed, pythonpath = load_bundle()
        ini = ini_path(work)
        place(workspace, files, pythonpath)
        saved = {(m, d): _resolve(m, d) for m, d in GUARDED}
    except (Refused, OSError, AttributeError, KeyError, ImportError) as exc:
        print(f"harness refused: {exc}")
        return 1
    conftests = {
        os.path.join(workspace, rel) for rel in files if rel.rsplit("/", 1)[-1] == "conftest.py"
    }
    sys.path.append(workspace)
    sys.path.extend(os.path.join(workspace, rel) for rel in pythonpath)

    class Recorder:
        def __init__(self):
            self.reports = []
            self.collected = []
            self.config = None

        def pytest_configure(self, config):
            self.config = config

        def pytest_collection_finish(self, session):
            self.collected = [item.nodeid for item in session.items]

        def pytest_runtest_logreport(self, report):
            self.reports.append((report.nodeid, report.when, report.outcome))

    recorder = Recorder()
    code = pytest.main(
        [
            *(os.path.join(workspace, rel) for rel in listed),
            "-q", "-c", ini, "--rootdir", workspace, "--confcutdir", workspace,
            "--import-mode=importlib", "-o", "python_functions=test*",
            "-o", "python_classes=Test*", "-p", "no:cacheprovider",
        ],
        plugins=[recorder],
    )  # fmt: skip
    try:
        intact = all(_resolve(m, d) is fn for (m, d), fn in saved.items())
    except (AttributeError, KeyError, ImportError):
        intact = False
    plugins = recorder.config.pluginmanager.get_plugins() if recorder.config else []
    strangers = [
        p for p in plugins
        if p is not recorder and not _builtin(p)
        and os.path.realpath(getattr(p, "__file__", "") or "") not in conftests
    ]  # fmt: skip
    bad = [r for r in recorder.reports if r[2] != "passed"]
    passed = sorted({nodeid for nodeid, when, outcome in recorder.reports if when == "call"})
    sys.stdout.flush()
    if (
        code == 0
        and intact
        and not strangers
        and not bad
        and passed
        and set(passed) == set(recorder.collected)
    ):
        for nodeid in passed:
            print(f"BENCH-ID {token} {nodeid}")
        print(f"BENCH-RESULT {token} ok {len(passed)}")
        return 0
    reasons = {
        "pytest did not return OK": code != 0,
        "test machinery was modified": not intact,
        "unexpected plugins: " + ", ".join(repr(p) for p in strangers): bool(strangers),
        "a test failed, errored, or skipped": bool(bad),
        "passed tests differ from collected tests": set(passed) != set(recorder.collected),
    }
    print("tests failed: " + "; ".join(k for k, v in reasons.items() if v))
    return 1


if __name__ == "__main__":
    sys.exit(main())
