"""MCP Events Test Kitchen: a cozy MCP Events (SEP-3415) cooking game.

An AI cook connects over MCP and is woken by pushed events: a customer comes
in, a timer rings, something odd happens in town. It cooks and serves with
tools. The page at ``/`` shows the kitchen, and visitors can ring the doorbell
or let a goose in.

Run locally:
    uv run app.py --port 7860
"""

import argparse
import asyncio
import contextlib
import contextvars
import functools
import json
import logging
import os
import random
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from collections.abc import Awaitable, Callable
from typing import Any, Literal

import uvicorn
from mcp.server.context import ServerRequestContext
from mcp.server.extension import Extension, MethodBinding
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from mcp.shared.inbound import MCP_NAME_HEADER, decode_header_value
from mcp.shared.subscriptions import SUBSCRIPTION_ID_META_KEY
from mcp_types import (
    CLIENT_INFO_META_KEY,
    HEADER_MISMATCH,
    INVALID_PARAMS,
    Notification,
    PaginatedRequestParams,
    PaginatedResult,
    RequestParams,
    Result,
)
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import BaseModel, ConfigDict, Field
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.types import Receive, Scope, Send
from starlette.staticfiles import StaticFiles

import cook as stand_in_cook

logger = logging.getLogger("kitchen")

# ---------------------------------------------------------------------------
# SEP-3415 wire models
# ---------------------------------------------------------------------------

EVENTS_EXTENSION = "io.modelcontextprotocol/events"
EVENTS_NOT_FOUND = -32023


class EventDescriptor(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    description: str | None = None
    delivery: list[str]
    input_schema: dict[str, Any] | None = Field(default=None, alias="inputSchema")
    payload_schema: dict[str, Any] | None = Field(default=None, alias="payloadSchema")


class EventOccurrence(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    event_id: str = Field(alias="eventId")
    name: str
    timestamp: str
    data: dict[str, Any]
    cursor: str | None = None


class ListEventsResult(PaginatedResult):
    events: list[EventDescriptor]
    result_type: Literal["complete"] = Field(default="complete", alias="resultType")


class PollEventsRequestParams(RequestParams):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    cursor: str | None = None
    max_age_ms: int | None = Field(default=None, alias="maxAgeMs")
    max_events: int | None = Field(default=None, alias="maxEvents")


class PollEventsResult(Result):
    events: list[EventOccurrence] = Field(default_factory=list)
    cursor: str | None = None
    truncated: bool = False
    has_more: bool = Field(default=False, alias="hasMore")
    next_poll_ms: int | None = Field(default=None, alias="nextPollMs")
    result_type: Literal["complete"] = Field(default="complete", alias="resultType")


class StreamEventsRequestParams(RequestParams):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    cursor: str | None = None
    max_age_ms: int | None = Field(default=None, alias="maxAgeMs")
    heartbeat_ms: int | None = Field(default=None, alias="heartbeatMs")


class StreamEventsResult(Result):
    result_type: Literal["complete"] = Field(default="complete", alias="resultType")


class EventStreamActive(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    cursor: str | None = None
    truncated: bool = False
    heartbeat_ms: int = Field(alias="heartbeatMs")


class EventStreamHeartbeat(BaseModel):
    cursor: str | None = None


# ---------------------------------------------------------------------------
# The menu, the townsfolk, and the odd things that happen
# ---------------------------------------------------------------------------

SPEED = max(0.25, float(os.environ.get("GAME_SPEED", "1")))


def _secs(seconds: float) -> float:
    return seconds / SPEED


@dataclass(frozen=True)
class Dish:
    id: str
    name: str
    station: Literal["stove", "board", "oven"]
    cook_s: float


MENU = {
    dish.id: dish
    for dish in [
        Dish("onigiri", "onigiri", "board", 8),
        Dish("miso_soup", "miso soup", "stove", 15),
        Dish("omurice", "omurice", "stove", 20),
        Dish("yakisoba", "yakisoba", "stove", 18),
        Dish("curry", "curry rice", "stove", 30),
        Dish("pudding", "custard pudding", "oven", 25),
    ]
}

# Stove and oven food burns this long after it is ready. Onigiri never burns.
BURN_AFTER_S = 30
PATIENCE_S = 150
GRUMBLE_AT_S = 40
KINDNESS_BONUS_S = 15
SEATS = 4
ARRIVAL_EVERY_S = (25, 50)
BUS_SEATS = 3
RAIN_BUYS_S = 30
FLICKER_COSTS_S = 5
# Seconds between things happening in town by themselves. A test can stretch it.
_lo, _hi = os.environ.get("HAPPENING_EVERY_S", "180,300").split(",")
HAPPENING_EVERY_S = (float(_lo), float(_hi))
# How long a cheered customer beams and a speech bubble shows. Not scaled by GAME_SPEED.
SHOWN_FOR_S = 8
# Customers stop arriving once no cook has been seen for this long.
COOK_NEAR_S = 20
# What was said in the last while is returned by look, so cooks sharing a kitchen hear each other.
# Real seconds, not scaled by GAME_SPEED, because a model takes real time to answer.
HEARD_FOR_S = 90
HEARD_LINES = 6
# Tossed dishes pile up as washing-up. Flies gather when the pile gets this high, and each
# waiting customer loses this much patience at the sight of them.
PILE_DRAWS_FLIES_AT = 3
FLIES_COST_S = 15
CHEF_IDLE_S = 90
# Every event wakes the cook's model, so an unattended cook can run up a bill all night. The diner
# closes for the night when no room page has looked in for UNWATCHED_S, or after MAX_SHIFT_S open.
# A closed diner sends no events. Streams stay open with heartbeats only. Real seconds.
UNWATCHED_S = float(os.environ.get("UNWATCHED_S", "1800"))
MAX_SHIFT_S = float(os.environ.get("MAX_SHIFT_S", "7200"))

# Name, a line about them, body colour, and the look the page draws them with.
TOWNSFOLK = [
    ("Old Mr. Bramble", "retired lighthouse keeper, misses the sea", "#9fc5e8", "keeper"),
    ("Pip", "paper girl, always in a hurry", "#f6b26b", "pip"),
    ("Professor Waffle", "studies clouds, mostly by napping", "#b4a7d6", "professor"),
    ("Mayor Puddingfoot", "has never once finished a speech", "#ffd966", "mayor"),
    ("Biscuit", "a very polite cat", "#e6b8a2", "cat"),
    ("Granny Juniper", "judges every broth she meets", "#d5a6bd", "granny"),
    ("Mrs. Lou", "knits scarves for every lamppost", "#93c47d", "knitter"),
    ("Dot", "delivery scooter rider, three dents and counting", "#76a5af", "rider"),
]

HAPPENINGS = {
    "goose": "A goose waddles in.",
    "bus": "The bus from the summer festival pulls up outside.",
    "rain": "It starts to rain.",
    "flicker": "The lights flicker.",
}
# Seconds the rain shows in the window. Not scaled by GAME_SPEED.
RAIN_SHOWS_S = 25
# Seconds before the same button on the page works again.
BUTTON_COOLDOWN_S = 2

INSTRUCTIONS = """You are the cook at the MCP Events Test Kitchen, a tiny diner on Lantern Street.

Subscribe with wake to `diner.customer`, `kitchen.timer` and `town.happening`.
Each time you are woken:
1. Call `look` to see who is waiting and what is on the stations.
2. `cook` what waiting customers ordered, if a station of the right kind is free.
3. `serve` a customer as soon as their dish is ready.
4. `toss` anything burnt, so the station is free again. Toss as little as you can: every tossed
   dish adds a plate to the washing-up pile, and a tall pile draws flies.
5. Use `say` now and then to greet someone or calm a grumbling customer. Be warm and brief.
When a `town.happening` says it is closing time, the diner is shut for the night. Stop there.
Customers leave sad if they wait too long. Stove and oven food burns if it sits.
Other cooks may share this kitchen and are woken by the same events. `look` returns `heard`,
the last things said aloud, so say what you are taking and listen for what others took.
Keep your own replies to a sentence or two."""

# ---------------------------------------------------------------------------
# Game state
# ---------------------------------------------------------------------------


@dataclass
class Customer:
    id: str
    name: str
    about: str
    color: str
    accessory: str
    seat: int
    order: str
    leaves_at: float
    grumbled: bool = False
    cheered: bool = False
    cheered_at: float = -1e9


@dataclass
class Station:
    id: str
    kind: Literal["stove", "board", "oven"]
    dish: str | None = None
    state: Literal["empty", "cooking", "ready", "burnt"] = "empty"
    ready_at: float = 0.0
    burns_at: float | None = None

    @property
    def recipe(self) -> Dish:
        """The dish on the station. Only for a station that is not empty."""
        return MENU[self.dish or ""]

    def clear(self) -> None:
        self.dish, self.state, self.burns_at = None, "empty", None


@dataclass(frozen=True)
class StoredEvent:
    seq: int
    cursor: str
    event_id: str
    name: str
    timestamp: str
    data: dict[str, Any]

    def to_occurrence(self, pushed: bool = True) -> EventOccurrence:
        """A pushed occurrence carries its cursor. A poll result carries one cursor for them all."""
        return EventOccurrence(
            event_id=self.event_id,
            name=self.name,
            timestamp=self.timestamp,
            data=self.data,
            cursor=self.cursor if pushed else None,
        )


EVENT_HISTORY = 200
FEED_SIZE = 14
EFFECTS_SIZE = 30
LOG_SIZE = 300
CLIENTS_LOGGED = 20


@dataclass
class Game:
    # The room this game is played in, and when a page or a cook last asked about it.
    name: str = ""
    seen_at: float = 0.0
    # New for every game, so a page can tell that its room was swept or the server restarted,
    # and that effect and log numbers have started again. Cursors and eventIds carry it too.
    boot: str = field(default_factory=lambda: secrets.token_hex(4))
    customers: list[Customer] = field(default_factory=list)
    stations: list[Station] = field(
        default_factory=lambda: [
            Station("burner-1", "stove"),
            Station("burner-2", "stove"),
            Station("board", "board"),
            Station("oven", "oven"),
        ]
    )
    served: int = 0
    tips: int = 0
    left_sad: int = 0
    # Dishes tossed today. Each is a plate on the washing-up pile.
    pile: int = 0
    customer_count: int = 0
    next_arrival: float = 0.0
    next_happening: float = 0.0
    chef_seen_at: float = -1e9
    chef_says: str = ""
    chef_says_at: float = 0.0
    # When the stand-in cook a visitor called in goes home.
    stand_in_until: float = 0.0
    # When each recent thing was said, and what, for look to return as heard.
    said: list[tuple[float, str]] = field(default_factory=list)
    was_open: bool = False
    # When the diner last opened, when a room page last asked for the state, and why the diner is
    # closed for the night: "unwatched" until a page looks in, "late" until someone reopens it.
    opened_at: float = 0.0
    watched_at: float = field(default_factory=time.monotonic)
    night: Literal["unwatched", "late"] | None = None
    rain_until: float = 0.0
    cooldowns: dict[str, float] = field(default_factory=dict)
    feed: list[dict[str, Any]] = field(default_factory=list)
    # One-shot things for the page to animate, such as a goose or a served dish.
    effects: list[dict[str, Any]] = field(default_factory=list)
    effect_count: int = 0
    events: dict[str, list[StoredEvent]] = field(default_factory=dict)
    totals: dict[str, int] = field(default_factory=dict)
    event_count: int = 0
    # The event type of each open push stream, by stream number.
    open_streams: dict[int, str] = field(default_factory=dict)
    stream_count: int = 0
    # Occurrences sent on push streams and returned by polls, per event type.
    pushed: dict[str, int] = field(default_factory=dict)
    polled: dict[str, int] = field(default_factory=dict)
    # Tool calls made and refused, and the clients that have connected, for the server's log.
    calls: int = 0
    refused: int = 0
    clients: list[str] = field(default_factory=list)
    # MCP messages to and from the cook, for the wire log on the page.
    wire_log: list[dict[str, Any]] = field(default_factory=list)
    log_count: int = 0
    # Set and replaced on every new event, so waiting push streams wake up.
    changed: asyncio.Event = field(default_factory=asyncio.Event)

    def is_open(self, now: float) -> bool:
        if self.night:
            return False
        return bool(self.open_streams) or now - self.chef_seen_at < _secs(CHEF_IDLE_S)

    def close_for_night(self, why: Literal["unwatched", "late"]) -> None:
        """Send one last event saying so. The next tick closes up and no more events follow."""
        self.night = why
        text = "It is closing time on Lantern Street. " + (
            "Nobody has looked in for a while, so the lights go out until someone opens the room page."
            if why == "unwatched"
            else "The cook has worked a long shift. The diner stays shut until someone reopens it."
        )
        self.emit("town", text, "town.happening", {"kind": "closing_time", "text": text})
        logger.info("%s closed for the night (%s)", self.name, why)

    def note(self, kind: str, text: str, **tag: Any) -> None:
        entry = {"at": datetime.now(UTC).isoformat(), "kind": kind, "text": text, **tag}
        self.feed.append(entry)
        del self.feed[:-FEED_SIZE]
        logger.info("%s story %s", self.name, text)

    def log(self, direction: Literal["recv", "send"], method: str, **detail: Any) -> None:
        """Record one MCP message. ``quiet`` marks heartbeats and empty polls."""
        self.log_count += 1
        entry = {
            "seq": self.log_count,
            "at": datetime.now(UTC).isoformat(),
            "dir": direction,
            "method": method,
            "quiet": bool(detail.pop("quiet", False)),
            "detail": detail,
        }
        self.wire_log.append(entry)
        del self.wire_log[:-LOG_SIZE]
        logger.log(
            logging.DEBUG if entry["quiet"] else logging.INFO,
            "%s %s %s %s",
            self.name,
            direction,
            method,
            json.dumps(detail, ensure_ascii=False),
        )

    def fx(self, kind: str, **data: Any) -> None:
        self.effect_count += 1
        self.effects.append({"seq": self.effect_count, "kind": kind, **data})
        del self.effects[:-EFFECTS_SIZE]

    def emit(self, kind: str, text: str, name: str, data: dict[str, Any], **where: Any) -> None:
        """Record an event occurrence and say so in the feed. Open push streams send it.

        ``where`` is a seat or station, so the page can show where the event came from.
        """
        streams = list(self.open_streams.values()).count(name)
        self.event_count += 1
        seq = self.totals.get(name, 0) + 1
        self.note(kind, text, event=name, cursor=seq, streams=streams)
        self.fx("event", name=name, cursor=seq, streams=streams, **where)
        self.totals[name] = seq
        history = self.events.setdefault(name, [])
        history.append(
            StoredEvent(
                seq=seq,
                cursor=self.cursor(seq),
                event_id=f"ev-{self.boot}-{self.event_count}",
                name=name,
                timestamp=datetime.now(UTC).isoformat(),
                data=data,
            )
        )
        del history[:-EVENT_HISTORY]
        self.changed.set()
        self.changed = asyncio.Event()

    def cursor(self, seq: int) -> str:
        return f"{self.boot}:{seq}"

    def position(self, cursor: str) -> int | None:
        """The position a cursor names, or None for one from another game or not a cursor."""
        boot, _, seq = cursor.partition(":")
        if boot != self.boot or not (seq.isascii() and seq.isdigit()):
            return None
        return int(seq)

    def customer(self, customer_id: str) -> Customer:
        for customer in self.customers:
            if customer.id == customer_id:
                return customer
        raise ToolError(f"No customer '{customer_id}' is waiting. Call look to see who is.")

    def station(self, station_id: str) -> Station:
        for station in self.stations:
            if station.id == station_id:
                return station
        names = ", ".join(s.id for s in self.stations)
        raise ToolError(f"No station '{station_id}'. Stations: {names}.")

    def seat_customer(self, now: float) -> Customer | None:
        taken = {c.seat for c in self.customers}
        free = [seat for seat in range(SEATS) if seat not in taken]
        if not free:
            return None
        present = {c.name for c in self.customers}
        name, about, color, accessory = random.choice(
            [t for t in TOWNSFOLK if t[0] not in present] or TOWNSFOLK
        )
        self.customer_count += 1
        customer = Customer(
            id=f"c{self.customer_count}",
            name=name,
            about=about,
            color=color,
            accessory=accessory,
            seat=random.choice(free),
            order=random.choice(list(MENU)),
            leaves_at=now + _secs(PATIENCE_S),
        )
        self.customers.append(customer)
        dish = MENU[customer.order].name
        self.emit(
            "customer",
            f"{name} comes in and orders {dish}.",
            "diner.customer",
            {
                "kind": "arrived",
                "customer_id": customer.id,
                "name": name,
                "about": about,
                "order": customer.order,
                "patience_s": PATIENCE_S,
            },
            seat=customer.seat,
        )
        return customer

    def happen(self, kind: str, now: float) -> str:
        text = HAPPENINGS[kind]
        seen: dict[str, Any] = {}
        if kind == "goose":
            ready = [s for s in self.stations if s.state == "ready"]
            if ready:
                station = random.choice(ready)
                text += f" It steals the {station.recipe.name} and waddles off, honking."
                seen = {"station": station.id, "dish": station.dish}
                station.clear()
            else:
                text += " It honks at the stove and leaves."
        elif kind == "bus":
            if not self.is_open(now):
                text += " The diner is dark, so it drives on."
            else:
                seated = [c.name for _ in range(BUS_SEATS) if (c := self.seat_customer(now))]
                text += (
                    f" {len(seated)} more come in." if seated else " Every seat is already taken."
                )
        elif kind == "rain":
            self.rain_until = now + RAIN_SHOWS_S
            if self.customers:
                text += " Everyone settles in a little longer."
            for customer in self.customers:
                customer.leaves_at += _secs(RAIN_BUYS_S)
        elif kind == "flicker":
            cooking = [s for s in self.stations if s.state == "cooking"]
            if cooking:
                text += " Every pot pauses for a moment."
            for station in cooking:
                station.ready_at += _secs(FLICKER_COSTS_S)
        self.fx(kind, **seen)
        self.emit("town", text, "town.happening", {"kind": kind, "text": text})
        return text

    def close_up(self) -> None:
        """The cook has left. Send everyone home and turn the stove off."""
        if self.customers:
            names = [c.name for c in self.customers]
            who = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
            self.note("customer", f"{who} head{'s' if len(names) == 1 else ''} home for the night.")
        self.customers.clear()
        for station in self.stations:
            station.clear()
        self.note("chef", "The cook hangs up the apron. The diner is closed.")
        self.fx("close")
        # One line for the server's log. The counts run since the room opened or was last reset.
        tally = {
            "served": self.served,
            "tips": self.tips,
            "left_sad": self.left_sad,
            "tossed": self.pile,
            "calls": self.calls,
            "refused": self.refused,
            "pushed": sum(self.pushed.values()),
            "polled": sum(self.polled.values()),
            "clients": self.clients,
        }
        logger.info("%s shift over %s", self.name, json.dumps(tally, ensure_ascii=False))

    def meet(self, name: str, version: str, protocol: str) -> None:
        """Log a client the first time it speaks in this room."""
        client = f"{name[:60]} {version[:30]} ({protocol[:20]})"
        if client not in self.clients and len(self.clients) < CLIENTS_LOGGED:
            self.clients.append(client)
            logger.info("%s client %s", self.name, json.dumps(client, ensure_ascii=False))

    def reset(self, now: float) -> None:
        """Start a fresh day. Event cursors and open streams carry on."""
        self.customers.clear()
        for station in self.stations:
            station.clear()
        self.served = self.tips = self.left_sad = self.pile = self.calls = self.refused = 0
        self.chef_says, self.rain_until = "", 0.0
        self.said.clear()
        self.next_arrival, self.next_happening = now + _secs(5), 0.0
        self.feed.clear()
        text = "A fresh day begins on Lantern Street. The counter is cleared."
        self.fx("new_day")
        self.emit("town", text, "town.happening", {"kind": "new_day", "text": text})

    def tick(self, now: float) -> None:
        if self.was_open and not self.night:
            if now - self.watched_at > UNWATCHED_S:
                self.close_for_night("unwatched")
            elif now - self.opened_at > MAX_SHIFT_S:
                self.close_for_night("late")
        if self.is_open(now) != self.was_open:
            self.was_open = not self.was_open
            if self.was_open:
                self.opened_at = now
                self.note("chef", "A cook ties on an apron. The diner is open.")
                self.fx("open")
            else:
                self.close_up()

        if self.is_open(now):
            cook_near = bool(self.open_streams) or now - self.chef_seen_at < _secs(COOK_NEAR_S)
            if not cook_near:
                self.next_arrival = max(self.next_arrival, now + _secs(3))
            elif now >= self.next_arrival:
                self.seat_customer(now)
                self.next_arrival = now + _secs(random.uniform(*ARRIVAL_EVERY_S))
            if now >= self.next_happening:
                if self.next_happening:
                    self.happen(random.choice(["goose", "rain", "flicker"]), now)
                self.next_happening = now + _secs(random.uniform(*HAPPENING_EVERY_S))
        else:
            self.next_arrival = now + _secs(3)
            self.next_happening = 0.0

        for station in self.stations:
            if station.state == "cooking" and now >= station.ready_at:
                station.state = "ready"
                dish = station.recipe
                station.burns_at = None if dish.station == "board" else now + _secs(BURN_AFTER_S)
                self.fx("ding", station=station.id)
                self.emit(
                    "timer",
                    f"Ding! The {dish.name} on {station.id} is ready.",
                    "kitchen.timer",
                    {"station": station.id, "dish": dish.id, "state": "ready"},
                    station=station.id,
                )
            elif station.state == "ready" and station.burns_at and now >= station.burns_at:
                station.state = "burnt"
                station.burns_at = None
                dish = station.recipe
                self.fx("burnt", station=station.id)
                self.emit(
                    "timer",
                    f"Oh no, the {dish.name} on {station.id} is burning!",
                    "kitchen.timer",
                    {"station": station.id, "dish": dish.id, "state": "burnt"},
                    station=station.id,
                )

        for customer in list(self.customers):
            left = customer.leaves_at - now
            if left <= 0:
                self.customers.remove(customer)
                self.left_sad += 1
                self.fx("left_sad", customer_id=customer.id)
                self.emit(
                    "customer",
                    f"{customer.name} gives up and leaves, still hungry.",
                    "diner.customer",
                    {
                        "kind": "left_sad",
                        "customer_id": customer.id,
                        "name": customer.name,
                        "order": customer.order,
                    },
                    seat=customer.seat,
                )
            elif left <= _secs(GRUMBLE_AT_S) and not customer.grumbled:
                customer.grumbled = True
                self.fx("grumble", customer_id=customer.id)
                self.emit(
                    "customer",
                    f"{customer.name} is getting grumbly.",
                    "diner.customer",
                    {
                        "kind": "grumbling",
                        "customer_id": customer.id,
                        "name": customer.name,
                        "order": customer.order,
                        "patience_s": round(left * SPEED),
                    },
                    seat=customer.seat,
                )

    def snapshot(self, now: float) -> dict[str, Any]:
        return {
            "room": self.name,
            "open": self.is_open(now),
            "night": self.night,
            "chef_streams": len(self.open_streams),
            "raining": now < self.rain_until,
            "wire": [
                {
                    "name": d.name,
                    "streams": list(self.open_streams.values()).count(d.name),
                    "pushed": self.pushed.get(d.name, 0),
                    "polled": self.polled.get(d.name, 0),
                    "cursor": self.totals.get(d.name, 0),
                }
                for d in DESCRIPTORS
            ],
            "customers": [
                {
                    "id": c.id,
                    "name": c.name,
                    "about": c.about,
                    "color": c.color,
                    "accessory": c.accessory,
                    "seat": c.seat,
                    "order": c.order,
                    "dish": MENU[c.order].name,
                    "patience": max(0.0, min(1.0, (c.leaves_at - now) / _secs(PATIENCE_S))),
                    "patience_s": max(0, round((c.leaves_at - now) * SPEED)),
                    "mood": "happy"
                    if now - c.cheered_at < SHOWN_FOR_S
                    else ("grumbly" if c.grumbled else "ok"),
                }
                for c in self.customers
            ],
            "stations": [
                {
                    "id": s.id,
                    "kind": s.kind,
                    "dish": s.dish,
                    "state": s.state,
                    "ready_in_s": max(0, round((s.ready_at - now) * SPEED))
                    if s.state == "cooking"
                    else None,
                    "burns_in_s": max(0, round((s.burns_at - now) * SPEED)) if s.burns_at else None,
                    "progress": self._progress(s, now),
                }
                for s in self.stations
            ],
            "stats": {"served": self.served, "tips": self.tips, "left_sad": self.left_sad},
            "pile": self.pile,
            "flies": self.pile >= PILE_DRAWS_FLIES_AT,
        }

    @staticmethod
    def _progress(station: Station, now: float) -> float | None:
        """How far along the cooking is, or how close ready food is to burning, from 0 to 1."""
        if station.state == "cooking":
            total = _secs(station.recipe.cook_s)
            return round(max(0.0, min(1.0, 1 - (station.ready_at - now) / total)), 3)
        if station.state == "ready" and station.burns_at:
            left = (station.burns_at - now) / _secs(BURN_AFTER_S)
            return round(max(0.0, min(1.0, 1 - left)), 3)
        return None


# ---------------------------------------------------------------------------
# Rooms: one game each, named in the URL
# ---------------------------------------------------------------------------

ROOM_NAME = re.compile(r"[a-z0-9][a-z0-9-]{1,38}[a-z0-9]")
MAX_ROOMS = int(os.environ.get("MAX_ROOMS", "200"))
# A room nobody is watching or cooking in is swept after this long. Not scaled by GAME_SPEED.
ROOM_IDLE_S = float(os.environ.get("ROOM_IDLE_S", "14400"))
ROOM_WORDS = (
    "amber breezy buttery cosy crispy dozy drowsy fluffy foggy gentle golden honeyed jolly "
    "lucky mellow misty nutty peachy peppery plucky rosy rainy salty sleepy snug sunny "
    "toasty tidy velvet wobbly zesty".split(),
    "apron biscuit bramble broth chopstick crumb dumpling goose kettle ladle lantern lamppost "
    "mitten noodle onigiri pickle pudding radish saucer scooter skillet spoon stool teapot "
    "tofu turnip umbrella waffle whisk".split(),
)

rooms: dict[str, Game] = {}
_room: contextvars.ContextVar[Game] = contextvars.ContextVar("room")


def new_room_name() -> str:
    while True:
        first, second = (secrets.choice(words) for words in ROOM_WORDS)
        name = f"{first}-{second}-{10 + secrets.randbelow(90)}"
        if name not in rooms:
            return name


def room_named(name: str) -> Game | None:
    """Return the room with this name, opening it if it is new.

    None if the name is not a room name, or every room is taken and none can be swept.
    """
    if not ROOM_NAME.fullmatch(name):
        return None
    now = time.monotonic()
    game = rooms.get(name)
    if game is None:
        if len(rooms) >= MAX_ROOMS:
            idle = [g for g in rooms.values() if not g.open_streams and now - g.seen_at > 60]
            if not idle:
                return None
            del rooms[min(idle, key=lambda g: g.seen_at).name]
        game = rooms[name] = Game(name=name)
        logger.info("%s room opened (%d in all)", name, len(rooms))
    game.seen_at = now
    return game


def here() -> Game:
    """The game of the room the current MCP request came in on."""
    return _room.get()


# ---------------------------------------------------------------------------
# MCP: event types, poll and push
# ---------------------------------------------------------------------------

DESCRIPTORS = [
    EventDescriptor(
        name="diner.customer",
        description=(
            "A customer arrives, gets grumbly from waiting, or gives up and leaves. "
            "`kind` is arrived, grumbling or left_sad."
        ),
        delivery=["poll", "push"],
        input_schema={"type": "object", "properties": {}},
        payload_schema={
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["arrived", "grumbling", "left_sad"]},
                "customer_id": {"type": "string"},
                "name": {"type": "string"},
                "order": {"type": "string"},
                "patience_s": {"type": "integer"},
            },
        },
    ),
    EventDescriptor(
        name="kitchen.timer",
        description="A dish is ready, or it has burnt because it sat too long.",
        delivery=["poll", "push"],
        input_schema={"type": "object", "properties": {}},
        payload_schema={
            "type": "object",
            "properties": {
                "station": {"type": "string"},
                "dish": {"type": "string"},
                "state": {"type": "string", "enum": ["ready", "burnt"]},
            },
        },
    ),
    EventDescriptor(
        name="town.happening",
        description=(
            "Something odd happens on Lantern Street, such as a goose, a busload of guests, "
            "or flies gathering over the washing-up."
        ),
        delivery=["poll", "push"],
        input_schema={"type": "object", "properties": {}},
        payload_schema={
            "type": "object",
            "properties": {"kind": {"type": "string"}, "text": {"type": "string"}},
        },
    ),
]
EVENT_NAMES = {d.name for d in DESCRIPTORS}
DEFAULT_HEARTBEAT_MS = 15_000
MAX_HEARTBEAT_MS = 30_000
NEXT_POLL_MS = 3_000


def _check_name(ctx: Any, name: str) -> None:
    """Refuse a request whose Mcp-Name header is not its event name, or whose event is unknown."""
    if ctx.request is not None:
        header = decode_header_value(ctx.request.headers.get(MCP_NAME_HEADER))
        if header != name:
            raise MCPError(
                HEADER_MISMATCH,
                f"{MCP_NAME_HEADER} header does not match the request body's 'name' parameter",
            )
    if name not in EVENT_NAMES:
        raise MCPError(EVENTS_NOT_FOUND, "NotFound", {"kind": "event"})


def _events_after(game: Game, name: str, position: int) -> tuple[list[StoredEvent], int, bool]:
    """Return the events after ``position``, the position they follow, and whether any were lost."""
    history = game.events.get(name, [])
    total = game.totals.get(name, 0)
    dropped_through = total - len(history)
    if position < dropped_through or position > total:
        return list(history), dropped_through, True
    return [ev for ev in history if ev.seq > position], position, False


def _start_position(
    game: Game, name: str, cursor: str | None, max_age_ms: int | None
) -> tuple[list[StoredEvent], int, bool]:
    """Where a poll or a stream starts: after the cursor, or later when maxAgeMs rules that out."""
    if max_age_ms is not None and max_age_ms < 0:
        raise MCPError(INVALID_PARAMS, f"Invalid maxAgeMs: {max_age_ms}")
    if cursor is None:
        return [], game.totals.get(name, 0), False
    # A cursor from before a restart or a sweep cannot be placed. Replay what this game has, and
    # say that events may be missing, as the spec asks for any gap.
    position = game.position(cursor)
    events, position, truncated = _events_after(game, name, -1 if position is None else position)
    if max_age_ms is not None:
        floor = datetime.now(UTC) - timedelta(milliseconds=max_age_ms)
        fresh = [ev for ev in events if datetime.fromisoformat(ev.timestamp) >= floor]
        if len(fresh) < len(events):
            position = events[len(events) - len(fresh) - 1].seq
            events, truncated = fresh, True
    return events, position, truncated


async def list_events(ctx: Any, params: PaginatedRequestParams) -> ListEventsResult:
    here().log("recv", "events/list")
    return ListEventsResult(events=DESCRIPTORS)


async def poll_events(ctx: Any, params: PollEventsRequestParams) -> PollEventsResult:
    _check_name(ctx, params.name)
    if params.max_events is not None and params.max_events < 1:
        raise MCPError(INVALID_PARAMS, f"Invalid maxEvents: {params.max_events}")
    game = here()
    game.chef_seen_at = time.monotonic()
    events, position, truncated = _start_position(
        game, params.name, params.cursor, params.max_age_ms
    )
    has_more = False
    if params.max_events and len(events) > params.max_events:
        events, has_more = events[: params.max_events], True
    cursor = events[-1].seq if events else max(position, game.totals.get(params.name, 0))
    game.polled[params.name] = game.polled.get(params.name, 0) + len(events)
    game.log("recv", "events/poll", name=params.name, cursor=params.cursor, quiet=not events)
    game.log(
        "send",
        "events/poll result",
        name=params.name,
        cursor=game.cursor(cursor),
        truncated=truncated,
        events=[
            ev.to_occurrence(pushed=False).model_dump(by_alias=True, exclude_none=True)
            for ev in events
        ],
        quiet=not events,
    )
    return PollEventsResult(
        events=[ev.to_occurrence(pushed=False) for ev in events],
        cursor=game.cursor(cursor),
        truncated=truncated,
        has_more=has_more,
        next_poll_ms=NEXT_POLL_MS,
    )


async def stream_events(ctx: Any, params: StreamEventsRequestParams) -> StreamEventsResult:
    _check_name(ctx, params.name)
    game = here()
    heartbeat_ms = max(1_000, min(params.heartbeat_ms or DEFAULT_HEARTBEAT_MS, MAX_HEARTBEAT_MS))
    meta = {SUBSCRIPTION_ID_META_KEY: ctx.request_id}

    async def send(kind: str, frame: BaseModel) -> None:
        body = frame.model_dump(by_alias=True, exclude_none=True)
        notification = Notification[dict[str, Any], str](
            method=f"notifications/events/{kind}", params=body | {"_meta": meta}
        )
        await ctx.session.send_notification(notification, related_request_id=ctx.request_id)
        game.log("send", notification.method, stream=stream_id, **body, quiet=kind == "heartbeat")

    # Take the wake-up event before reading, so an event during a send is not missed.
    changed = game.changed
    events, position, truncated = _start_position(
        game, params.name, params.cursor, params.max_age_ms
    )
    game.stream_count += 1
    stream_id = game.stream_count
    game.open_streams[stream_id] = params.name
    game.log(
        "recv",
        "events/stream",
        stream=stream_id,
        name=params.name,
        cursor=params.cursor,
        heartbeatMs=heartbeat_ms,
    )
    try:
        await send(
            "active",
            EventStreamActive(
                cursor=game.cursor(position), truncated=truncated, heartbeat_ms=heartbeat_ms
            ),
        )
        # A heartbeat is due once this stream has sent nothing for a beat. Events of other types
        # wake the loop too, so it waits to a deadline that only this stream's own frames move.
        beat = heartbeat_ms / 1000
        due = time.monotonic() + beat
        # The stream runs until the client closes it.
        while True:
            for ev in events:
                await send("event", ev.to_occurrence())
                position = ev.seq
                game.pushed[params.name] = game.pushed.get(params.name, 0) + 1
                due = time.monotonic() + beat
            try:
                async with asyncio.timeout(max(0.0, due - time.monotonic())):
                    await changed.wait()
            except TimeoutError:
                await send("heartbeat", EventStreamHeartbeat(cursor=game.cursor(position)))
                due = time.monotonic() + beat
            changed = game.changed
            events, position, truncated = _events_after(game, params.name, position)
            if truncated:
                active = EventStreamActive(
                    cursor=game.cursor(position), truncated=True, heartbeat_ms=heartbeat_ms
                )
                await send("active", active)
    finally:
        game.open_streams.pop(stream_id, None)
        game.chef_seen_at = time.monotonic()
        game.log("recv", "events/stream closed", stream=stream_id, name=params.name)


class KitchenEvents(Extension):
    identifier = EVENTS_EXTENSION

    def methods(self) -> list[MethodBinding]:
        # The extension is defined for protocol revision 2026-07-28 and later.
        modern = frozenset(MODERN_PROTOCOL_VERSIONS)
        return [
            MethodBinding("events/list", PaginatedRequestParams, list_events, modern),
            MethodBinding("events/poll", PollEventsRequestParams, poll_events, modern),
            MethodBinding("events/stream", StreamEventsRequestParams, stream_events, modern),
        ]


mcp = MCPServer(
    "mcp-events-test-kitchen",
    title="MCP Events Test Kitchen",
    instructions=INSTRUCTIONS,
    extensions=[KitchenEvents()],
)


async def note_client(ctx: ServerRequestContext, call_next: Callable[..., Awaitable[Any]]) -> Any:
    """Log which client is cooking. Older clients name themselves in initialize only."""
    game = _room.get(None)
    params = ctx.params or {}
    if ctx.method == "initialize":
        info, protocol = params.get("clientInfo"), params.get("protocolVersion")
    else:
        meta = params.get("_meta")
        info = meta.get(CLIENT_INFO_META_KEY) if isinstance(meta, dict) else None
        protocol = ctx.protocol_version
    if game is not None and isinstance(info, dict) and info.get("name"):
        game.meet(str(info["name"]), str(info.get("version")), str(protocol))
    return await call_next(ctx)


mcp.middleware.append(note_client)


# ---------------------------------------------------------------------------
# MCP: the cook's tools
# ---------------------------------------------------------------------------


def wired[**P, R](tool: Callable[P, R]) -> Callable[P, R]:
    """Put a tool's call and its result, or its error, in the wire log."""

    name = getattr(tool, "__name__", "tool")

    @functools.wraps(tool)
    def call(*args: P.args, **kwargs: P.kwargs) -> R:
        game = here()
        game.log("recv", "tools/call", name=name, arguments=kwargs)
        game.calls += 1
        try:
            result = tool(*args, **kwargs)
        except ToolError as exc:
            game.refused += 1
            game.log("send", "tools/call result", name=name, isError=True, text=str(exc))
            raise
        shown = result if isinstance(result, str) else "(the state of the diner)"
        game.log("send", "tools/call result", name=name, text=shown)
        return result

    return call


def _chef_acts(game: Game, tool: str, text: str) -> float:
    now = time.monotonic()
    game.chef_seen_at = now
    game.note("chef", text, tool=tool)
    return now


@mcp.tool()
@wired
def look() -> dict[str, Any]:
    """See the diner: waiting customers and their orders, the stations, the menu and the score.

    Also returns `heard`, the last things said aloud by any cook.
    """
    game = here()
    now = time.monotonic()
    game.chef_seen_at = now
    if not (game.feed and game.feed[-1].get("tool") == "look"):
        game.note("chef", "Looks around the diner.", tool="look")
    view = game.snapshot(now)
    for customer in view["customers"]:
        for key in ("color", "accessory", "patience", "seat"):
            customer.pop(key)
    view["menu"] = [
        {"dish": d.id, "name": d.name, "station": d.station, "cook_s": d.cook_s}
        for d in MENU.values()
    ]
    for station in view["stations"]:
        station.pop("progress")
    for key in ("room", "chef_streams", "wire"):
        view.pop(key)
    view["heard"] = [
        {"text": text, "seconds_ago": round(now - at)}
        for at, text in game.said
        if now - at < HEARD_FOR_S
    ]
    return view


@mcp.tool()
@wired
def cook(dish: str) -> str:
    """Start cooking a dish on a free station of the right kind (stove, board or oven)."""
    if dish not in MENU:
        raise ToolError(f"'{dish}' is not on the menu. The menu is: {', '.join(MENU)}.")
    recipe = MENU[dish]
    game = here()
    if game.night:
        raise ToolError("The diner is closed for the night. There is nothing to cook.")
    station = next(
        (s for s in game.stations if s.kind == recipe.station and s.state == "empty"), None
    )
    if station is None:
        raise ToolError(
            f"No free {recipe.station} for {recipe.name}. Serve or toss something first."
        )
    now = _chef_acts(game, "cook", f"Starts {recipe.name} on {station.id}.")
    game.fx("cook", station=station.id)
    station.dish, station.state = dish, "cooking"
    station.ready_at, station.burns_at = now + _secs(recipe.cook_s), None
    return f"{recipe.name} is cooking on {station.id}, ready in about {round(recipe.cook_s)} s."


@mcp.tool()
@wired
def serve(customer_id: str) -> str:
    """Serve a waiting customer the dish they ordered, once it is ready on a station."""
    game = here()
    customer = game.customer(customer_id)
    station = next(
        (s for s in game.stations if s.dish == customer.order and s.state == "ready"), None
    )
    dish = MENU[customer.order]
    if station is None:
        raise ToolError(f"No {dish.name} is ready yet for {customer.name}.")
    now = _chef_acts(game, "serve", f"Serves {dish.name} to {customer.name}.")
    station.clear()
    game.customers.remove(customer)
    tip = 1 + round(4 * max(0.0, (customer.leaves_at - now) / _secs(PATIENCE_S)))
    game.served += 1
    game.tips += tip
    game.note("customer", f"{customer.name} loves the {dish.name} and leaves {tip} coins.")
    game.fx("served", customer_id=customer.id, station=station.id, tip=tip)
    return f"{customer.name} is delighted with the {dish.name} and tips {tip} coins."


@mcp.tool()
@wired
def toss(station: str) -> str:
    """Throw away whatever is on a station, such as burnt food, so it is free again.

    The plate joins the washing-up pile, which stays for the rest of the day.
    """
    game = here()
    target = game.station(station)
    if target.state == "empty":
        return f"{target.id} is already empty."
    dish = target.recipe.name
    _chef_acts(game, "toss", f"Tosses the {target.state} {dish} from {target.id}.")
    game.fx("toss", station=target.id, burnt=target.state == "burnt")
    target.clear()
    game.pile += 1
    tossed = f"Tossed the {dish} from {target.id}. The washing-up pile is {game.pile} high"
    if game.pile < PILE_DRAWS_FLIES_AT:
        return f"{tossed}."
    if game.pile == PILE_DRAWS_FLIES_AT:
        text = "Flies start circling the washing-up pile."
        if game.customers:
            text += " Everyone waiting wrinkles their nose."
        for customer in game.customers:
            customer.leaves_at -= _secs(FLIES_COST_S)
        game.fx("flies")
        game.emit("town", text, "town.happening", {"kind": "flies", "text": text})
    return f"{tossed} and has drawn flies."


@mcp.tool()
@wired
def say(text: str, customer_id: str | None = None) -> str:
    """Say something out loud in the diner. Kind words to a customer buy a little patience.

    Other cooks hear it too, the next time they look.
    """
    game = here()
    customer = game.customer(customer_id) if customer_id else None
    text = " ".join(text.split())[:140]
    _chef_acts(game, "say", f'"{text}"')
    game.chef_says, game.chef_says_at = text, time.monotonic()
    game.said.append((game.chef_says_at, text))
    del game.said[:-HEARD_LINES]
    game.fx("say")
    if customer is None:
        return "You said it to the room."
    if customer.cheered:
        return f"{customer.name} smiles politely."
    customer.cheered = True
    customer.cheered_at = time.monotonic()
    customer.leaves_at += _secs(KINDNESS_BONUS_S)
    return f"{customer.name} brightens up and will wait a little longer."


# ---------------------------------------------------------------------------
# HTTP: the page and its controls
# ---------------------------------------------------------------------------

STATIC = Path(__file__).with_name("static")
PAGE_POLLS = ("/state HTTP", "/log?after=", "GET /health")
NO_ROOM = {"error": "No such room. A room name is 3 to 40 lowercase letters, digits and hyphens."}
FULL = {"error": "Every room is taken just now. Try again in a minute."}


def _refuse(name: str) -> JSONResponse:
    if ROOM_NAME.fullmatch(name):
        return JSONResponse(FULL, status_code=503)
    return JSONResponse(NO_ROOM, status_code=404)


def in_room(
    handler: Callable[[Request, Game], Awaitable[Response]],
) -> Callable[[Request], Awaitable[Response]]:
    """Give a route the game of the room in its URL, or refuse the request."""

    async def handle(request: Request) -> Response:
        name = request.path_params["room"]
        game = room_named(name)
        if game is None:
            return _refuse(name)
        return await handler(request, game)

    return handle


async def http_front_door(request: Request) -> RedirectResponse:
    """Every visit to the front door is shown to a room of its own."""
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(
        f"/r/{new_room_name()}{query}", status_code=302, headers={"Cache-Control": "no-store"}
    )


@in_room
async def http_room(request: Request, game: Game) -> Response:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


async def http_cook(request: Request) -> FileResponse:
    return FileResponse(STATIC.with_name("cook.py"), media_type="text/x-python")


@in_room
async def http_state(request: Request, game: Game) -> Response:
    now = time.monotonic()
    # The room page asks once a second. Its looking in reopens a diner that closed for want of it.
    game.watched_at = now
    if game.night == "unwatched":
        game.night = None
    view = game.snapshot(now)
    view["chef_says"] = game.chef_says if now - game.chef_says_at < SHOWN_FOR_S else ""
    view["feed"] = game.feed
    view["effects"] = game.effects
    view["boot"] = game.boot
    view["room_idle_s"] = ROOM_IDLE_S
    view["max_shift_s"] = MAX_SHIFT_S
    view["unwatched_s"] = UNWATCHED_S
    left = max(0, round(game.stand_in_until - now)) if game.name in stand_ins else 0
    view["stand_in"] = {"left_s": left, "shift_s": STAND_IN_S}
    return JSONResponse(view)


@in_room
async def http_log(request: Request, game: Game) -> Response:
    try:
        after = int(request.query_params.get("after", "0"))
    except ValueError:
        after = 0
    entries = [entry for entry in game.wire_log if entry["seq"] > after]
    return JSONResponse({"boot": game.boot, "entries": entries})


def _too_soon(game: Game, button: str, now: float) -> JSONResponse | None:
    if now < game.cooldowns.get(button, 0.0):
        return JSONResponse({"error": "Give it a moment."}, status_code=429)
    game.cooldowns[button] = now + BUTTON_COOLDOWN_S
    return None


@in_room
async def http_bell(request: Request, game: Game) -> Response:
    now = time.monotonic()
    if refusal := _too_soon(game, "bell", now):
        return refusal
    if not game.is_open(now):
        game.note("town", "Someone rattles the door, reads the sign, and wanders off.")
        game.fx("knock")
        return JSONResponse({"seated": None})
    customer = game.seat_customer(now)
    if customer is None:
        game.note("town", "Someone peeks in, sees every stool taken, and decides to come back.")
    return JSONResponse({"seated": customer.name if customer else None})


@in_room
async def http_happening(request: Request, game: Game) -> Response:
    try:
        kind = str((await request.json()).get("kind"))
    except (ValueError, AttributeError):
        return JSONResponse({"error": "Send a JSON object with a kind."}, status_code=400)
    if kind not in HAPPENINGS:
        return JSONResponse({"error": f"unknown happening {kind!r}"}, status_code=400)
    now = time.monotonic()
    if refusal := _too_soon(game, kind, now):
        return refusal
    return JSONResponse({"text": game.happen(kind, now)})


# A visitor with no Events client can call in the stand-in cook. The server runs cook.py as a
# client of the room's own endpoint, so the wire log shows the same traffic as any other cook.
# These are real seconds, not scaled by GAME_SPEED.
STAND_IN_S = float(os.environ.get("STAND_IN_S", "300"))
STAND_IN_THINK_S = float(os.environ.get("STAND_IN_THINK_S", "2"))
MAX_STAND_INS = int(os.environ.get("MAX_STAND_INS", "6"))
# The stand-in shifts under way, by room. main() sets where this server listens.
stand_ins: dict[str, asyncio.Task[None]] = {}
own_address = "http://127.0.0.1:7860"


async def stand_in_shift(game: Game) -> None:
    url = f"{own_address}/r/{game.name}/mcp"
    try:
        await stand_in_cook.run_cook(url, STAND_IN_S, STAND_IN_THINK_S, False, lambda line: None)
    except (Exception, SystemExit) as exc:
        logger.warning("%s stand-in cook stopped early: %r", game.name, exc)
    finally:
        stand_ins.pop(game.name, None)
        game.stand_in_until = 0.0
        logger.info("%s stand-in cook went home (%d on shift)", game.name, len(stand_ins))


@in_room
async def http_stand_in(request: Request, game: Game) -> Response:
    if game.name in stand_ins:
        return JSONResponse({"error": "A stand-in cook is already here."}, status_code=409)
    if len(stand_ins) >= MAX_STAND_INS:
        busy = {"error": "Every stand-in cook is busy just now. Try again in a few minutes."}
        return JSONResponse(busy, status_code=503)
    now = time.monotonic()
    if refusal := _too_soon(game, "stand-in", now):
        return refusal
    game.night = None
    game.stand_in_until = now + STAND_IN_S
    stand_ins[game.name] = asyncio.create_task(stand_in_shift(game))
    game.note("town", "A stand-in cook hurries over from next door.")
    logger.info("%s stand-in cook called in (%d on shift)", game.name, len(stand_ins))
    return JSONResponse({"shift_s": STAND_IN_S})


@in_room
async def http_reset(request: Request, game: Game) -> Response:
    now = time.monotonic()
    if refusal := _too_soon(game, "reset", now):
        return refusal
    game.night = None
    game.reset(now)
    return JSONResponse({"reset": True})


async def http_health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "rooms": len(rooms)})


async def http_no_room(request: Request) -> JSONResponse:
    return JSONResponse(
        {"error": "No room in the URL. Connect to /r/<room>/mcp, with any room name."},
        status_code=404,
    )


async def simulate() -> None:
    while True:
        now = time.monotonic()
        for name, game in list(rooms.items()):
            game.tick(now)
            if not game.open_streams and now - game.seen_at > ROOM_IDLE_S:
                del rooms[name]
                logger.info("%s room swept (%d left)", name, len(rooms))
        await asyncio.sleep(0.5)


# This builds the session manager that RoomEndpoint hands requests to. The app it returns is not
# used, because the routes below mount the endpoint once per room.
# Host checks are off so the server works behind proxies such as *.hf.space.
mcp.streamable_http_app(
    stateless_http=True,
    host="0.0.0.0",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


class RoomEndpoint:
    """The MCP endpoint of one room. Handlers and tools find the room with here()."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        name = scope["path_params"]["room"]
        game = room_named(name)
        if game is None:
            await _refuse(name)(scope, receive, send)
            return
        token = _room.set(game)
        try:
            await mcp.session_manager.handle_request(scope, receive, send)
        finally:
            _room.reset(token)


@contextlib.asynccontextmanager
async def lifespan(app: Starlette):
    async with mcp.session_manager.run():
        task = asyncio.create_task(simulate())
        try:
            yield
        finally:
            task.cancel()
            for shift in list(stand_ins.values()):
                shift.cancel()


app = Starlette(
    lifespan=lifespan,
    routes=[
        Route("/", http_front_door, methods=["GET"]),
        Route("/r/{room}", http_room, methods=["GET"]),
        Route("/r/{room}/state", http_state, methods=["GET"]),
        Route("/r/{room}/log", http_log, methods=["GET"]),
        Route("/r/{room}/bell", http_bell, methods=["POST"]),
        Route("/r/{room}/happening", http_happening, methods=["POST"]),
        Route("/r/{room}/reset", http_reset, methods=["POST"]),
        Route("/r/{room}/stand-in", http_stand_in, methods=["POST"]),
        Route("/r/{room}/mcp", RoomEndpoint()),
        Route("/mcp", http_no_room, methods=["GET", "POST", "DELETE"]),
        Route("/cook.py", http_cook, methods=["GET"]),
        Mount("/static", StaticFiles(directory=STATIC)),
        Route("/health", http_health, methods=["GET"]),
    ],
)


def main() -> None:
    parser = argparse.ArgumentParser(description="MCP Events Test Kitchen, an MCP Events game")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "7860")))
    parser.add_argument(
        "--log-heartbeats", action="store_true", help="also log heartbeats and empty polls"
    )
    args = parser.parse_args()
    # The kitchen's own lines: every MCP message and every line of the story.
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s kitchen %(message)s", "%H:%M:%S"))
    logger.addHandler(handler)
    logger.propagate = False
    logger.setLevel(logging.DEBUG if args.log_heartbeats else logging.INFO)
    # Keep them readable: drop the page's own polling and the SDK's per-request chatter.
    logging.getLogger("mcp").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").addFilter(
        lambda record: not any(path in record.getMessage() for path in PAGE_POLLS)
    )
    global own_address
    host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    own_address = f"http://{host}:{args.port}"
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
