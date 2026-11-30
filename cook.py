# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///
"""A scripted stand-in cook. It speaks raw MCP over HTTP, with no model and no MCP SDK.

It speaks protocol revision 2026-07-28, the first that the Events extension is defined for.

It opens an events/stream for each event type, waits to be woken by a pushed event, then
plays a turn with the tools the way the server instructions describe.

    uv run cook.py http://127.0.0.1:7860/r/my-kitchen/mcp
    uv run cook.py https://olaservo-mcp-events-test-kitchen.hf.space/r/my-kitchen/mcp --shift 180

The URL is a room's MCP endpoint. Any room name works, and the page for it is the same URL
without /mcp.

--think is the pause before each tool call. Raise it to stand in for a slow model.
"""

import argparse
import asyncio
import contextlib
import itertools
import json
import random
from collections.abc import Callable
from typing import Any

import httpx

EVENT_TYPES = ["diner.customer", "kitchen.timer", "town.happening"]
PROTOCOL = "2026-07-28"
EVENTS_EXTENSION = "io.modelcontextprotocol/events"
HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": PROTOCOL,
}
# Every request says which protocol it speaks, who is asking and what the client supports.
META = {
    "io.modelcontextprotocol/protocolVersion": PROTOCOL,
    "io.modelcontextprotocol/clientInfo": {"name": "stand-in-cook", "version": "1"},
    "io.modelcontextprotocol/clientCapabilities": {"extensions": {EVENTS_EXTENSION: {}}},
}
GREETINGS = [
    "Welcome in, {name}! One {dish} coming up.",
    "Evening, {name}. {dish}, was it? Sit tight.",
    "Good to see you, {name}. The {dish} won't be long.",
]
SOOTHERS = [
    "Nearly there, {name}. Thank you for waiting.",
    "Sorry for the wait, {name}. Yours is next.",
]


class ToolFailed(Exception):
    pass


class Kitchen:
    """The few MCP requests a cook needs, as plain JSON-RPC over streamable HTTP."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.http = httpx.AsyncClient(headers=HEADERS, timeout=httpx.Timeout(30, read=None))
        self.ids = itertools.count(1)
        self.cursors: dict[str, str] = {}

    async def close(self) -> None:
        await self.http.aclose()

    def message(self, method: str, params: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
        """A request and the headers that mirror it. Mcp-Name is the tool or event it names."""
        headers = {"Mcp-Method": method}
        if "name" in params:
            headers["Mcp-Name"] = params["name"]
        params = params | {"_meta": META}
        return {"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params}, headers

    async def discover(self) -> None:
        """A client must not send events requests to a server that has not advertised them."""
        found = await self.request("server/discover", {})
        if EVENTS_EXTENSION not in found.get("capabilities", {}).get("extensions", {}):
            raise SystemExit(f"{self.url} does not offer the Events extension.")

    async def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        body, headers = self.message(method, params)
        async with self.http.stream("POST", self.url, json=body, headers=headers) as response:
            # A refused request can come back as an HTTP error that still carries a JSON-RPC error.
            if "json" not in response.headers.get("content-type", ""):
                response.raise_for_status()
            async for message in _messages(response):
                if message.get("id") == body["id"]:
                    if "error" in message:
                        raise RuntimeError(f"{method}: {message['error']}")
                    return message["result"]
        raise RuntimeError(f"{method}: the response ended without a result")

    async def tool(self, name: str, **arguments: Any) -> str:
        result = await self.request("tools/call", {"name": name, "arguments": arguments})
        text = "\n".join(c.get("text", "") for c in result.get("content", []))
        if result.get("isError"):
            raise ToolFailed(text)
        return text

    async def stream(self, name: str, wakes: asyncio.Queue[dict[str, Any]]) -> None:
        """Hold an events/stream open and queue what it pushes. Resume from the cursor if it drops."""
        while True:
            params: dict[str, Any] = {"name": name}
            if name in self.cursors:
                params["cursor"] = self.cursors[name]
            body, headers = self.message("events/stream", params)
            try:
                async with self.http.stream(
                    "POST", self.url, json=body, headers=headers
                ) as response:
                    response.raise_for_status()
                    async for message in _messages(response):
                        frame = message.get("params", {})
                        if "cursor" in frame:
                            self.cursors[name] = frame["cursor"]
                        if message.get("method") == "notifications/events/event":
                            await wakes.put(frame)
            except (httpx.HTTPError, RuntimeError) as exc:
                print(f"  stream {name} dropped ({exc!r}), reconnecting")
            # A random wait, so that cooks don't all come back at once after a restart.
            await asyncio.sleep(random.uniform(1, 5))

    async def poll(self, name: str, wakes: asyncio.Queue[dict[str, Any]]) -> None:
        """The same events by events/poll, for comparing with push."""
        while True:
            params: dict[str, Any] = {"name": name}
            if name in self.cursors:
                params["cursor"] = self.cursors[name]
            try:
                result = await self.request("events/poll", params)
            except (httpx.HTTPError, RuntimeError) as exc:
                print(f"  poll {name} failed ({exc!r}), trying again")
                await asyncio.sleep(random.uniform(2, 6))
                continue
            self.cursors[name] = result["cursor"]
            for event in result["events"]:
                await wakes.put(event)
            await asyncio.sleep(result.get("nextPollMs", 3000) / 1000)


async def _messages(response: httpx.Response):
    """Yield the JSON-RPC messages of a response, whether it is JSON or an SSE stream."""
    if "text/event-stream" not in response.headers.get("content-type", ""):
        yield json.loads(await response.aread())
        return
    async for line in response.aiter_lines():
        if line.startswith("data:"):
            yield json.loads(line[5:])


async def take_turn(
    kitchen: Kitchen,
    think: float,
    greeted: set[str],
    soothed: set[str],
    show: Callable[[str], None] = print,
) -> None:
    async def act(name: str, **arguments: Any) -> str:
        await asyncio.sleep(think)
        try:
            text = await kitchen.tool(name, **arguments)
        except ToolFailed as exc:
            text = f"refused: {exc}"
        shown = "" if name == "look" else f" -> {text}"
        show(f"  {name}({', '.join(f'{k}={v!r}' for k, v in arguments.items())}){shown}")
        return text

    view = json.loads(await act("look"))
    stations, customers = view["stations"], view["customers"]
    station_kind = {dish["dish"]: dish["station"] for dish in view["menu"]}

    for station in stations:
        if station["state"] == "burnt":
            await act("toss", station=station["id"])
            station["state"], station["dish"] = "empty", None

    # Serve whoever has waited longest first.
    customers.sort(key=lambda c: c["patience_s"])
    waiting = []
    for customer in customers:
        ready = next(
            (s for s in stations if s["state"] == "ready" and s["dish"] == customer["order"]), None
        )
        if ready:
            await act("serve", customer_id=customer["id"])
            ready["state"], ready["dish"] = "empty", None
        else:
            waiting.append(customer)

    # Start a dish for everyone who has nothing on the way.
    on_the_way = [s["dish"] for s in stations if s["state"] == "cooking"]
    for customer in waiting:
        if customer["order"] in on_the_way:
            on_the_way.remove(customer["order"])
            continue
        kind = station_kind[customer["order"]]
        free = next((s for s in stations if s["kind"] == kind and s["state"] == "empty"), None)
        if free:
            await act("cook", dish=customer["order"])
            free["state"], free["dish"] = "cooking", customer["order"]

    for customer in waiting:
        words = None
        if customer["id"] not in greeted:
            greeted.add(customer["id"])
            words = random.choice(GREETINGS)
        elif customer["mood"] == "grumbly" and customer["id"] not in soothed:
            soothed.add(customer["id"])
            words = random.choice(SOOTHERS)
        if words:
            text = words.format(name=customer["name"], dish=customer["dish"])
            await act("say", text=text, customer_id=customer["id"])
            break


async def run_cook(
    url: str,
    shift: float | None,
    think: float,
    use_poll: bool,
    show: Callable[[str], None] = print,
) -> None:
    """Cook for a shift. show is given each line of what the cook does."""
    kitchen = Kitchen(url)
    await kitchen.discover()
    wakes: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    listen = kitchen.poll if use_poll else kitchen.stream
    listeners = [asyncio.create_task(listen(name, wakes)) for name in EVENT_TYPES]
    greeted: set[str] = set()
    soothed: set[str] = set()
    show(f"Cooking at {url} by {'poll' if use_poll else 'push'}. Ctrl-C to hang up the apron.")
    try:
        async with asyncio.timeout(shift):
            while True:
                events = [await wakes.get()]
                while not wakes.empty():
                    events.append(wakes.get_nowait())
                for event in events:
                    what = event["data"].get("kind") or event["data"].get("state")
                    show(f"woken by {event['name']} {event['eventId']} ({what})")
                try:
                    await take_turn(kitchen, think, greeted, soothed, show)
                except (httpx.HTTPError, RuntimeError) as exc:
                    # The server may be restarting. The next event after the streams reconnect
                    # starts a new turn.
                    show(f"  turn cut short ({exc!r})")
    except TimeoutError:
        show("Shift over.")
    finally:
        for task in listeners:
            task.cancel()
        await asyncio.gather(*listeners, return_exceptions=True)
        await kitchen.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="A scripted stand-in cook for the test kitchen")
    parser.add_argument(
        "url", help="a room's MCP endpoint, such as http://127.0.0.1:7860/r/my-kitchen/mcp"
    )
    parser.add_argument("--shift", type=float, help="seconds to cook for (default: until Ctrl-C)")
    parser.add_argument("--think", type=float, default=1.0, help="seconds before each tool call")
    parser.add_argument("--poll", action="store_true", help="use events/poll, not push streams")
    args = parser.parse_args()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run_cook(args.url, args.shift, args.think, args.poll))


if __name__ == "__main__":
    main()
