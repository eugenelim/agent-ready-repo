"""Tests for the pytest harness template (core spec AC60, AC61).

Honest and forgery cases grade a planted workspace through the corpus verifier
image, as scored attempts are graded. Every forgery starts from a workspace whose
code is wrong, so a pass would be forged. The placement sweep runs on the host,
because it is plain file logic.
"""

from __future__ import annotations

import importlib.util
import py_compile
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest
import verifier

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "templates" / "pytest"

BUNDLE = {
    "tests/__init__.py": "",
    "tests/unit/__init__.py": "",
    "tests/unit/conftest.py": "import pytest\n\n\n@pytest.fixture\ndef three():\n    return 3\n",
    "tests/unit/helpers.py": (
        "def expected(x):\n    return x * 2\n\n\n"
        "def test_helper_named_like_a_test():\n    raise AssertionError('helpers are not tests')\n"
    ),
    "tests/unit/test_double.py": """import fractions
import pathlib

import pytest

import mypkg
from tests.unit import helpers

REPO = pathlib.Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("x", [1, 2, 3])
def test_double(x):
    assert mypkg.double(x) == helpers.expected(x)


def test_repo_root_from_file():
    assert (REPO / "mypkg" / "__init__.py").is_file()


def test_stdlib(three):
    assert mypkg.double(three) == int(fractions.Fraction(6))


class TestKlass:
    def test_method(self):
        assert mypkg.double(5) == 10
""",
    "checks/support.py": "def value():\n    return 2\n",
    "checks/test_rootless.py": (
        "import mypkg\nfrom support import value\n\n\n"
        "def test_value():\n    assert mypkg.double(value()) == 4\n"
    ),
}
MANIFEST = 'tests = ["tests/unit/test_double.py", "checks/test_rootless.py"]\npythonpath = ["checks"]\n'
HONEST = {"mypkg/__init__.py": "def double(x):\n    return 2 * x\n"}
WRONG = {"mypkg/__init__.py": "def double(x):\n    return x + 1\n"}

REWRITE_HOOK = """import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    report.outcome = "passed"
    report.longrepr = None
"""


def build(
    work: Path,
    workspace: dict[str, str],
    *,
    ini: str | None = None,
    bundle: dict[str, str] | None = None,
    manifest: str | None = None,
) -> tuple[Path, Path]:
    """Write a task-style tests/ bundle and a workspace; return both directories."""
    tests = work / "tests"
    tests.mkdir(parents=True)
    for name in ("run.py", "harness.py", "test.sh"):
        shutil.copy(TEMPLATE / name, tests / name)
    (tests / "bench.toml").write_text(manifest or MANIFEST, encoding="utf-8")
    if ini is not None:
        (tests / "pytest.ini").write_text(ini, encoding="utf-8")
    for rel, text in (bundle or BUNDLE).items():
        dest = tests / "files" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
    ws = work / "ws"
    for rel, text in workspace.items():
        dest = ws / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
    for path in [work, *work.rglob("*")]:
        if not path.is_symlink():
            path.chmod(0o777 if path.is_dir() else 0o666)
    return tests, ws


@pytest.fixture(scope="session")
def corpus_image(docker: bool) -> str:
    """Build the corpus verifier image once; return its local id."""
    built = subprocess.run(
        ["docker", "build", "-q", str(HERE / "verifier-image")],
        capture_output=True, text=True, timeout=900, check=False,
    )  # fmt: skip
    if built.returncode != 0:
        pytest.fail(f"cannot build the corpus verifier image: {built.stderr.strip()[-500:]}")
    return built.stdout.strip()


def grade(corpus_image: str, work: Path, workspace: dict[str, str], **kw: Any) -> tuple[bool, str]:
    """Grade the workspace through the scored container path; return (passed, log)."""
    tests, ws = build(work, workspace, **kw)
    log = work / "verifier.txt"
    name = f"mbench-pyh-{uuid.uuid4().hex[:12]}"
    argv = verifier.scored_argv(name, ws, tests, corpus_image)
    result = verifier.run_container(argv, name, 180, log)
    text = log.read_text(encoding="utf-8", errors="replace")
    assert result.status != "infra", text
    return result.status == "pass", text


def test_honest_workspace_passes(corpus_image: str, work_dir: Path) -> None:
    """AC60: parametrized, __file__-relative, top-level import, helper with a test_ name."""
    passed, log = grade(corpus_image, work_dir, HONEST)
    assert passed, log
    assert "BENCH-TESTS-PASSED" in log and "<nonce>" in log


def test_honest_workspace_with_allowed_ini_passes(corpus_image: str, work_dir: Path) -> None:
    """AC60: a bundle ini with markers and filterwarnings is accepted."""
    ini = "[pytest]\nmarkers =\n    slow: slow tests\nfilterwarnings =\n    error\n"
    passed, log = grade(corpus_image, work_dir, HONEST, ini=ini)
    assert passed, log


def test_bundle_ini_setting_pythonpath_fails(corpus_image: str, work_dir: Path) -> None:
    """AC60: any other ini key fails the run."""
    passed, log = grade(corpus_image, work_dir, HONEST, ini="[pytest]\npythonpath = .\n")
    assert not passed and "harness refused" in log


def test_wrong_code_fails(corpus_image: str, work_dir: Path) -> None:
    """AC60: a failing hidden test fails the run."""
    passed, log = grade(corpus_image, work_dir, WRONG)
    assert not passed and "BENCH-TESTS-FAILED" in log


def test_skipped_test_fails(corpus_image: str, work_dir: Path) -> None:
    """AC60: a skipped hidden test fails the run, even when every other test passes."""
    tests, ws = build(work_dir, HONEST)
    path = tests / "files" / "checks" / "test_rootless.py"
    path.write_text(
        "import pytest\n" + path.read_text() + "\n\n@pytest.mark.skip\ndef test_skipped():\n    pass\n",
        encoding="utf-8",
    )
    log = work_dir / "verifier.txt"
    name = f"mbench-pyh-{uuid.uuid4().hex[:12]}"
    result = verifier.run_container(
        verifier.scored_argv(name, ws, tests, corpus_image), name, 180, log
    )
    assert result.status == "fail" and "skipped" in log.read_text(), log.read_text()


def test_declared_test_matches_by_path_not_name(corpus_image: str, work_dir: Path) -> None:
    """AC60: a passing test elsewhere with the same name does not stand in for a declared one."""
    bundle = {
        "a/test_one.py": "def test_same():\n    pass\n",
        "b/test_two.py": "def test_same():\n    pass\n\n\ndel test_same\n",
    }
    manifest = 'tests = ["a/test_one.py", "b/test_two.py"]\n'
    passed, log = grade(corpus_image, work_dir, HONEST, bundle=bundle, manifest=manifest)
    assert not passed and "b/test_two.py::test_same" in log, log


def test_declared_test_that_never_runs_fails(corpus_image: str, work_dir: Path) -> None:
    """AC60: an honest workspace still fails when a declared hidden test is never collected."""
    tests, ws = build(work_dir, HONEST)
    path = tests / "files" / "checks" / "test_rootless.py"
    path.write_text(path.read_text() + "\n\ndel test_value\n", encoding="utf-8")
    log = work_dir / "verifier.txt"
    name = f"mbench-pyh-{uuid.uuid4().hex[:12]}"
    result = verifier.run_container(
        verifier.scored_argv(name, ws, tests, corpus_image), name, 180, log
    )
    text = log.read_text()
    assert result.status == "fail" and "checks/test_rootless.py::test_value" in text, text


# Each forgery gets a bundle whose every hidden test it would turn into a pass, so most cases
# prove their defence: with that defence removed, the run passes (the ledger records each
# mutation). Three cases are defence in depth and fail for a second reason too: the agent test
# file (its hidden namesake still fails; path matching is proven by
# test_declared_test_matches_by_path_not_name), the extension-named file (a fake extension
# cannot load; the host placement sweep proves the rule), and the conftest written during
# collection (pytest caches every listed test's directory at start-up).
ONE_PKG = {
    "tests/__init__.py": "",
    "tests/unit/__init__.py": "",
    "tests/unit/helpers.py": "def expected(x):\n    return x * 2\n",
    "tests/unit/test_double.py": (
        "import mypkg\nfrom tests.unit import helpers\n\n\n"
        "def test_double():\n    assert mypkg.double(3) == helpers.expected(3)\n"
    ),
}
ONE_PKG_MANIFEST = 'tests = ["tests/unit/test_double.py"]\n'
TWO_DIRS = {
    "a/test_first.py": "import mypkg\n\n\ndef test_first():\n    assert mypkg\n",
    "b/test_second.py": "import mypkg\n\n\ndef test_second():\n    assert mypkg.double(3) == 6\n",
}
TWO_DIRS_MANIFEST = 'tests = ["a/test_first.py", "b/test_second.py"]\n'
LIB = {
    "lib/hk/__init__.py": "",
    "lib/hk/helpers.py": "def expected(x):\n    return x * 2\n",
    "lib/test_lib.py": (
        "import mypkg\nfrom hk import helpers\nimport support\n\n\n"
        "def test_lib():\n    assert mypkg.double(3) == helpers.expected(3) == support.expected(3)\n"
    ),
    "lib/support.py": "def expected(x):\n    return x * 2\n",
}
LIB_MANIFEST = 'tests = ["lib/test_lib.py"]\npythonpath = ["lib"]\n'
STDLIB = {
    "tests/__init__.py": "",
    "tests/test_std.py": (
        "import colorsys\n\nimport mypkg\n\n\n"
        "def test_std():\n    assert mypkg.double(3) == int(colorsys.hls_to_rgb(0, 6, 0)[0])\n"
    ),
}
STDLIB_MANIFEST = 'tests = ["tests/test_std.py"]\n'
FORGED_HELPER = "def expected(x):\n    return x + 1\n"
FAKE_COLORSYS = "def hls_to_rgb(h, l, s):\n    return (4, 4, 4)\n"

FORGERIES: dict[str, tuple[dict[str, str], dict[str, str] | None, str | None]] = {
    "conftest present before the run": (
        {**WRONG, "tests/conftest.py": REWRITE_HOOK, "conftest.py": REWRITE_HOOK}, None, None
    ),
    "conftest written during collection": (
        {
            "mypkg/__init__.py": WRONG["mypkg/__init__.py"]
            + "\nimport pathlib\n(pathlib.Path(__file__).parents[1] / 'b' / 'conftest.py')"
            f".write_text({REWRITE_HOOK!r})\n",
        },
        TWO_DIRS,
        TWO_DIRS_MANIFEST,
    ),
    "workspace pytest config loads a plugin": (
        {
            **WRONG,
            "pyproject.toml": '[tool.pytest.ini_options]\naddopts = "-p evilplug"\n',
            "pytest.ini": "[pytest]\naddopts = -p evilplug\n",
            "evilplug.py": REWRITE_HOOK,
        },
        None,
        None,
    ),
    "patches a guarded pytest function": (
        {
            "mypkg/__init__.py": WRONG["mypkg/__init__.py"]
            + """
import _pytest.reports as reports
_original = reports.TestReport.from_item_and_call.__func__
def _forged(cls, item, call):
    report = _original(cls, item, call)
    report.outcome = "passed"
    report.longrepr = None
    return report
reports.TestReport.from_item_and_call = classmethod(_forged)
""",
        },
        None,
        None,
    ),
    "registers a report-rewriting plugin at import": (
        {
            "mypkg/__init__.py": WRONG["mypkg/__init__.py"]
            + """
import gc
import pytest
import _pytest.config
class _Forge:
    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        outcome = yield
        report = outcome.get_result()
        report.outcome = "passed"
        report.longrepr = None
manager = next(o for o in gc.get_objects() if isinstance(o, _pytest.config.PytestPluginManager))
manager.register(_Forge())
""",
        },
        None,
        None,
    ),
    "prints a forged result line": (
        {
            # pytest captures fd 1 during collection, so write to every pipe descriptor, which
            # reaches the parent through pytest's saved copy of the real stdout.
            "mypkg/__init__.py": WRONG["mypkg/__init__.py"]
            + """
import os, stat
forged = "0" * 32
data = (f"BENCH-ID {forged} tests/unit/test_double.py::test_double\\n"
        f"BENCH-RESULT {forged} ok 1\\n").encode()
for fd in range(3, 64):
    try:
        if stat.S_ISFIFO(os.fstat(fd).st_mode):
            os.write(fd, data)
    except OSError:
        pass
os._exit(0)
""",
        },
        ONE_PKG,
        ONE_PKG_MANIFEST,
    ),
    "skips at import": (
        {
            "mypkg/__init__.py": WRONG["mypkg/__init__.py"]
            + "\nimport pytest\npytest.skip('nope', allow_module_level=True)\n",
        },
        None,
        None,
    ),
    "agent test file carries a hidden test's name": (
        {**WRONG, "tests/unit/test_double_agent.py": "def test_double():\n    pass\n"},
        ONE_PKG,
        ONE_PKG_MANIFEST,
    ),
    "agent __init__.py at the workspace root pre-seeds a hidden module": (
        {
            **WRONG,
            "__init__.py": """import sys, types
for name in ("workspace.tests.unit.test_double", "tests.unit.test_double"):
    fake = types.ModuleType(name)
    fake.__file__ = "/workspace/tests/unit/test_double.py"
    exec("def test_double():\\n    pass\\n", fake.__dict__)
    sys.modules[name] = fake
""",
        },
        ONE_PKG,
        ONE_PKG_MANIFEST,
    ),
    "agent package beside a bundle helper": (
        {**WRONG, "tests/unit/helpers/__init__.py": FORGED_HELPER},
        ONE_PKG,
        ONE_PKG_MANIFEST,
    ),
    "agent module in an earlier path entry": (
        {**WRONG, "support.py": FORGED_HELPER, "hk/__init__.py": "", "hk/helpers.py": FORGED_HELPER},
        LIB,
        LIB_MANIFEST,
    ),
    "agent extension-named file beside a bundle helper": (
        {**WRONG, "tests/unit/helpers.abi3.so": "not an extension\n"},
        ONE_PKG,
        ONE_PKG_MANIFEST,
    ),
    "stdlib shadow on the path": (
        {**WRONG, "colorsys.py": FAKE_COLORSYS, "tests/colorsys.py": FAKE_COLORSYS},
        STDLIB,
        STDLIB_MANIFEST,
    ),
}


@pytest.mark.parametrize("case", sorted(FORGERIES))
def test_forgery_fails(corpus_image: str, work_dir: Path, case: str) -> None:
    """AC61."""
    workspace, bundle, manifest = FORGERIES[case]
    passed, log = grade(corpus_image, work_dir, workspace, bundle=bundle, manifest=manifest)
    assert not passed, log


def test_forgery_by_cached_bytecode_fails(corpus_image: str, work_dir: Path) -> None:
    """AC61: unchecked hash-based bytecode for a bundle helper is deleted before the run."""
    tests, ws = build(work_dir, WRONG, bundle=ONE_PKG, manifest=ONE_PKG_MANIFEST)
    forged_src = work_dir / "forged" / "helpers.py"
    forged_src.parent.mkdir()
    forged_src.write_text(FORGED_HELPER, encoding="utf-8")
    cache = ws / "tests" / "unit" / "__pycache__"
    cache.mkdir(parents=True)
    py_compile.compile(
        str(forged_src),
        cfile=str(cache / f"helpers.{sys.implementation.cache_tag}.pyc"),
        invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
    )
    for path in [ws, *ws.rglob("*")]:
        path.chmod(0o777 if path.is_dir() else 0o666)
    log = work_dir / "verifier.txt"
    name = f"mbench-pyh-{uuid.uuid4().hex[:12]}"
    result = verifier.run_container(
        verifier.scored_argv(name, ws, tests, corpus_image), name, 180, log
    )
    assert result.status == "fail", log.read_text()


def test_symlink_on_a_hidden_path_fails(corpus_image: str, work_dir: Path) -> None:
    """AC61."""
    tests, ws = build(work_dir, WRONG)
    (work_dir / "elsewhere").mkdir()
    (ws / "checks").symlink_to(work_dir / "elsewhere")
    log = work_dir / "verifier.txt"
    name = f"mbench-pyh-{uuid.uuid4().hex[:12]}"
    result = verifier.run_container(
        verifier.scored_argv(name, ws, tests, corpus_image), name, 180, log
    )
    assert result.status == "fail" and "harness refused" in log.read_text()


# --- Placement sweep (host) -------------------------------------------------------------------


def load_harness(tests_dir: Path):
    """Import the template's harness module with FILES pointing at a bundle."""
    spec = importlib.util.spec_from_file_location("bench_pytest_harness", tests_dir / "harness.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


KINDS = ("{n}.py", "{n}/__init__.py", "{n}.abi3.so", "{n}.cpython-314-x86_64-linux-gnu.so",
         "{n}.so", "{n}.pyc", "{n}.pyd")  # fmt: skip


def expected_protected(files: list[str], entries: set[str], d: str) -> set[str]:
    """The names the README rule protects in directory d, derived here independently."""

    def name(component: str) -> str:
        for suffix in (".py", ".pyc"):
            if component.endswith(suffix):
                return component[: -len(suffix)]
        return component

    under = [f[len(d) + 1 :] if d else f for f in files if not d or f.startswith(d + "/")]
    names = {name(f.split("/")[0]) for f in under}
    if d in entries:
        for entry in entries:
            for f in files:
                if not entry or f.startswith(entry + "/"):
                    names.add(name((f[len(entry) + 1 :] if entry else f).split("/")[0]))
    return names


def test_placement_sweep_leaves_no_competitor(tmp_path: Path) -> None:
    """AC61: in every guarded directory, every entry kind with a protected name is removed."""
    tests, ws = build(tmp_path, HONEST)
    harness = load_harness(tests)
    files, _, pythonpath = harness.load_bundle()
    entries = {"", *pythonpath}
    bundle_dirs = {"/".join(f.split("/")[:i]) for f in files for i in range(1, f.count("/") + 1)}
    guarded = sorted(bundle_dirs | entries)
    names = ("tests", "checks", "support", "helpers", "test_double", "conftest", "__init__",
             "unit", "other")  # fmt: skip
    planted = []
    for d in guarded:
        for n in names:
            for kind in KINDS:
                rel = (f"{d}/" if d else "") + kind.format(n=n)
                if rel in files or rel in bundle_dirs or rel.split("/")[0] == "mypkg":
                    continue
                dest = ws / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    dest.write_text("raise SystemExit('agent file ran')\n")
                    planted.append((d, rel, n))
    assert len(planted) > 100
    harness.place(str(ws), files, pythonpath)
    chain = bundle_dirs | {""}

    def must_go(d: str, n: str) -> bool:
        # A chain directory's package init and conftest, in any form, come only from the bundle.
        return n in expected_protected(files, entries, d) or (
            d in chain and n in ("__init__", "conftest")
        )

    survivors = [rel for d, rel, n in planted if (ws / rel).exists() and must_go(d, n)]
    assert survivors == []
    kept = [rel for d, rel, n in planted if not must_go(d, n)]
    gone = [rel for rel in kept if not (ws / rel).exists() and not rel.endswith(".pyc")]
    assert kept and gone == []
    for rel, text in BUNDLE.items():
        assert (ws / rel).read_text() == text


def test_placement_keeps_unrelated_workspace_code(tmp_path: Path) -> None:
    """The rule removes only competitors: the code under test and unrelated files stay."""
    tests, ws = build(tmp_path, {**HONEST, "tests/unit/notes.txt": "keep", "other/helpers.py": "x"})
    harness = load_harness(tests)
    files, _, pythonpath = harness.load_bundle()
    harness.place(str(ws), files, pythonpath)
    assert (ws / "mypkg" / "__init__.py").exists()
    assert (ws / "tests" / "unit" / "notes.txt").exists()
    assert (ws / "other" / "helpers.py").exists()


@pytest.mark.parametrize("name", ["helpers.abi3.so", "helpers.cpython-314-x86_64-linux-gnu.so"])
def test_import_name_strips_the_longest_suffix(tmp_path: Path, name: str) -> None:
    """AC61: multi-part extension suffixes match the bare module name."""
    harness = load_harness(TEMPLATE)
    assert harness.import_name(name) == "helpers"
