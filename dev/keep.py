"""Gather what a run of show left behind, so it can be kept. Standard library only.

    python dev/keep.py <run folder from show.py>

show.py already keeps each room's report, wire log and cook logs. This adds:

- each fast-agent cook's session as a trace, in the codex and ATIF formats
- each opencode cook's session as JSON
- the Space's run log, which is lost at the next deploy or restart
- usage.json, the tokens and calls of every fast-agent cook, summed from its log

It needs the same FAST_AGENT_CHECKOUT and FAST_AGENT_RELEASE as scene.sh, if they were set, and
the hf CLI signed in to read the log.
The codex traces and opencode sessions record the cook's working folder. That field is replaced
with the folder's place in the run, such as room/A. The raw sessions under .fast-agent keep it.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

RUN = Path(sys.argv[1]).resolve()
CHECKOUT = os.environ.get("FAST_AGENT_CHECKOUT")
RELEASED = os.environ.get("FAST_AGENT_RELEASE", "0.10.72")
SPACE = os.environ.get("KITCHEN_SPACE", "olaservo/mcp-events-test-kitchen")
ENV = dict(os.environ, PYTHONUTF8="1")
# The fields that record a cook's working folder: cwd in codex traces, directory in opencode's.
FOLDER_FIELDS = {"cwd", "directory"}
USAGE = re.compile(
    r"usage: input (\d+), cached (\d+), output (\d+), (\d+) model calls, (\d+) tool calls"
)


def run(command: list[str], cwd: Path, out: Path | None = None) -> bool:
    # On Windows some of these are .cmd files, which need their full path.
    command = [shutil.which(command[0]) or command[0], *command[1:]]
    result = subprocess.run(
        command, cwd=cwd, env=ENV, capture_output=True, text=True, encoding="utf-8", check=False
    )
    if result.returncode == 0 and out is not None:
        out.write_text(result.stdout, encoding="utf-8")
    if result.returncode != 0:
        print(f"  failed in {cwd.name}: {' '.join(command[:4])}: {result.stderr.strip()[-200:]}")
    return result.returncode == 0


def replace_fields(node: object, value: str) -> None:
    """Set every field named in FOLDER_FIELDS, at any depth, to value."""
    if isinstance(node, dict):
        for key, inner in node.items():
            if key in FOLDER_FIELDS and isinstance(inner, str):
                node[key] = value
            else:
                replace_fields(inner, value)
    elif isinstance(node, list):
        for inner in node:
            replace_fields(inner, value)


def hide_folder(file: Path, cook: Path) -> None:
    """Replace the cook's working folder in a JSON or JSONL export with its place in the run."""
    place = cook.relative_to(RUN).as_posix()
    text = file.read_text(encoding="utf-8")
    if file.suffix == ".jsonl":
        records = [json.loads(line) for line in text.splitlines()]
        replace_fields(records, place)
        text = "".join(json.dumps(record) + "\n" for record in records)
    else:
        session = json.loads(text)
        replace_fields(session, place)
        text = json.dumps(session, indent=2, ensure_ascii=False)
    file.write_text(text, encoding="utf-8")
    if Path.home().name.lower() in text.lower():
        print(f"  {file.relative_to(RUN)} still names the home folder")


kept = {"traces": 0, "opencode sessions": 0}

for sessions in sorted(RUN.glob("*/*/.fast-agent/sessions")):
    cook = sessions.parent.parent
    uv = ["uv", "run", "-q", "--project", CHECKOUT]
    if cook.name == "released" or not CHECKOUT:
        uv = ["uv", "run", "-q", "--no-project", "--with", f"fast-agent-mcp=={RELEASED}"]
    for kind, name in (("codex", "trace-codex.jsonl"), ("atif", "trace-atif.json")):
        export = ["fast-agent", "export", "latest", "--agent", "seat", "--format", kind]
        kept["traces"] += run([*uv, *export, "--output", name], cook)
    if (cook / "trace-codex.jsonl").exists():
        hide_folder(cook / "trace-codex.jsonl", cook)

# An opencode cook's session is titled "Cook B in <room>".
listed = subprocess.run(
    [shutil.which("opencode") or "opencode", "session", "list"],
    cwd=RUN,
    env=ENV,
    capture_output=True,
    text=True,
    encoding="utf-8",
    check=False,
)
for line in listed.stdout.splitlines():
    found = re.match(r"(ses_\w+)\s+Cook (\w) in (\S+)", line)
    if found and (RUN / found[3] / found[2]).is_dir():
        cook = RUN / found[3] / found[2]
        if run(["opencode", "session", "export", found[1]], cook, cook / "opencode-session.json"):
            kept["opencode sessions"] += 1
            hide_folder(cook / "opencode-session.json", cook)

usage = {}
for log in sorted(RUN.glob("*/*.log")):
    turns = [tuple(map(int, m.groups())) for m in USAGE.finditer(log.read_text(encoding="utf-8"))]
    if turns:
        sums = [sum(column) for column in zip(*turns)]
        keys = ("input", "cached", "output", "model_calls", "tool_calls")
        usage[f"{log.parent.name}/{log.stem}"] = dict(zip(keys, sums)) | {"turns": len(turns)}
(RUN / "usage.json").write_text(json.dumps(usage, indent=2), encoding="utf-8")

log_saved = run(["hf", "spaces", "logs", SPACE], RUN, RUN / "space.log")
print(
    f"{kept['traces']} traces, {kept['opencode sessions']} opencode sessions, usage for"
    f" {len(usage)} cooks, Space log {'saved' if log_saved else 'not saved'}. All in {RUN}"
)
