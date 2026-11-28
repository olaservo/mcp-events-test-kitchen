"""Play a run of show on a Space, unattended, for a screen recording. Standard library only.

    python dev/show.py <plan file> [--minutes 6] [--bus 60] [--out runs/<time>]

The plan is plain text. Each line is one room: a scene from scene.sh, the model for its cooks,
and optionally the minutes for that take. Rooms on consecutive lines are one take: they run at
the same time and share the screen. A blank line ends the take. Lines that start with # are
skipped.

    solo   hf.zai-org/GLM-5.3-Flash:baseten   3

    duo    hf.zai-org/GLM-5.3-Flash:baseten
    duo    hf.deepseek-ai/DeepSeek-V4.1-Flash-1017:krea

For each take it opens the page in the browser, starts the cooks with scene.sh, watches every
room with shift.py, which presses the festival bus at the --bus seconds, and goes on to the
next take when the cooks stop. After the last take it waits for the diners to close. Each
room's cook logs, sessions, wire log and report are kept under --out. Run it from Git Bash with
FAST_AGENT_CHECKOUT set, as scene.sh needs. keep.py then gathers the traces and the Space log.
"""

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from datetime import UTC, datetime
from pathlib import Path

DEV = Path(__file__).resolve().parent
SITE = os.environ.get("KITCHEN_SITE", "https://olaservo-mcp-events-test-kitchen.hf.space").rstrip(
    "/"
)

parser = argparse.ArgumentParser()
parser.add_argument("plan")
parser.add_argument("--minutes", type=int, default=6, help="shift length when the plan gives none")
parser.add_argument("--bus", default="60", help="seconds into a shift to press the bus")
parser.add_argument("--out", default=time.strftime("runs/%Y%m%d-%H%M%S"))
parser.add_argument("--lead", type=float, default=10, help="seconds on the page before cooks start")
parser.add_argument("--gap", type=float, default=10, help="seconds between takes")
parser.add_argument("--no-browser", action="store_true")
args = parser.parse_args()
OUT = Path(args.out).resolve()


def short(model: str) -> str:
    """hf.zai-org/GLM-5.3-Flash:baseten is GLM-5.3-Flash."""
    return re.split(r"[:?]", model.removeprefix("hf."))[0].rsplit("/", 1)[-1]


def read_plan(path: str) -> list[list[tuple[str, str, int | None]]]:
    takes: list[list[tuple[str, str, int | None]]] = [[]]
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("#"):
            continue
        if not line:
            takes.append([])
            continue
        scene, model, *minutes = line.split()
        takes[-1].append((scene, model, int(minutes[0]) if minutes else None))
    return [take for take in takes if take]


def length(take: list[tuple[str, str, int | None]]) -> int:
    """A take lasts the minutes one of its lines gives, or --minutes when none does."""
    return max((m for _, _, m in take if m), default=args.minutes)


def wall(rooms: list[dict]) -> str:
    """A page that shows every room of a take side by side, each under its scene and model."""
    cells = "".join(
        f"<figure><figcaption>{html.escape(room['label'])}</figcaption>"
        f'<div><iframe src="{html.escape(room["url"])}"></iframe></div></figure>'
        for room in rooms
    )
    return f"""<!doctype html>
<meta charset="utf-8">
<title>MCP Events Test Kitchen: {len(rooms)} rooms</title>
<style>
  html, body {{ height: 100%; margin: 0; background: #2b2118; overflow: hidden; }}
  main {{ display: grid; height: 100%; gap: 6px; padding: 6px; box-sizing: border-box;
          grid-template-columns: repeat({min(len(rooms), 2 if len(rooms) <= 4 else 3)}, minmax(0, 1fr));
          grid-auto-rows: minmax(0, 1fr); }}
  figure {{ margin: 0; display: flex; flex-direction: column; min-height: 0; }}
  figcaption {{ font: 600 20px/34px system-ui, sans-serif; color: #fdf3df; padding: 0 10px; }}
  figure div {{ flex: 1; min-height: 0; overflow: hidden; border-radius: 8px; position: relative; }}
  iframe {{ border: 0; transform-origin: 0 0; position: absolute; top: 0; left: 0; }}
</style>
<main>{cells}</main>
<script>
  // Each room is drawn at the width it was designed for, then scaled to its cell.
  const WIDTH = 1280;
  function fit() {{
    for (const box of document.querySelectorAll("figure div")) {{
      const scale = box.clientWidth / WIDTH;
      const frame = box.firstElementChild;
      frame.style.width = WIDTH + "px";
      frame.style.height = box.clientHeight / scale + "px";
      frame.style.transform = `scale(${{scale}})`;
    }}
  }}
  addEventListener("resize", fit);
  fit();
</script>
"""


def is_open(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/state", timeout=10) as response:
            return bool(json.load(response)["open"])
    except OSError:
        return False


bash = shutil.which("bash")
takes = read_plan(args.plan)
OUT.mkdir(parents=True, exist_ok=True)
total = sum(args.lead + length(take) * 60 + args.gap for take in takes) / 60 + 1.5
print(f"{len(takes)} takes, about {total:.0f} minutes. Output in {OUT}", flush=True)
rows = []

for number, take in enumerate(takes, 1):
    rooms = []
    minutes = length(take)
    for index, (scene, model, _) in enumerate(take):
        tail = f"-{number:02d}{'abcdef'[index] if len(take) > 1 else ''}"
        slug = re.sub(r"[^a-z0-9]+", "-", short(model).lower()).strip("-")
        name = f"{scene}-{slug}"[: 40 - len(tail)].rstrip("-") + tail
        rooms.append(
            {
                "scene": scene,
                "model": model,
                "name": name,
                "url": f"{SITE}/r/{name}",
                "label": f"{scene}: {short(model)}",
                "work": OUT / name,
            }
        )
    print(f"\ntake {number}: " + ", ".join(room["label"] for room in rooms), flush=True)

    # A room that an earlier run used still has that run's totals, feed and wire log. Start a
    # fresh day, and note where the wire log ends so the report covers this take only.
    for room in rooms:
        fresh = urllib.request.Request(room["url"] + "/reset", method="POST")
        urllib.request.urlopen(fresh, timeout=20).close()
        with urllib.request.urlopen(room["url"] + "/log", timeout=20) as response:
            room["after"] = max((e["seq"] for e in json.load(response)["entries"]), default=0)

    page = rooms[0]["url"]
    if len(rooms) > 1:
        file = OUT / f"take-{number:02d}.html"
        file.write_text(wall(rooms), encoding="utf-8")
        page = file.as_uri()
    shown_at = datetime.now(UTC).isoformat(timespec="seconds")
    if not args.no_browser:
        webbrowser.open(page)
    time.sleep(args.lead)

    started = time.monotonic()
    for room in rooms:
        room["work"].mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, COOK_MODEL=room["model"], SCENE_WORK=room["work"].as_posix())
        env["KITCHEN_SITE"] = SITE
        subprocess.run(
            [bash, str(DEV / "scene.sh"), room["scene"], room["name"], str(minutes)],
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
        )

    # A cook takes half a minute to connect. The shift's clock, and so the bus, starts when
    # every diner is open, and stops when the cooks do.
    while time.monotonic() - started < 90 and not all(is_open(room["url"]) for room in rooms):
        time.sleep(2)
    seconds = round(minutes * 60 - (time.monotonic() - started))
    watchers = []
    for room in rooms:
        watch = [sys.executable, str(DEV / "shift.py"), room["url"], str(seconds)]
        watch += [str(room["work"] / "report.json"), "--bus", args.bus]
        watch += ["--after", str(room["after"])]
        with open(room["work"] / "shift.log", "w", encoding="utf-8") as log:
            watchers.append(subprocess.Popen(watch, stdout=log, stderr=subprocess.STDOUT))
    for watcher in watchers:
        watcher.wait()

    for room in rooms:
        try:
            report = json.loads((room["work"] / "report.json").read_text(encoding="utf-8"))
        except OSError:
            report = {}
        row = {"take": number, "scene": room["scene"], "model": short(room["model"])}
        row |= {"room": room["name"], "shown_at": shown_at}
        for key in ("served", "tossed", "flies", "refused", "says", "says_naming_a_cook"):
            row[key] = report.get(key)
        row["cooked_per_served"] = report.get("cook_calls_per_dish_served")
        rows.append(row)
        print("  " + json.dumps(row), flush=True)
    (OUT / "summary.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")

    # A diner closes 90 s after its last cook stops. Only the last take stays to watch that.
    deadline = time.monotonic() + (150 if number == len(takes) else 0)
    while time.monotonic() < deadline and any(is_open(room["url"]) for room in rooms):
        time.sleep(5)
    time.sleep(args.gap)

print(f"\nDone. Summary in {OUT / 'summary.json'}", flush=True)
