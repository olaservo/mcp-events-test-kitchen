"""End-to-end check: fast-agent's client (passthrough model) against a local server at GAME_SPEED=4.

Run with fast-agent 0.10.72 or later:
    uv run --no-project --with fast-agent-mcp==0.10.72 --with-requirements <kitchen>/requirements.txt
        python <kitchen>/dev/e2e.py <kitchen>/app.py <kitchen>/dev/fastagent.test.yaml
"""

import asyncio
import json
import os
import subprocess
import sys
import time
import httpx
from fast_agent import FastAgent
from fast_agent.mcp.helpers.content_helpers import get_text

APP, CONFIG = sys.argv[1], sys.argv[2]
BASE = "http://127.0.0.1:8798"
env = dict(os.environ, GAME_SPEED="4")
server = subprocess.Popen(
    [sys.executable, APP, "--port", "8798"],
    env=env,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)

ROOM = BASE + "/r/e2e-check"


def state():
    return httpx.get(ROOM + "/state").json()


async def until(check, what, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return
        await asyncio.sleep(0.1)
    raise AssertionError("timed out: " + what)


try:
    for _ in range(100):
        try:
            httpx.get(BASE + "/health")
            break
        except httpx.HTTPError:
            time.sleep(0.1)
    print("before cook connects: open =", state()["open"])
    fast = FastAgent("kitchen-e2e", config_path=CONFIG, ignore_unknown_args=True)

    @fast.agent(name="cook", model="passthrough", servers=["kitchen"])
    async def main():
        async with fast.run() as app:
            m = app.cook.aggregator.events
            subs = [
                await m.subscribe("kitchen", n, {}, wake=True)
                for n in ("diner.customer", "kitchen.timer", "town.happening")
            ]
            print("deliveries:", [s.delivery for s in subs])
            await until(lambda: state()["chef_streams"] == 3, "3 streams")
            print("after connect: open =", state()["open"], "streams =", state()["chef_streams"])

            await asyncio.wait_for(app.cook.wait_for_event_wake(), timeout=20)
            text = "\n".join(app.cook.take_event_messages())
            assert '"kind": "arrived"' in text, "not woken by an arrival"
            print("woken by arrival")

            async def tool(name, args=None):
                r = await app.cook.call_tool(f"kitchen__{name}", args or {})
                return get_text(r.content[0]), r.is_error

            view = json.loads((await tool("look"))[0])
            c = view["customers"][0]
            print("customer:", c["name"], "orders", c["order"])
            print("cook:", (await tool("cook", {"dish": c["order"]}))[0])
            early = await tool("serve", {"customer_id": c["id"]})
            assert early[1], "serving too early was not refused"
            print("serve too early:", early)
            # Other events, such as a new arrival, can come before the dish is ready.
            await until(
                lambda: any('"state": "ready"' in t for t in app.cook.take_event_messages()),
                "timer event when the dish was ready",
                timeout=30,
            )
            print("timer ready event")
            print("serve:", (await tool("serve", {"customer_id": c["id"]}))[0])
            print("say:", (await tool("say", {"text": "Welcome to Lantern Street!"}))[0])
            print("stats:", state()["stats"], "chef_says:", state()["chef_says"])

            httpx.post(ROOM + "/happening", json={"kind": "goose"})
            await until(
                lambda: any("goose" in t for t in app.cook.take_event_messages()), "goose event"
            )
            print("goose event arrived")

            print("cook again:", (await tool("cook", {"dish": "miso_soup"}))[0])
            await until(
                lambda: any(s["state"] == "burnt" for s in state()["stations"]), "burn", timeout=30
            )
            burnt = next(s["id"] for s in state()["stations"] if s["state"] == "burnt")
            print("burnt on", burnt, "| toss:", (await tool("toss", {"station": burnt}))[0])
            bad = await tool("cook", {"dish": "lasagna"})
            assert bad[1], "an unknown dish was not refused"
            print("bad dish:", bad)

            for s in subs:
                await m.unsubscribe(s.key)
            await until(lambda: state()["chef_streams"] == 0, "streams closed")
            print("after unsubscribe: streams =", state()["chef_streams"])
            print("feed tail:", [f["text"] for f in state()["feed"][-4:]])

    asyncio.run(main())
    print("KITCHEN E2E OK")
finally:
    server.terminate()
