"""Label a run's traces with where they came from. Standard library only.

    python dev/label.py <run folder> [--server-commit b7ea26a] [--agent-commit 8a5d8f0d7]
                        [--agent-repo olaservo/fast-agent] [--video <url>]

Run it after keep.py. It adds the labels in dev/TRACE_LABELS.md to every ATIF trace, in the
two places the ATIF format leaves for custom fields, and writes manifest.json, which lists every
trace of the run in every format with the same labels. Running it again replaces the labels.

--server-commit is the commit of this repo that the Space ran. It defaults to HEAD, which is
only right if nothing was deployed since. --agent-commit and --agent-repo describe the fast-agent
checkout the cooks ran from. Leave both out if the cooks ran the PyPI release. A cook in a folder
named "released" always ran the PyPI release.
"""

import argparse
import json
import re
import subprocess
from pathlib import Path

LABELS = 1
REPO = Path(__file__).resolve().parent.parent
SERVER = "olaservo/mcp-events-test-kitchen"

parser = argparse.ArgumentParser()
parser.add_argument("run")
parser.add_argument("--server-commit")
parser.add_argument("--agent-commit")
parser.add_argument("--agent-repo")
parser.add_argument("--video")
args = parser.parse_args()
RUN = Path(args.run).resolve()

head = subprocess.run(
    ["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True, check=False
)
server_commit = args.server_commit or head.stdout.strip()
summary = json.loads((RUN / "summary.json").read_text(encoding="utf-8"))
rooms = {row["room"]: row for row in summary}


def where(cook: Path) -> dict:
    """The labels that say which part of the run a cook's trace is from."""
    row = rooms[cook.parent.name]
    return {
        "labels": LABELS,
        "server_repo": SERVER,
        "server_commit": server_commit,
        "run": RUN.name,
        "scenario": row["scene"],
        "take": row["take"],
        "instance": row["room"],
        "role": cook.name,
    }


def source(cook: Path) -> dict:
    """The labels that say which build of the agent harness a cook ran."""
    if cook.name == "released" or not (args.agent_commit or args.agent_repo):
        return {"source": "pypi"}
    found = {"source": "git", "source_repo": args.agent_repo, "source_commit": args.agent_commit}
    return {key: value for key, value in found.items() if value}


traces = []
for file in sorted(RUN.glob("*/*/trace-atif.json")):
    cook = file.parent
    trace = json.loads(file.read_text(encoding="utf-8"))
    trace["agent"]["extra"] = (trace["agent"].get("extra") or {}) | source(cook)
    trace["extra"] = (trace.get("extra") or {}) | where(cook)
    file.write_text(json.dumps(trace, indent=2, ensure_ascii=False), encoding="utf-8")
    agent = trace["agent"]
    described = where(cook) | {
        "agent": agent["name"],
        "agent_version": agent["version"],
        "model": agent.get("model_name"),
    }
    described |= source(cook)
    for name, kind in (("trace-atif.json", "atif"), ("trace-codex.jsonl", "codex")):
        if (cook / name).exists():
            path = (cook / name).relative_to(RUN).as_posix()
            traces.append({"path": path, "format": kind} | described)

# An opencode session has no field for its own version. The Space log names it.
log = RUN / "space.log"
versions = (
    re.findall(r'client "opencode ([\d.]+) ', log.read_text(encoding="utf-8"))
    if log.exists()
    else []
)
for file in sorted(RUN.glob("*/*/opencode-session.json")):
    cook = file.parent
    model = json.loads(file.read_text(encoding="utf-8"))["info"]["model"]
    described = where(cook) | {
        "agent": "opencode",
        "agent_version": versions[0] if versions else None,
        "model": f"{model['providerID']}/{model['id']}",
    }
    path = file.relative_to(RUN).as_posix()
    traces.append({"path": path, "format": "opencode"} | described)

manifest = {
    "labels": LABELS,
    "run": RUN.name,
    "recorded": min(row["shown_at"] for row in summary if row.get("shown_at")),
    "server_repo": SERVER,
    "server_commit": server_commit,
    "video": args.video,
    "traces": traces,
}
(RUN / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
print(f"{len(traces)} traces listed in {RUN / 'manifest.json'}")
