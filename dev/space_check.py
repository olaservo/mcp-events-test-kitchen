"""Quick push check against the hosted Space: subscribe, wake on an arrival, unsubscribe.

Run from a fast-agent checkout on feat/mcp-events-push:
    uv run python <kitchen>/dev/space_check.py <config pointing at the Space>
"""

import asyncio
import sys
from fast_agent import FastAgent

fast = FastAgent("q", config_path=sys.argv[1], ignore_unknown_args=True)


@fast.agent(name="cook", model="passthrough", servers=["kitchen"])
async def main():
    async with fast.run() as app:
        m = app.cook.aggregator.events
        subs = [
            await m.subscribe("kitchen", n, {}, wake=True)
            for n in ("diner.customer", "kitchen.timer", "town.happening")
        ]
        print("deliveries:", [s.delivery for s in subs])
        await asyncio.wait_for(app.cook.wait_for_event_wake(), timeout=60)
        assert "arrived" in "\n".join(app.cook.take_event_messages()), "not woken by an arrival"
        print("woken by an arrival")
        for s in subs:
            await m.unsubscribe(s.key)


asyncio.run(main())
