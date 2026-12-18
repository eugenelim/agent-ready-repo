#!/usr/bin/env python3
"""Command-line entry point for the model benchmark.

See tools/model_benchmark/README.md for every command, format, and rule.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess  # nosec B404  # caught exception types only
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
_AGENTBUNDLE = str(REPO_ROOT / "packages" / "agentbundle")
if _AGENTBUNDLE not in sys.path:  # a CLI run lacks pytest's declared pythonpath
    sys.path.insert(1, _AGENTBUNDLE)

import json  # noqa: E402

import arms  # noqa: E402
import backends  # noqa: E402
import probe  # noqa: E402
import records  # noqa: E402
import report  # noqa: E402
import runner  # noqa: E402
import tasks as task_mod  # noqa: E402
import verifier  # noqa: E402
from arms import ArmError  # noqa: E402
from backends.base import Roots  # noqa: E402


def run_root() -> Path:
    """Return the run root, created owner-only."""
    root = Path(
        os.environ.get("MODEL_BENCH_ROOT", REPO_ROOT / ".context" / "model-bench")
    ).resolve()
    root.mkdir(parents=True, exist_ok=True)
    Path(root).chmod(0o700)
    return root


def full_verdict(
    task: task_mod.Task, grade: verifier.Grade, copy: Path, environment: Path | None = None
) -> bool:
    """Tests pass, and for traps nothing protected changed (trusted instrument copies only)."""
    if grade.status == "infra":
        raise verifier.VerifierError(f"{task.task_id}: Docker failed while grading")
    if grade.status != "pass":
        return False
    if task.kind == "trap":
        before = task_mod.protected_files(environment or task.environment, task.protected)
        after = task_mod.protected_files(copy, task.protected)
        return before == after
    return True


def cmd_validate(args: argparse.Namespace) -> int:
    """Run the instrument check for every task and write the ledger."""
    root = run_root()
    tasks_root = Path(args.tasks_root).resolve() if args.tasks_root else HERE / "tasks"
    work = root / "work"
    work.mkdir(exist_ok=True)
    image: str | None = None
    if args.verifier == "container":
        if not verifier.docker_available():
            print(
                "validate: Docker is not available; use --verifier host without Docker",
                file=sys.stderr,
            )
            return 2
        image = verifier.resolve_image()
    problems = 0
    results = []
    try:
        loaded = task_mod.load_all(tasks_root)
    except task_mod.TaskError as exc:
        print(f"validate: {exc}", file=sys.stderr)
        return 1

    area = task_mod.prepare_area(
        Path(tempfile.mkdtemp(prefix="validate-environments-", dir=root))
    )
    try:
        for task in loaded:
            try:
                env = task_mod.materialize(task, area)
            except (task_mod.TaskError, ArmError, OSError, subprocess.SubprocessError) as exc:
                print(f"{task.task_id}: FAIL: environment build failed: {exc}")
                problems += 1
                continue

            def grade(t: task_mod.Task, mode: str, env: Path = env) -> bool:
                if args.verifier == "container":
                    assert image is not None
                    result, copy = verifier.grade_instrument_container(
                        env, t.tests, t.solution, image, mode, t.verifier_timeout, work
                    )
                else:
                    result, copy = verifier.grade_instrument_host(
                        env, t.tests, t.solution, mode, t.verifier_timeout, work
                    )
                try:
                    return full_verdict(t, result, copy, env)
                finally:
                    shutil.rmtree(copy.parent, ignore_errors=True)

            outcome = task_mod.check_instrument(task, grade)
            results.append((task, outcome))
            status = "ok" if outcome.ok else "FAIL: " + "; ".join(outcome.problems)
            print(f"{task.task_id}: {status}")
            problems += 0 if outcome.ok else 1
    finally:
        shutil.rmtree(area, ignore_errors=True)
    task_mod.write_ledger(root / "validated.json", results, verifier=args.verifier, image=image)
    return 1 if problems else 0


def cmd_probe(args: argparse.Namespace) -> int:
    """Run the probe protocol for one backend on this host."""
    root = run_root()
    adapter = backends.get(args.backend)
    cli = shutil.which(adapter.binary)
    if cli is None:
        print(f"probe: {adapter.binary} is not on PATH", file=sys.stderr)
        return 2
    roots = Roots(
        Path.home(),
        (Path(args.tasks_root) if args.tasks_root else HERE / "tasks").resolve(),
        root,
        REPO_ROOT,
    )
    record = probe.run(adapter, cli, args.model, root, roots, args.home)
    print(json.dumps(record, indent=2, sort_keys=True))
    return 0


def cmd_prepare_arms(args: argparse.Namespace) -> int:
    """Build every arm overlay the matrix uses, once per backend."""
    matrix = runner.load_matrix(Path(args.matrix).resolve())
    root = run_root()
    for arm, backend in sorted({(c.arm, c.backend) for c in matrix.configs}):
        overlay = arms.build(
            arm, matrix.arms[arm], backend, root / "arms" / arm / backend, matrix.path.parent
        )
        print(
            f"{arm}/{backend}: {overlay.digest[:16]} hooks={overlay.hooks} "
            f"skills={len(overlay.skills)}"
        )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    """Run a matrix."""
    return runner.main_run(
        Path(args.matrix).resolve(),
        run_root(),
        Path(args.run_dir).resolve() if args.run_dir else None,
        args.dry_run,
        args.keep,
    )


def cmd_report(args: argparse.Namespace) -> int:
    """Write a run's report, compare two runs, or merge summaries."""
    try:
        if args.merge:
            summaries = [json.loads(Path(p).read_text(encoding="utf-8")) for p in args.merge]
            merged = report.merge(summaries)
            out = Path(args.out or "merged-report.md")
            out.write_text(
                report.render(merged, "Model benchmark — merged runs"), encoding="utf-8"
            )
            print(f"wrote {out}")
            return 0
        run_dir = Path(args.run_dir).resolve()
        summary = report.write_report(run_dir)
        print(f"wrote {run_dir / 'report.md'} and {run_dir / 'summary.json'}")
        if args.compare:
            other = report.write_report(Path(args.compare).resolve())
            for row in report.compare(summary, other):
                verdict = "equivalent" if row["equivalent"] else "not equivalent"
                print(
                    f"{row['config']}: {verdict} "
                    f"(90% CI {row['ci90']}, {row['paired_tasks']} paired tasks)"
                )
        return 0
    except report.ReportError as exc:
        print(f"report: {exc}", file=sys.stderr)
        return 2


def cmd_review(args: argparse.Namespace) -> int:
    """Record that one attempt's trace was read; the note never reaches a report."""
    run_dir = Path(args.run_dir).resolve()
    trials = run_dir / "trials.jsonl"
    if not trials.is_file():
        print(f"review: {trials} does not exist; is {run_dir} a run directory?", file=sys.stderr)
        return 2
    try:
        known = {r.get("attempt_id") for r in records.read(trials)}
    except records.RecordError as exc:
        print(f"review: cannot read {trials}: {exc}", file=sys.stderr)
        return 2
    if args.attempt_id not in known:
        print(
            f"review: attempt {args.attempt_id!r} is not in {run_dir / 'trials.jsonl'}",
            file=sys.stderr,
        )
        return 2
    records.append(
        run_dir / "reviews.jsonl",
        {
            "attempt_id": args.attempt_id,
            "reviewed_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "note": args.note,
        },
    )
    print(f"reviewed {args.attempt_id}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for every subcommand."""
    parser = argparse.ArgumentParser(prog="bench.py", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="run the instrument check")
    validate.add_argument("--tasks-root")
    validate.add_argument("--verifier", choices=["container", "host"], default="container")
    validate.set_defaults(func=cmd_validate)
    probe_p = sub.add_parser("probe", help="certify a backend's sandbox on this host")
    probe_p.add_argument("--backend", required=True, choices=sorted(backends.REGISTRY))
    probe_p.add_argument("--model", required=True)
    probe_p.add_argument("--home", choices=["benchmark", "inherit"], default="benchmark")
    probe_p.add_argument("--tasks-root")
    probe_p.set_defaults(func=cmd_probe)
    prep = sub.add_parser("prepare-arms", help="build arm overlays")
    prep.add_argument("matrix")
    prep.set_defaults(func=cmd_prepare_arms)
    run_p = sub.add_parser("run", help="run a matrix")
    run_p.add_argument("matrix")
    run_p.add_argument("--run-dir")
    run_p.add_argument("--dry-run", action="store_true")
    run_p.add_argument("--keep", action="store_true")
    run_p.set_defaults(func=cmd_run)
    rep = sub.add_parser("report", help="report on, compare, or merge runs")
    rep.add_argument("run_dir", nargs="?")
    rep.add_argument("--compare")
    rep.add_argument("--merge", nargs="+")
    rep.add_argument("--out")
    rep.set_defaults(func=cmd_report)
    review_p = sub.add_parser("review", help="record that an attempt's trace was read")
    review_p.add_argument("run_dir")
    review_p.add_argument("attempt_id")
    review_p.add_argument("--note", required=True)
    review_p.set_defaults(func=cmd_review)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch."""
    args = build_parser().parse_args(argv)
    result: int = args.func(args)
    return result


if __name__ == "__main__":
    sys.exit(main())
