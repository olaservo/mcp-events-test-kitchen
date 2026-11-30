# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx"]
# ///
"""Protocol and game-rule check over raw MCP, with no MCP client library. About 1 minute.

It starts its own server at GAME_SPEED=6 with the python that runs it, so that python needs
the server's dependencies:

    uv run --with-requirements requirements.txt dev/wire_check.py
"""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cook import EVENTS_EXTENSION, Kitchen, ToolFailed  # noqa: E402

SERVER = "http://127.0.0.1:8795"
BASE = SERVER + "/r/wire-check"
passed = 0


def check(what: str, ok: Any) -> None:
    global passed
    if not ok:
        raise AssertionError(what)
    passed += 1
    print("ok  ", what)


def state() -> dict[str, Any]:
    return httpx.get(BASE + "/state").json()


def log_methods() -> list[str]:
    return [entry["method"] for entry in httpx.get(BASE + "/log").json()["entries"]]


async def until(test, what: str, timeout: float = 20) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if test():
            return
        await asyncio.sleep(0.1)
    raise AssertionError("timed out: " + what)


async def next_event(wakes: asyncio.Queue, test, what: str, timeout: float = 20) -> dict[str, Any]:
    try:
        async with asyncio.timeout(timeout):
            while True:
                event = await wakes.get()
                if test(event):
                    return event
    except TimeoutError:
        raise AssertionError("timed out: " + what) from None


async def main() -> None:
    kitchen = Kitchen(BASE + "/mcp")
    wakes: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

    # Rooms: the front door hands out a new one each time, and each has its own game.
    doors = [httpx.get(SERVER + "/").headers["location"] for _ in range(2)]
    check(
        "the front door redirects to a new room each time",
        doors[0] != doors[1] and all(d.startswith("/r/") for d in doors),
    )
    check("a redirect alone opens no room", httpx.get(SERVER + "/health").json()["rooms"] == 0)
    check("the room page is served", "<svg" in httpx.get(BASE).text)
    check(
        "a bad room name is refused", httpx.get(SERVER + "/r/Not_A_Room/state").status_code == 404
    )
    check(
        "an endpoint with no room says where to go",
        "/r/<room>/mcp" in httpx.post(SERVER + "/mcp").json()["error"],
    )

    # Closed: nobody is seated, but the town still happens.
    check("closed before a cook connects", not state()["open"])
    check("doorbell seats nobody while closed", httpx.post(BASE + "/bell").json()["seated"] is None)
    check("a second ring straight away is refused", httpx.post(BASE + "/bell").status_code == 429)
    httpx.post(BASE + "/happening", json={"kind": "bus"})
    check("bus seats nobody while closed", not state()["customers"])
    check("the unpushed event is marked in the feed", state()["feed"][-1].get("streams") == 0)

    found = await kitchen.request("server/discover", {})
    check(
        "server/discover advertises the Events extension",
        EVENTS_EXTENSION in found["capabilities"]["extensions"],
    )
    listed = await kitchen.request("events/list", {})
    check(
        "events/list offers poll and push",
        all(e["delivery"] == ["poll", "push"] for e in listed["events"]),
    )
    # Cursors and eventIds name the game, so ones from before a restart or a sweep are told apart.
    boot = state()["boot"]
    start = f"{boot}:0"
    polled = await kitchen.request("events/poll", {"name": "town.happening", "cursor": start})
    check(
        "events/poll from the start returns the bus",
        polled["events"][0]["data"]["kind"] == "bus" and not polled["truncated"],
    )
    check("an eventId names the game", polled["events"][0]["eventId"].startswith(f"ev-{boot}-"))
    check(
        "a polled event leaves the cursor to the result",
        "cursor" not in polled["events"][0] and polled["cursor"],
    )
    town = {"name": "town.happening", "cursor": start}
    aged = await kitchen.request("events/poll", town | {"maxAgeMs": 0})
    check(
        "maxAgeMs skips older events and says so",
        not aged["events"] and aged["truncated"] and aged["cursor"] == polled["cursor"],
    )
    recent = await kitchen.request("events/poll", town | {"maxAgeMs": 600_000})
    check(
        "maxAgeMs keeps the recent ones",
        len(recent["events"]) == len(polled["events"]) and not recent["truncated"],
    )
    body, headers = kitchen.message("events/poll", {"name": "town.happening"})
    for what, sent in (("a wrong", {"Mcp-Name": "kitchen.timer"}), ("no", {})):
        sent = sent | {"Mcp-Method": headers["Mcp-Method"]}
        refused = await kitchen.http.post(kitchen.url, json=body, headers=sent)
        check(
            f"a poll with {what} Mcp-Name header is refused",
            refused.status_code == 400 and refused.json()["error"]["code"] == -32020,
        )
    # A request that states no protocol version is taken to be from before 2026-07-28.
    old = httpx.post(
        kitchen.url,
        json={"jsonrpc": "2.0", "id": 1, "method": "events/poll", "params": town},
        headers={"Accept": "application/json, text/event-stream"},
    )
    check("an older protocol version has no events methods", "-32601" in old.text)
    try:
        await kitchen.request("events/poll", {"name": "no.such.event"})
        check("unknown event type is refused", False)
    except RuntimeError as exc:
        check("unknown event type is refused", "-32023" in str(exc))
    for stale in ("3", "0badc0de:3", "soon"):
        replayed = await kitchen.request("events/poll", {"name": "town.happening", "cursor": stale})
        check(
            f"a cursor {stale!r} from another game replays this one and says events may be missing",
            replayed["truncated"]
            and replayed["events"][0]["data"]["kind"] == "bus"
            and replayed["cursor"].startswith(f"{boot}:"),
        )
    try:
        await kitchen.request("events/poll", town | {"maxEvents": 0})
        check("a poll with maxEvents 0 is refused", False)
    except RuntimeError as exc:
        check("a poll with maxEvents 0 is refused", "-32602" in str(exc))

    # Push: three streams open the diner, and the first arrival is pushed.
    names = ["diner.customer", "kitchen.timer", "town.happening"]
    streams = [asyncio.create_task(kitchen.stream(name, wakes)) for name in names]
    await until(lambda: state()["chef_streams"] == 3, "three streams open")
    check("open once streams are held", state()["open"])
    arrival = await next_event(wakes, lambda e: e["data"].get("kind") == "arrived", "arrival")
    check(
        "an arrival is pushed with a cursor",
        arrival["name"] == "diner.customer" and arrival["cursor"],
    )
    check(
        "the feed marks it as pushed",
        any(n.get("event") == "diner.customer" and n["streams"] == 1 for n in state()["feed"]),
    )
    check(
        "the page gets an event effect with a seat",
        any(e["kind"] == "event" and "seat" in e for e in state()["effects"]),
    )

    view = json.loads(await kitchen.tool("look"))
    customer = view["customers"][0]
    check("look hides the page-only fields", "color" not in customer and "wire" not in view)
    await kitchen.tool("cook", dish=customer["order"])
    try:
        await kitchen.tool("serve", customer_id=customer["id"])
        check("serving too early is refused", False)
    except ToolFailed as exc:
        check("serving too early is refused with a reason", "ready yet" in str(exc))
    ready = await next_event(wakes, lambda e: e["data"].get("state") == "ready", "ready timer")
    check("the timer is pushed when the dish is ready", ready["data"]["dish"] == customer["order"])
    served = await kitchen.tool("serve", customer_id=customer["id"])
    check("serving earns a tip", "tips" in served and state()["stats"]["served"] == 1)
    said = await kitchen.tool("say", text="Welcome to Lantern Street!")
    check("say reaches the page", said and state()["chef_says"] == "Welcome to Lantern Street!")
    heard = json.loads(await kitchen.tool("look"))["heard"]
    check(
        "look returns what was said",
        heard[-1]["text"] == "Welcome to Lantern Street!" and heard[-1]["seconds_ago"] < 5,
    )

    # A goose, a burn and a toss.
    httpx.post(BASE + "/happening", json={"kind": "goose"})
    goose = await next_event(wakes, lambda e: e["data"].get("kind") == "goose", "goose")
    check("the goose is pushed", "goose" in goose["data"]["text"])
    await kitchen.tool("cook", dish="miso_soup")
    burnt = await next_event(wakes, lambda e: e["data"].get("state") == "burnt", "burnt timer", 30)
    check("a neglected dish burns and says so", burnt["data"]["dish"] == "miso_soup")
    check(
        "toss frees the station",
        "Tossed" in await kitchen.tool("toss", station=burnt["data"]["station"]),
    )
    try:
        await kitchen.tool("cook", dish="lasagna")
        check("an unknown dish is refused", False)
    except ToolFailed as exc:
        check("an unknown dish is refused with the menu", "not on the menu" in str(exc))

    # Tossed dishes pile up for the day, and the third plate draws flies with a pushed event.
    first = state()
    check("a tossed dish joins the pile", first["pile"] == 1 and not first["flies"])
    for _ in range(2):
        await kitchen.tool("cook", dish="onigiri")
        last = await kitchen.tool("toss", station="board")
    check("the third plate draws flies", "flies" in last and state()["flies"])
    flies = await next_event(wakes, lambda e: e["data"].get("kind") == "flies", "flies")
    check("the flies are pushed to the cook", flies["name"] == "town.happening")
    check("the pile stays", state()["pile"] == 3)

    # Another room has seen none of this.
    other = httpx.get(SERVER + "/r/other-room/state").json()
    check(
        "another room is untouched",
        not other["open"] and not other["feed"] and other["wire"][0]["cursor"] == 0,
    )
    check(
        "another room's log is empty", not httpx.get(SERVER + "/r/other-room/log").json()["entries"]
    )

    # The wire log saw all of it.
    methods = log_methods()
    for method in (
        "events/stream",
        "notifications/events/active",
        "notifications/events/event",
        "tools/call",
        "tools/call result",
    ):
        check(f"wire log has {method}", method in methods)
    wire = {sub["name"]: sub for sub in state()["wire"]}
    check(
        "push counts are kept per event type",
        wire["diner.customer"]["pushed"] >= 1 and wire["kitchen.timer"]["pushed"] >= 2,
    )

    one = await kitchen.request(
        "events/poll", {"name": "kitchen.timer", "cursor": start, "maxEvents": 1}
    )
    check(
        "maxEvents caps a poll and says there is more",
        len(one["events"]) == 1 and one["hasMore"] and one["cursor"] == f"{boot}:1",
    )

    # Heartbeats: a stream of a quiet event type still gets them while other types are busy.
    async def quiet_stream() -> None:
        params = {"name": "town.happening", "heartbeatMs": 3000}
        body, headers = kitchen.message("events/stream", params)
        async with kitchen.http.stream("POST", kitchen.url, json=body, headers=headers) as r:
            async for _ in r.aiter_lines():
                pass

    quiet = asyncio.create_task(quiet_stream())
    for _ in range(3):
        httpx.post(BASE + "/bell")
        await asyncio.sleep(2.2)
    quiet.cancel()
    entries = httpx.get(BASE + "/log").json()["entries"]
    opened = [e for e in entries if e["method"] == "events/stream"]
    stream_id = next(e["detail"]["stream"] for e in opened if e["detail"]["heartbeatMs"] == 3000)
    beats = [
        e
        for e in entries
        if e["method"] == "notifications/events/heartbeat" and e["detail"]["stream"] == stream_id
    ]
    check("a quiet stream gets heartbeats while other types are busy", len(beats) >= 2)
    await until(lambda: state()["chef_streams"] == 3, "the quiet stream closed")

    # A fresh day clears the board but keeps cursors moving forward.
    cursor_before = wire["town.happening"]["cursor"]
    httpx.post(BASE + "/reset")
    fresh = await next_event(wakes, lambda e: e["data"].get("kind") == "new_day", "new day")
    check(
        "a fresh day is pushed and its cursor moves on",
        fresh["cursor"] == f"{boot}:{cursor_before + 1}",
    )
    check("the score is wiped", state()["stats"] == {"served": 0, "tips": 0, "left_sad": 0})

    # Resume: drop a stream, miss an event, and get it on reconnect from the cursor.
    streams[2].cancel()
    await until(lambda: state()["chef_streams"] == 2, "one stream closed")
    httpx.post(BASE + "/happening", json={"kind": "flicker"})
    await asyncio.sleep(0.5)
    streams[2] = asyncio.create_task(kitchen.stream("town.happening", wakes))
    missed = await next_event(
        wakes, lambda e: e["data"].get("kind") == "flicker", "replayed flicker"
    )
    check("a missed event is replayed from the cursor", missed["name"] == "town.happening")

    # The cook leaves: the diner closes after the idle time and sends everyone home.
    await until(lambda: state()["customers"], "someone seated", 30)
    guest = state()["customers"][0]["id"]
    try:
        await kitchen.tool("say", text="Is anyone there?", customer_id="c999")
        check("say to a customer who is not there is refused", False)
    except ToolFailed:
        check("a refused say is not said", state()["chef_says"] != "Is anyone there?")
    kind = await kitchen.tool("say", text="Nearly there!", customer_id=guest)
    again = await kitchen.tool("say", text="Any minute now!", customer_id=guest)
    check("a kind word buys patience once", "brightens" in kind and "politely" in again)
    for task in streams:
        task.cancel()
    await asyncio.gather(*streams, return_exceptions=True)
    await until(lambda: state()["chef_streams"] == 0, "streams closed")
    await asyncio.sleep(4.5)
    arrivals = state()["wire"][0]["cursor"]
    await until(lambda: not state()["open"], "diner closes", 30)
    check("nobody new arrives once the cook is gone", state()["wire"][0]["cursor"] == arrivals)
    await until(lambda: not state()["customers"], "closing sends the customers home", 5)
    check("closing sends the customers home", not state()["customers"])
    check("nobody is counted as left hungry for it", state()["stats"]["left_sad"] == 0)
    await kitchen.close()

    # A visitor calls in the stand-in cook, which the server runs against the room's own endpoint.
    check("no stand-in cook to start with", state()["stand_in"]["left_s"] == 0)
    check("a stand-in cook can be called in", httpx.post(BASE + "/stand-in").status_code == 200)
    check("a second one is refused", httpx.post(BASE + "/stand-in").status_code == 409)
    await until(lambda: state()["chef_streams"] == 3, "the stand-in opens three streams")
    check("the stand-in opens the diner", state()["open"] and state()["stand_in"]["left_s"] > 0)
    await until(lambda: state()["stats"]["served"] > 0, "the stand-in serves someone", 30)
    check("the stand-in serves a customer", state()["stats"]["served"] > 0)
    await until(lambda: state()["chef_streams"] == 0, "the stand-in goes home", 40)
    check("the stand-in goes home after its shift", state()["stand_in"]["left_s"] == 0)

    # The house holds three rooms in this run, and sweeps the ones nobody visits.
    for name in ("other-room", "sweep-me"):
        httpx.get(SERVER + f"/r/{name}/state")
    check(
        "a fourth room is refused while three are in use",
        httpx.get(SERVER + "/r/one-too-many/state").status_code == 503,
    )
    end = time.monotonic() + 12
    while time.monotonic() < end and httpx.get(SERVER + "/health").json()["rooms"] > 1:
        state()
        await asyncio.sleep(0.5)
    check(
        "idle rooms are swept and the watched one stays",
        httpx.get(SERVER + "/health").json()["rooms"] == 1 and state()["wire"][0]["cursor"] > 0,
    )
    check(
        "a swept room's place can be taken",
        httpx.get(SERVER + "/r/one-too-many/state").status_code == 200,
    )


server = subprocess.Popen(
    [sys.executable, str(ROOT / "app.py"), "--port", "8795"],
    # No happenings of the town's own, so a goose cannot steal the dish a check is waiting on.
    env=dict(
        os.environ,
        GAME_SPEED="6",
        MAX_ROOMS="3",
        ROOM_IDLE_S="8",
        STAND_IN_S="25",
        STAND_IN_THINK_S="0.3",
        HAPPENING_EVERY_S="100000,100000",
    ),
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
try:
    for _ in range(100):
        try:
            httpx.get(SERVER + "/health")
            break
        except httpx.HTTPError:
            time.sleep(0.1)
    asyncio.run(main())
    print(f"WIRE CHECK OK ({passed} checks)")
finally:
    server.terminate()
