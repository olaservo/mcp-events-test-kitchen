"""Stage a scene in-process and screenshot the page with headless Chrome. Needs no MCP client.

    uv run --with-requirements requirements.txt python dev/stage.py <scene> <out.png> [query] [WxH] [ms]

Scenes: busy, quiet, closed, trouble. The optional query string is passed to the page,
for example "fx=goose" to play an effect on load.
"""

import subprocess
import sys
import threading
import time
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app as kitchen  # noqa: E402

SCENE = sys.argv[1]
SHOT = sys.argv[2]
QUERY = sys.argv[3] if len(sys.argv) > 3 else ""
SIZE = sys.argv[4] if len(sys.argv) > 4 else "1280x900"
BUDGET = sys.argv[5] if len(sys.argv) > 5 else "5000"
PORT = 8799
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

ROOM = "stage-room"
game = kitchen.room_named(ROOM)
assert game is not None
now = time.monotonic()
FAR = now + 3600


def seat(index: int, seat_no: int, order: str, patience: float, grumbled: bool = False) -> None:
    name, about, color, accessory = kitchen.TOWNSFOLK[index]
    game.customer_count += 1
    game.customers.append(
        kitchen.Customer(
            id=f"c{game.customer_count}",
            name=name,
            about=about,
            color=color,
            accessory=accessory,
            seat=seat_no,
            order=order,
            leaves_at=now + 600 * patience,
            grumbled=grumbled,
        )
    )


def station(station_id: str, dish: str, state: str) -> None:
    target = game.station(station_id)
    target.dish, target.state = dish, state
    target.ready_at = now + 40 if state == "cooking" else now
    target.burns_at = now + 30 if state == "ready" and target.kind != "board" else None


kitchen.PATIENCE_S = 600
if SCENE != "closed":
    game.chef_seen_at = FAR
    game.next_arrival = FAR
    game.next_happening = FAR

if SCENE == "busy":
    seat(0, 0, "curry", 0.9)
    seat(4, 1, "onigiri", 0.6)
    seat(3, 2, "pudding", 0.35, grumbled=True)
    seat(7, 3, "omurice", 0.15, grumbled=True)
    station("board", "onigiri", "ready")
    station("burner-1", "curry", "cooking")
    station("burner-2", "omurice", "ready")
    station("oven", "pudding", "cooking")
    game.chef_says, game.chef_says_at = (
        "Evening, everyone! Curry is on, and the pudding is almost set.",
        FAR,
    )
    game.served, game.tips, game.left_sad = 7, 23, 1
    game.note("customer", "Old Mr. Bramble comes in and orders curry rice.")
    game.note("chef", "Starts curry rice on burner-1.")
    game.note("timer", "Ding! The onigiri on board is ready.")
    game.note("town", "A goose waddles in. It honks at the stove and leaves.")
elif SCENE == "quiet":
    seat(1, 1, "miso_soup", 0.8)
    seat(5, 3, "yakisoba", 0.7)
    station("burner-1", "miso_soup", "cooking")
    game.served, game.tips = 2, 6
elif SCENE == "trouble":
    seat(2, 0, "yakisoba", 0.2, grumbled=True)
    seat(6, 2, "miso_soup", 0.5)
    seat(1, 3, "pudding", 0.05, grumbled=True)
    station("burner-1", "yakisoba", "burnt")
    station("burner-2", "miso_soup", "ready")
    station("oven", "pudding", "burnt")
    station("board", "onigiri", "cooking")
    game.served, game.tips, game.left_sad = 12, 41, 4
    game.pile = 5
    # Three cooks' worth of streams, to see the kitchen crowded.
    for i in range(9):
        game.open_streams[i + 1] = kitchen.DESCRIPTORS[i % 3].name

server = uvicorn.Server(
    uvicorn.Config(kitchen.app, host="127.0.0.1", port=PORT, log_level="warning")
)
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
while not server.started:
    time.sleep(0.05)

width, height = SIZE.split("x")
url = f"http://127.0.0.1:{PORT}/r/{ROOM}" + (f"?{QUERY}" if QUERY else "")
subprocess.run(
    [
        CHROME,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        f"--window-size={width},{height}",
        f"--virtual-time-budget={BUDGET}",
        f"--screenshot={SHOT}",
        url,
    ],
    capture_output=True,
    timeout=90,
    check=False,
)
server.should_exit = True
thread.join(timeout=5)
print("wrote", SHOT)
