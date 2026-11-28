"""Watch one room for a shift and report what the cooks did. Needs only the standard library.

    python dev/shift.py <room url> <seconds> <out.json> [--bus 60,210] [--after 0]

It prints each change of state, saves the room's wire log beside the report as .jsonl, and
writes the report as JSON. --bus presses the festival bus at those seconds into the shift, so
runs with different cooks get the same rush. --after skips the wire log up to that entry, for
a room an earlier run used. Start the cooks yourself.
"""

import argparse
import collections
import json
import re
import time
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument("room")
parser.add_argument("seconds", type=float)
parser.add_argument("out")
parser.add_argument("--bus", default="")
parser.add_argument("--after", type=int, default=0)
args = parser.parse_args()
ROOM = args.room.rstrip("/")
buses = sorted(float(s) for s in args.bus.split(",") if s)


def call(path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        ROOM + path, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


entries: list[dict] = []
state: dict = {}
previous = None
most_streams = 0
start = time.monotonic()
while (elapsed := time.monotonic() - start) < args.seconds:
    if buses and elapsed >= buses[0]:
        buses.pop(0)
        print(f"{elapsed:5.0f}s bus:", call("/happening", {"kind": "bus"}).get("text"), flush=True)
    try:
        state = call("/state")
        after = entries[-1]["seq"] if entries else args.after
        entries += call(f"/log?after={after}")["entries"]
    except OSError as exc:
        print(f"{elapsed:5.0f}s fetch failed: {exc!r}"[:100], flush=True)
        time.sleep(5)
        continue
    most_streams = max(most_streams, state["chef_streams"])
    key = (state["chef_streams"], *state["stats"].values(), len(state["customers"]), state["pile"])
    if key != previous:
        previous = key
        print(
            f"{elapsed:5.0f}s streams={state['chef_streams']} served={state['stats']['served']}"
            f" tips={state['stats']['tips']} hungry={state['stats']['left_sad']}"
            f" seated={len(state['customers'])} pile={state['pile']}"
            f"{' flies' if state['flies'] else ''}",
            flush=True,
        )
    time.sleep(5)

with open(args.out.removesuffix(".json") + ".jsonl", "w", encoding="utf-8") as out:
    out.writelines(json.dumps(entry) + "\n" for entry in entries)

calls = [e["detail"] for e in entries if e["method"] == "tools/call"]
results = [e["detail"] for e in entries if e["method"] == "tools/call result"]
frames = [e["detail"] for e in entries if e["method"] == "notifications/events/event"]
tools = collections.Counter(c["name"] for c in calls)
says = [c["arguments"] for c in calls if c["name"] == "say"]
to_cooks = [s["text"] for s in says if re.search(r"\bcooks?\b", s.get("text", ""), re.I)]
served = state["stats"]["served"]
report = {
    "room": ROOM.rsplit("/", 1)[-1],
    "seconds": args.seconds,
    "most_streams": most_streams,
    "served": served,
    "tips": state["stats"]["tips"],
    "left_hungry": state["stats"]["left_sad"],
    "tossed": state["pile"],
    "flies": state["flies"],
    "tools": dict(tools),
    "cook_calls_per_dish_served": round(tools["cook"] / served, 2) if served else None,
    "refused": sum(1 for r in results if r.get("isError")),
    "says": len(says),
    "says_to_a_customer": sum(1 for s in says if s.get("customer_id")),
    "says_naming_a_cook": len(to_cooks),
    "said_to_cooks": to_cooks[:6],
    "event_frames": len(frames),
    "event_occurrences": len({(f["name"], f["cursor"]) for f in frames}),
}
with open(args.out, "w", encoding="utf-8") as out:
    json.dump(report, out, indent=2)
print(json.dumps(report, indent=2))
