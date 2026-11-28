"""List what happened in a run of show against the clock of its recording. Standard library only.

    python dev/cues.py <run folder from show.py> <when the recording started>

The start is a time with its zone, such as 2026-11-28T16:43:33+00:00. It writes cues.csv in the
run folder: one line per thing that happened in a room while the recording ran, with the time
to find it at in the video. The times come from each room's wire log, which uses the server's
clock, so expect a cue to be a second or two off the picture.

The kinds are: page (a take's page opens), cook connects, cook leaves, customer, town (the bus,
goose, rain, lights and flies), timer, poll, cook, serve, toss, say, say to a cook, and refused.
"""

import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

RUN = Path(sys.argv[1]).resolve()
START = datetime.fromisoformat(sys.argv[2])
if START.tzinfo is None:
    sys.exit("Give the start with its zone, such as 2026-11-28T16:43:33+00:00.")


def describe(entry: dict) -> tuple[str, str] | None:
    """The kind of cue a wire log entry is, and its text. None for the entries not worth a cue."""
    method, detail = entry["method"], entry["detail"]
    if method == "events/stream" and detail.get("name") == "diner.customer":
        return "cook connects", "a cook opens its event streams"
    if method == "events/stream closed" and detail.get("name") == "diner.customer":
        return "cook leaves", "a cook closes its event streams"
    if method == "events/poll" and not entry.get("quiet"):
        return "poll", f"a poll of {detail.get('name')} returns events"
    if method == "notifications/events/event":
        data = detail.get("data", {})
        if detail["name"] == "diner.customer":
            text = f"{data.get('name', data.get('customer_id'))}: {data.get('kind')}"
            return "customer", text + (f", orders {data['order']}" if data.get("order") else "")
        if detail["name"] == "kitchen.timer":
            return "timer", f"{data.get('dish')} on {data.get('station')} is {data.get('state')}"
        return "town", data.get("text") or str(data.get("kind"))
    if method == "tools/call" and detail["name"] == "say":
        text = detail["arguments"].get("text", "")
        return ("say to a cook" if re.search(r"\bcooks?\b", text, re.IGNORECASE) else "say"), text
    if method == "tools/call result" and detail.get("isError"):
        return "refused", f"{detail['name']}: {detail.get('text', '')}"
    if method == "tools/call result" and detail["name"] in ("cook", "serve", "toss"):
        return detail["name"], detail.get("text", "")
    return None


cues = []
summary = json.loads((RUN / "summary.json").read_text(encoding="utf-8"))
for row in summary:
    if row.get("shown_at"):
        cues.append((datetime.fromisoformat(row["shown_at"]), row["take"], row["room"], "page", ""))
takes = {row["room"]: row["take"] for row in summary if row.get("room")}
for log in sorted(RUN.glob("*/report.jsonl")):
    room = log.parent.name
    for line in log.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        cue = describe(entry)
        if cue:
            cues.append((datetime.fromisoformat(entry["at"]), takes.get(room, ""), room, *cue))

# An event goes to every cook's stream, so it is in the wire log once per cook.
cues = sorted({(at.replace(microsecond=0), *rest) for at, *rest in cues}, key=lambda cue: cue[0])
with open(RUN / "cues.csv", "w", encoding="utf-8-sig", newline="") as out:
    table = csv.writer(out)
    table.writerow(["video time", "take", "room", "kind", "text"])
    for at, take, room, kind, text in cues:
        seconds = int((at - START).total_seconds())
        if seconds >= 0:
            clock = f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
            table.writerow([clock, take, room, kind, text])
print(f"{len(cues)} cues in {RUN / 'cues.csv'}")
