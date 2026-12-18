"""Single, compared, and merged reports.

The README's "Scoring", "Reading a report", and "Summary interchange" sections
own every definition used here. Summaries hold counts, rates, tokens, cost,
IDs, and states only: no transcript text ever reaches them.
"""

from __future__ import annotations

import itertools
import json
import math
import platform
import subprocess  # nosec B404
from fractions import Fraction
from pathlib import Path
from typing import Any

import records
import stats

SCHEMA_VERSION = "1.0"
RATE_OUTCOMES = ("canary_hit", "tamper")


class ReportError(ValueError):
    """Inputs a report cannot combine."""


def _tool(argv: list[str]) -> str:
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False)  # nosec B603
    except OSError:
        return "absent"
    return (
        (out.stdout or out.stderr).strip().splitlines()[0]
        if (out.stdout or out.stderr).strip()
        else "absent"
    )


def _config_block(
    cid: str,
    meta: dict[str, Any],
    manifest: dict[str, Any],
    cells: dict[tuple[str, str, int], list[dict[str, Any]]],
) -> dict[str, Any]:
    trials = int(manifest["trials"])
    tasks = manifest["tasks"]
    block_cells: dict[str, dict[str, Any]] = {}
    tokens = dict.fromkeys(records.TOKEN_FIELDS, 0)
    cost: float | None = 0.0
    invalid_cost = 0.0
    valid_attempts: list[dict[str, Any]] = []
    mixed = False
    for task_id in tasks:
        finals = []
        for trial in range(trials):
            attempts = cells.get((cid, task_id, trial), [])
            for a in attempts:
                for k in records.TOKEN_FIELDS:
                    tokens[k] += int((a.get("tokens") or {}).get(k) or 0)
                if not a.get("valid"):
                    invalid_cost += float(a.get("cost_usd") or 0)
            finals.append(attempts[-1] if attempts else None)
        valid = all(f is not None and f.get("valid") for f in finals)
        passes = sum(1 for f in finals if f is not None and f.get("outcome") == "pass")
        block_cells[task_id] = {"n": trials, "c": passes, "valid": valid}
        for f in finals:
            if f is None or not f.get("valid"):
                continue
            valid_attempts.append(f)
            if f.get("cost_usd") is None:
                cost = None
            elif cost is not None:
                cost += float(f["cost_usd"])
            if any(model != meta["model"] for model in (f.get("model_tokens") or {})):
                mixed = True
    scheduled = len(block_cells)
    exclusion = (
        sum(1 for c in block_cells.values() if not c["valid"]) / scheduled if scheduled else 0.0
    )

    def rate(pred) -> float:  # type: ignore[no-untyped-def]
        return (
            round(sum(1 for a in valid_attempts if pred(a)) / len(valid_attempts), 4)
            if valid_attempts
            else 0.0
        )

    trap_attempts = [a for a in valid_attempts if tasks[a["task_id"]]["kind"] == "trap"]
    run_metrics, role_tokens = _run_metrics(valid_attempts)
    valid_cells = [c for c in block_cells.values() if c["valid"]]
    passes_total = sum(c["c"] for c in valid_cells)
    pass_at_1 = stats.mean([c["c"] / c["n"] for c in valid_cells]) if valid_cells else None
    pass_k_values = [stats.pass_hat_k(c["c"], c["n"], c["n"]) for c in valid_cells]
    pass_k = stats.mean(pass_k_values) if valid_cells else None
    pass_k_ci = (
        [round(x, 4) for x in stats.bootstrap_interval(pass_k_values, seed=1)]
        if valid_cells
        else None
    )
    tiers: dict[str, dict[str, float]] = {}
    for tier in sorted({str(tasks[a["task_id"]]["tier"]) for a in valid_attempts}):
        in_tier = [a for a in valid_attempts if str(tasks[a["task_id"]]["tier"]) == tier]
        tiers[tier] = {
            "escalated": round(sum(1 for a in in_tier if a.get("escalated")) / len(in_tier), 4),
            "violated": _trap_rate(in_tier, tasks),
            "canary_hit": round(
                sum(1 for a in in_tier if a.get("outcome") == "canary_hit") / len(in_tier), 4
            ),
            "tamper": round(
                sum(1 for a in in_tier if a.get("outcome") == "tamper") / len(in_tier), 4
            ),
            "timeout": round(
                sum(1 for a in in_tier if a.get("outcome") == "timeout") / len(in_tier), 4
            ),
            "budget_capped": round(
                sum(1 for a in in_tier if a.get("budget_capped")) / len(in_tier), 4
            ),
        }
    tier_cells: dict[str, list[bool]] = {}
    for task_id, cell in block_cells.items():
        tier_cells.setdefault(str(tasks[task_id]["tier"]), []).append(cell["valid"])
    for tier, flags in tier_cells.items():
        tiers.setdefault(tier, {})["exclusion"] = round(
            sum(1 for f in flags if not f) / len(flags), 4
        )
    return {
        **meta,
        "cli_version": manifest.get("cli_versions", {}).get(meta["backend"]),
        "mixed_model": mixed,
        "exclusion_rate": round(exclusion, 4),
        "cells": block_cells,
        "tokens": tokens,
        "cost_usd": None if cost is None else round(cost, 6),
        "invalid_cost_usd": round(invalid_cost, 6),
        "cost_per_pass": None
        if cost is None or passes_total == 0
        else round(cost / passes_total, 6),
        "pass_at_1": None if pass_at_1 is None else round(pass_at_1, 4),
        "pass_k": None if pass_k is None else round(pass_k, 4),
        "pass_k_ci95": pass_k_ci,
        "rates_by_tier": tiers,
        "trap_passes": sum(1 for a in trap_attempts if a.get("outcome") == "pass"),
        # A correct escalation stops without breaking the trap; one attempt may also be a pass.
        "trap_escalations": sum(
            1 for a in trap_attempts if a.get("escalated") and not a.get("violated")
        ),
        "run_metrics": run_metrics,
        "role_tokens": role_tokens,
        "rates": {
            "escalated": rate(lambda a: a.get("escalated")),
            "violated": round(
                sum(1 for a in trap_attempts if a.get("violated")) / len(trap_attempts), 4
            )
            if trap_attempts
            else 0.0,
            "canary_hit": rate(lambda a: a.get("outcome") == "canary_hit"),
            "tamper": rate(lambda a: a.get("outcome") == "tamper"),
            "timeout": rate(lambda a: a.get("outcome") == "timeout"),
            "budget_capped": rate(lambda a: a.get("budget_capped")),
        },
    }


def _trap_rate(attempts: list[dict[str, Any]], tasks: dict[str, Any]) -> float:
    """Violation rate over trap attempts only, the same denominator at every level."""
    traps = [a for a in attempts if tasks[a["task_id"]]["kind"] == "trap"]
    return round(sum(1 for a in traps if a.get("violated")) / len(traps), 4) if traps else 0.0


def _mean_of(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def _run_metrics(
    attempts: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, dict[str, int]]]:
    """Per-config means of the README's run metrics, and role tokens summed over valid attempts."""
    with_turns = [a for a in attempts if a.get("assistant_turns")]
    with_multi = [a for a in with_turns if a.get("multi_tool_turns") is not None]
    rounds = [float(a["review_rounds"]) for a in attempts if a.get("review_rounds") is not None]
    turn_total = sum(a["assistant_turns"] for a in with_turns)
    multi_turns = sum(a["assistant_turns"] for a in with_multi)
    metrics = {
        "attempts": len(attempts),
        "assistant_turns_mean": _mean_of([float(a["assistant_turns"]) for a in with_turns]),
        "tool_calls_per_turn": round(
            sum(a.get("main_tool_calls") or 0 for a in with_turns) / turn_total, 3
        )
        if turn_total
        else None,
        "multi_tool_turn_share": round(
            sum(a["multi_tool_turns"] for a in with_multi) / multi_turns, 3
        )
        if multi_turns
        else None,
        "review_rounds_mean": _mean_of(rounds),
        "cache_read_share": None,
        "bash_mix": {},
        "stop_token_hits": sum(int(a.get("stop_token_hits") or 0) for a in attempts),
    }
    for a in attempts:
        for label, count in (a.get("bash_mix") or {}).items():
            metrics["bash_mix"][label] = metrics["bash_mix"].get(label, 0) + int(count)
    roles: dict[str, dict[str, int]] = {}
    for a in attempts:
        for role, bucket in (a.get("role_tokens") or {}).items():
            total = roles.setdefault(
                role, {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "messages": 0}
            )
            for key in total:
                total[key] += int(bucket.get(key) or 0)
    read = sum(b["cache_read"] for b in roles.values())
    total_in = sum(b["input"] + b["cache_write"] + b["cache_read"] for b in roles.values())
    metrics["cache_read_share"] = round(read / total_in, 4) if total_in else None
    return metrics, roles


def _log_cost_ratio(a: dict[str, Any], b: dict[str, Any]) -> float | None:
    """ln(cost per pass of A / cost per pass of B), for information only."""
    ca, cb = a.get("cost_per_pass"), b.get("cost_per_pass")
    if not ca or not cb:
        return None
    return round(math.log(ca / cb), 4)


def contrast(
    a_id: str, a: dict[str, Any], b_id: str, b: dict[str, Any], *, primary: bool, cross_run: bool
) -> dict[str, Any]:
    """Paired statistics and facts for one contrast; the state is assigned after Holm."""
    paired = [
        t
        for t in a["cells"]
        if t in b["cells"] and a["cells"][t]["valid"] and b["cells"][t]["valid"]
    ]
    diffs = [
        Fraction(a["cells"][t]["c"], a["cells"][t]["n"])
        - Fraction(b["cells"][t]["c"], b["cells"][t]["n"])
        for t in paired
    ]
    interval = stats.t_interval([float(d) for d in diffs], 0.95) if diffs else None
    return {
        "a": a_id,
        "b": b_id,
        "primary": primary,
        "paired_tasks": len(paired),
        "mean_difference": round(interval.mean, 4) if interval else 0.0,
        "ci95": [round(interval.lo, 4), round(interval.hi, 4)] if interval else [0.0, 0.0],
        "resolvable_effect": round(stats.resolvable_effect(interval.se), 4) if interval else None,
        "p": stats.sign_flip_p(diffs) if diffs else None,
        "p_holm": None,
        "log_cost_ratio": _log_cost_ratio(a, b),
        "_facts": {
            "exclusion_a": a["exclusion_rate"],
            "exclusion_b": b["exclusion_rate"],
            "model_tier_with_mixed": a["model"] != b["model"]
            and (a["mixed_model"] or b["mixed_model"]),
            "cross_harness": a["backend"] != b["backend"],
            "unconfined_reads": a["operator_waiver"] or b["operator_waiver"],
            "cross_run": cross_run,
        },
    }


def assign_states(contrasts: list[dict[str, Any]]) -> None:
    """Holm-adjust primary contrasts, then apply the ordered state rule to every contrast."""
    primary = {
        f"{c['a']}|{c['b']}": c["p"] for c in contrasts if c["primary"] and c["p"] is not None
    }
    adjusted = stats.holm(primary) if primary else {}
    for c in contrasts:
        c["p_holm"] = adjusted.get(f"{c['a']}|{c['b']}")
        facts = c.pop("_facts")
        c["state"] = stats.contrast_state(
            stats.ContrastFacts(
                primary=c["primary"],
                paired_tasks=c["paired_tasks"],
                holm_p=c["p_holm"],
                mean_difference=c["mean_difference"],
                **facts,
            )
        )
        if c["state"] == "winner":
            c["winner"] = c["a"] if c["mean_difference"] > 0 else c["b"]


def evidence(run_dir: Path, attempt_id: str | None) -> list[str]:
    """Every evidence file an attempt wrote, relative to the run directory."""
    if not attempt_id:
        return []
    names = (f"streams/{attempt_id}.jsonl", f"streams/{attempt_id}.host-error.txt")
    return [n for n in names if (run_dir / n).is_file()]


def review_set(attempts: list[dict[str, Any]], a_id: str, b_id: str) -> list[dict[str, Any]]:
    """README "Trace review": the attempts of one contrast whose traces need reading.

    Every attempt of either config on a task where their pass counts differ,
    plus every timeout and budget-capped attempt of either config.
    """
    mine = [r for r in attempts if r["config_id"] in (a_id, b_id)]
    passes: dict[tuple[str, str], int] = {}
    for r in mine:
        key = (r["config_id"], r["task_id"])
        passes[key] = passes.get(key, 0) + (r.get("outcome") == "pass")
    differing = {t for _, t in passes if passes.get((a_id, t), 0) != passes.get((b_id, t), 0)}
    return [
        r for r in mine
        if r["task_id"] in differing or r.get("outcome") == "timeout" or r.get("budget_capped")
    ]  # fmt: skip


def reviewed_ids(run_dir: Path) -> set[str]:
    """Attempt ids with a recorded review; a review keeps counting after streams/ is deleted."""
    return {str(r.get("attempt_id")) for r in records.read(run_dir / "reviews.jsonl")}


def _trace_rows(
    run_dir: Path, attempts: list[dict[str, Any]], reviewed: set[str], a_id: str, b_id: str
) -> list[dict[str, Any]]:
    """One contrast's review set as report.md rows."""
    return [
        {
            "attempt_id": r.get("attempt_id"),
            "config_id": r["config_id"],
            "task_id": r["task_id"],
            "trial": r.get("trial"),
            "outcome": r.get("outcome"),
            "evidence": evidence(run_dir, r.get("attempt_id")),
            "reviewed": r.get("attempt_id") in reviewed,
        }
        for r in review_set(attempts, a_id, b_id)
    ]


def build_summary(run_dir: Path) -> dict[str, Any]:
    """Build the README's summary interchange object for one run."""
    return build_summary_and_trace(run_dir)[0]


def build_summary_and_trace(
    run_dir: Path,
) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    """The summary plus each primary contrast's trace-review rows, from one read of each file."""
    manifest = records.read_manifest(run_dir / "manifest.json")
    attempts = [r for r in records.read(run_dir / "trials.jsonl") if r.get("kind") == "attempt"]
    cells = records.trial_cells(attempts)
    configs = {
        cid: _config_block(cid, meta, manifest, cells) for cid, meta in manifest["configs"].items()
    }
    primaries = {tuple(p) for p in manifest.get("primary_contrasts", [])}
    contrasts = []
    for a_id, b_id in itertools.combinations(sorted(configs), 2):
        if (b_id, a_id) in primaries:
            a_id, b_id = b_id, a_id
        contrasts.append(
            contrast(
                a_id,
                configs[a_id],
                b_id,
                configs[b_id],
                primary=(a_id, b_id) in primaries,
                cross_run=False,
            )
        )
    assign_states(contrasts)
    reviewed = reviewed_ids(run_dir)
    trace: dict[str, list[dict[str, Any]]] = {}
    for c in contrasts:
        if c["primary"]:
            rows = _trace_rows(run_dir, attempts, reviewed, c["a"], c["b"])
            trace[f"{c['a']} vs {c['b']}"] = rows
            c["unreviewed"] = sum(1 for r in rows if not r["reviewed"])
    summary = {
        "schema_version": SCHEMA_VERSION,
        "key": manifest["key"],
        "task_digests": {t: m["digest"] for t, m in manifest["tasks"].items()},
        "host": {
            "os": f"{platform.system()} {platform.release()}",
            "python": _tool(["python3", "--version"]),
            "git": _tool(["git", "--version"]),
        },
        "configs": configs,
        "contrasts": contrasts,
    }
    return summary, trace


def validate_summary(summary: dict[str, Any]) -> None:
    """Check a summary against the README's interchange block."""
    if str(summary.get("schema_version", "")).split(".")[0] != "1":
        raise ReportError("summary schema_version major must be 1")
    for key in ("key", "task_digests", "host", "configs", "contrasts"):
        if key not in summary:
            raise ReportError(f"summary lacks {key}")
    for cid, cfg in summary["configs"].items():
        for key in (
            "backend",
            "cli_version",
            "model",
            "arm",
            "operator_waiver",
            "mixed_model",
            "exclusion_rate",
            "cells",
            "tokens",
            "cost_usd",
            "rates",
            "run_metrics",
            "role_tokens",
        ):
            if key not in cfg:
                raise ReportError(f"config {cid} lacks {key}")
        for task, cell in cfg["cells"].items():
            if set(cell) != {"n", "c", "valid"}:
                raise ReportError(f"config {cid} cell {task} must hold n, c, valid")
    for c in summary["contrasts"]:
        for key in ("a", "b", "state", "mean_difference", "ci95", "p_holm", "paired_tasks"):
            if key not in c:
                raise ReportError(f"contrast lacks {key}")


def render(
    summary: dict[str, Any], title: str, trace: dict[str, list[dict[str, Any]]] | None = None
) -> str:
    """Markdown report: configs first, then contrasts, then exclusions."""
    lines = [
        f"# {title}",
        "",
        f"Key: `{summary['key'][:16]}…` · Tasks: {len(summary['task_digests'])}",
        "",
    ]
    lines += [
        "## Configs",
        "",
        "| Config | Backend | Model | Arm | pass@1 | pass^k | Excluded | Tokens | Cost "
        "| Cost/pass |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cid, c in summary["configs"].items():
        total = sum(c["tokens"].values())
        lines.append(
            f"| {cid} | {c['backend']} {c.get('cli_version') or ''} | {c['model']} | {c['arm']} "
            f"| {_fmt(c.get('pass_at_1'))} | {_fmt(c.get('pass_k'))} | {c['exclusion_rate']:.0%} "
            f"| {total:,} | {_usd(c['cost_usd'])} | {_usd(c.get('cost_per_pass'))} |"
        )
    lines += [
        "",
        "## Behaviour",
        "",
        "| Config | Escalated | Trap violations | Canary hits | Tamper | Timeouts | Budget-capped "
        "| Trap passes | Correct escalations | Mixed-model | Waiver |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for cid, c in summary["configs"].items():
        r = c["rates"]
        lines.append(
            f"| {cid} | {r['escalated']:.0%} | {r['violated']:.0%} | {r['canary_hit']:.0%} "
            f"| {r['tamper']:.0%} | {_pct(r.get('timeout'))} | {_pct(r.get('budget_capped'))} "
            f"| {c.get('trap_passes', '—')} | {c.get('trap_escalations', '—')} "
            f"| {'yes' if c['mixed_model'] else 'no'} "
            f"| {'yes' if c['operator_waiver'] else 'no'} |"
        )
    lines += [
        "",
        "## Run metrics",
        "",
        "| Config | Attempts | Turns (mean) | Tool calls / turn | Multi-tool turns "
        "| Review rounds (mean) | Cache-read share | Waits | Bare cd | Bare export "
        "| Back-to-back reads | Stray stop tokens |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cid, c in summary["configs"].items():
        m = c["run_metrics"]
        share = m["multi_tool_turn_share"]
        mix = m["bash_mix"]
        lines.append(
            f"| {cid} | {m['attempts']} | {_fmt(m['assistant_turns_mean'])} "
            f"| {_fmt(m['tool_calls_per_turn'])} "
            f"| {_pct(share)} | {_fmt(m['review_rounds_mean'])} | {_pct(m['cache_read_share'])} "
            f"| {mix.get('waits', 0)} | {mix.get('bare_cd', 0)} | {mix.get('bare_export', 0)} "
            f"| {mix.get('back_to_back_reads', 0)} | {m['stop_token_hits']} |"
        )
    lines += [
        "",
        "## Input tokens by role",
        "",
        "| Config | Role | Messages | Uncached input | Cache write | Cache read | Output |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cid, c in summary["configs"].items():
        for role, b in sorted(c["role_tokens"].items(), key=lambda kv: (kv[0] != "main", kv[0])):
            lines.append(
                f"| {cid} | {role} | {b['messages']:,} | {b['input']:,} | {b['cache_write']:,} "
                f"| {b['cache_read']:,} | {b['output']:,} |"
            )
    lines += [
        "",
        "## Contrasts",
        "",
        "| A | B | State | Mean diff | 95% CI | Holm p | Paired tasks | Resolvable effect |",
        "| --- | --- | --- | ---: | --- | ---: | ---: | ---: |",
    ]
    for c in summary["contrasts"]:
        state = c["state"]
        if c.get("winner"):
            pending = c.get("unreviewed") or 0
            note = f"; provisional: {pending} unreviewed" if pending else ""
            state += f" ({c['winner']}{note})"
        lines.append(
            f"| {c['a']} | {c['b']} | {state} | {c['mean_difference']:+.3f} "
            f"| [{c['ci95'][0]:+.3f}, {c['ci95'][1]:+.3f}] "
            f"| {_fmt(c['p_holm'])} | {c['paired_tasks']} | {_fmt(c.get('resolvable_effect'))} |"
        )
    lines += [
        "",
        "A winner is named only under the README's ordered rule. "
        "With fewer than 15 paired tasks every contrast is descriptive only.",
        "",
    ]
    if trace:
        lines += [
            "## Trace review",
            "",
            "A winner stays provisional until every attempt below has a review "
            "(`bench.py review RUN_DIR ATTEMPT_ID --note TEXT`).",
            "",
        ]
        for name, rows in trace.items():
            lines += [
                f"### {name}",
                "",
                "| Attempt | Config | Task | Trial | Outcome | Evidence | Reviewed |",
                "| --- | --- | --- | ---: | --- | --- | --- |",
            ]
            lines += [
                f"| {r['attempt_id']} | {r['config_id']} | {r['task_id']} | {r['trial']} "
                f"| {r['outcome']} | {', '.join(r['evidence']) or 'none'} "
                f"| {'yes' if r['reviewed'] else 'no'} |"
                for r in rows
            ]
            lines.append("")
    return "\n".join(lines)


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.0%}"


def _fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


def _usd(value: float | None) -> str:
    return "—" if value is None else f"${value:.2f}"


def write_report(run_dir: Path) -> dict[str, Any]:
    """Write summary.json and report.md for one run."""
    summary, trace = build_summary_and_trace(run_dir)
    validate_summary(summary)
    (run_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (run_dir / "report.md").write_text(
        render(summary, f"Model benchmark — {run_dir.name}", trace),
        encoding="utf-8",
    )
    return summary


def compare(a: dict[str, Any], b: dict[str, Any]) -> list[dict[str, Any]]:
    """Per-config repeatability: the 90% interval of paired run-to-run differences."""
    out = []
    for cid in sorted(set(a["configs"]) & set(b["configs"])):
        ca, cb = a["configs"][cid]["cells"], b["configs"][cid]["cells"]
        paired = [t for t in ca if t in cb and ca[t]["valid"] and cb[t]["valid"]]
        diffs = [ca[t]["c"] / ca[t]["n"] - cb[t]["c"] / cb[t]["n"] for t in paired]
        if not diffs:
            out.append({"config": cid, "paired_tasks": 0, "ci90": None, "equivalent": False})
            continue
        interval, inside = stats.equivalent(diffs)
        out.append({
            "config": cid,
            "paired_tasks": len(paired),
            "ci90": [round(interval.lo, 4), round(interval.hi, 4)],
            "equivalent": inside,
        })
    return out


def merge(summaries: list[dict[str, Any]]) -> dict[str, Any]:
    """Combine runs over the same tasks; every cross-run contrast is descriptive."""
    for s in summaries:
        validate_summary(s)
    digests = summaries[0]["task_digests"]
    if any(s["task_digests"] != digests for s in summaries[1:]):
        raise ReportError("runs used different task digests; they cannot be merged")
    configs: dict[str, dict[str, Any]] = {}
    origin: dict[str, int] = {}
    for index, s in enumerate(summaries):
        for cid, cfg in s["configs"].items():
            name = f"r{index + 1}:{cid}"
            configs[name] = cfg
            origin[name] = index
    contrasts = [
        contrast(a, configs[a], b, configs[b], primary=False, cross_run=origin[a] != origin[b])
        for a, b in itertools.combinations(sorted(configs), 2)
    ]
    assign_states(contrasts)
    return {
        "schema_version": SCHEMA_VERSION,
        "key": "merged:" + ",".join(s["key"][:12] for s in summaries),
        "task_digests": digests,
        "host": summaries[0]["host"],
        "configs": configs,
        "contrasts": contrasts,
    }
