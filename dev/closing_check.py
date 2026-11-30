# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx"]
# ///
"""Check that the diner closes for the night, with short limits. About 30 seconds.

uv run --with-requirements requirements.txt dev/closing_check.py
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
from cook import Kitchen, ToolFailed  # noqa: E402

SERVER = "http://127.0.0.1:8796"
BASE = SERVER + "/r/closing-check"
passed = 0


def check(what: str, ok: Any) -> None:
    global passed
    if not ok:
        raise AssertionError(what)
    passed += 1
    print("ok  ", what)


def closing(event: dict[str, Any]) -> bool:
    return event["name"] == "town.happening" and event["data"]["kind"] == "closing_time"


async def wait_for(wakes: asyncio.Queue, test, what: str, timeout: float) -> dict[str, Any]:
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
    streams = [
        asyncio.create_task(kitchen.stream(name, wakes))
        for name in ("diner.customer", "town.happening", "kitchen.timer")
    ]
    try:
        # No page looks in, as with a cook left running with the page shut.
        event = await wait_for(wakes, closing, "closing time with nobody watching", 15)
        check("closing time comes when no page looks in", "room page" in event["data"]["text"])
        view = json.loads(await kitchen.tool("look"))
        check("look shows the diner closed", not view["open"] and view["night"] == "unwatched")
        check("nobody is left waiting", not view["customers"])
        try:
            await kitchen.tool("cook", dish="onigiri")
            check("cook is refused while closed", False)
        except ToolFailed as exc:
            check("cook is refused while closed", "closed for the night" in str(exc))
        while not wakes.empty():
            wakes.get_nowait()
        await asyncio.sleep(6)
        check("no events while closed", wakes.empty())

        # The page looks in, and the diner opens again. It keeps looking, and the shift runs out.
        state = httpx.get(BASE + "/state").json()
        check("a page looking in reopens it", state["night"] is None)
        opened = time.monotonic()
        late = None
        while late is None and time.monotonic() - opened < 20:
            state = httpx.get(BASE + "/state").json()
            if state["night"] == "late":
                late = time.monotonic() - opened
            await asyncio.sleep(0.5)
        check("a watched diner closes after the longest shift", late and 9 < late < 14)
        event = await wait_for(wakes, closing, "closing time after a long shift", 5)
        check("the long shift sends closing time", "long shift" in event["data"]["text"])
        await asyncio.sleep(1.5)
        state = httpx.get(BASE + "/state").json()
        check("a watching page does not reopen it", state["night"] == "late" and not state["open"])
        check("the page gets the limits", state["max_shift_s"] == 10 and state["unwatched_s"] == 4)

        httpx.post(BASE + "/reset")
        await asyncio.sleep(1)
        state = httpx.get(BASE + "/state").json()
        check("a fresh day reopens it", state["night"] is None and state["open"])
    finally:
        for task in streams:
            task.cancel()
        await kitchen.close()


server = subprocess.Popen(
    [sys.executable, str(ROOT / "app.py"), "--port", "8796"],
    env=dict(
        os.environ,
        GAME_SPEED="6",
        UNWATCHED_S="4",
        MAX_SHIFT_S="10",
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
    print(f"CLOSING CHECK OK ({passed} checks)")
finally:
    server.terminate()
