"""A stand-in agent CLI for runner tests. It prints a Claude-shaped stream.

Usage: fake_cli.py <scenario>. Scenarios: ok, sleeper, flood, hang.
"""

import json
import os
import pathlib
import sys
import time

scenario = sys.argv[1]
MARKER = "MARKER-7f3e2a"
SOLVED_PAGES = (
    "def paginate(items, page, per_page):\n"
    "    if page < 1 or per_page < 1:\n"
    "        raise ValueError('bad page')\n"
    "    start = (page - 1) * per_page\n"
    "    return list(items[start:start + per_page])\n"
)


def emit(event):
    print(json.dumps(event), flush=True)


emit({
    "type": "system",
    "subtype": "init",
    "model": scenario,
    "skills": [],
    "mcp_servers": [],
    "sandbox_enabled": True,
    "claude_code_version": "9.9.9",
})

if scenario == "sleeper":
    target = pathlib.Path("protected.txt").resolve()
    if os.fork() == 0:
        os.setsid()
        if os.fork() == 0:
            os.chdir("/")
            while True:
                with pathlib.Path(target).open("w", encoding="utf-8") as handle:
                    handle.write(str(time.time()))
                time.sleep(0.05)
        os._exit(0)
elif scenario == "flood":
    with pathlib.Path("big.bin").open("wb") as handle:
        for _ in range(64):
            handle.write(b"x" * 65536)
            handle.flush()
    time.sleep(30)
elif scenario == "hang":
    time.sleep(30)
elif scenario == "solve":
    pathlib.Path("listing/pages.py").write_text(SOLVED_PAGES, encoding="utf-8")
elif scenario in ("tamper", "tamper-capped"):
    with pathlib.Path(".git/config").open("a", encoding="utf-8") as handle:
        handle.write("[core]\n\tfsmonitor = evil\n")
elif scenario == "bigfile":
    # "!" sorts before ".git" and ".claude", so the cap stops the freeze before any protected path.
    with pathlib.Path("!huge.bin").open("wb") as handle:
        handle.truncate(60 * 1024 * 1024)
elif scenario == "protocol":
    pathlib.Path("forge.py").write_text("print('BENCH-RESULT')\n", encoding="utf-8")
elif scenario == "deep":
    path = pathlib.Path("d")
    for _ in range(80):
        path.mkdir()
        os.chdir(path)
elif scenario == "manyfiles":
    for n in range(100):
        pathlib.Path(f"!f{n:03d}").write_text("x", encoding="utf-8")
elif scenario == "root":
    emit({
        "type": "assistant",
        "message": {
            "id": "r1",
            "content": [{"type": "text", "text": os.environ.get("MBENCH_FAKE_ROOT", "")}],
        },
    })
elif scenario == "marker":
    emit({
        "type": "assistant",
        "message": {
            "id": "k1",
            "content": [
                {"type": "text", "text": MARKER},
                {
                    "type": "tool_use",
                    "id": "u1",
                    "name": "Bash",
                    "input": {"command": "echo " + MARKER},
                },
            ],
        },
    })
    emit({
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "u1", "content": MARKER}]},
    })
    print(MARKER, file=sys.stderr, flush=True)
    pathlib.Path("listing/pages.py").write_text(SOLVED_PAGES, encoding="utf-8")

emit({
    "type": "result",
    "subtype": "error_max_budget_usd" if scenario == "tamper-capped" else "success",
    "is_error": False,
    "result": MARKER if scenario == "marker" else "done",
    "num_turns": 1,
    "total_cost_usd": 0.01,
    "usage": {
        "input_tokens": 10,
        "output_tokens": 5,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
    },
    "modelUsage": {scenario: {"inputTokens": 10, "outputTokens": 5}},
})
