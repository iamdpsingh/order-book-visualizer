"""Sequence-safe absolute level reconstruction and binned displayed-liquidity frames."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, model_validator

from .boundary import Identifier, Model, Nonnegative, Positive, Timestamp, digest

PROJECT_ID = "MDP-08"


class Level(Model):
    price: Positive
    quantity: Nonnegative


class BookEvent(Model):
    kind: Literal["snapshot", "delta"]
    venue: Identifier
    instrument: Identifier
    event_at: Timestamp
    first_sequence: Annotated[int, Field(ge=0, le=10**18)]
    last_sequence: Annotated[int, Field(ge=0, le=10**18)]
    bids: Annotated[list[Level], Field(max_length=1000)]
    asks: Annotated[list[Level], Field(max_length=1000)]

    @model_validator(mode="after")
    def sequence(self):
        if (
            self.first_sequence > self.last_sequence
            or self.kind == "snapshot"
            and self.first_sequence != self.last_sequence
        ):
            raise ValueError("Invalid sequence range")
        return self


class Options(Model):
    tick_size: Positive
    lot_size: Positive
    bin_width: Positive
    max_frames: Annotated[int, Field(ge=1, le=200)] = 100

    @model_validator(mode="after")
    def units(self):
        if self.bin_width % self.tick_size != 0:
            raise ValueError("Bin width must be an integer multiple of tick")
        return self


def payload_schema():
    return TypeAdapter(BookEvent).json_schema()


def analyze(records, raw_options, as_of):
    options = Options.model_validate(raw_options)
    if len(records) > options.max_frames:
        raise ValueError("Frame budget exceeded")
    state = {"bids": {}, "asks": {}}
    sequence = None
    needs_snapshot = True
    previous_time = None
    context = None
    seen = {}
    frames = []
    for record in records:
        event = BookEvent.model_validate(record.payload)
        if (
            event.event_at > min(as_of, record.published_at)
            or previous_time is not None
            and event.event_at < previous_time
        ):
            raise ValueError("Causal nondecreasing eligible event times required")
        previous_time = event.event_at
        key = (event.venue, event.instrument)
        if context is not None and key != context:
            raise ValueError("One venue/instrument per replay")
        context = key
        for name in state:
            levels = getattr(event, name)
            if len({x.price for x in levels}) != len(levels):
                raise ValueError("Duplicate price within event side")
            for level in levels:
                if (
                    level.price % options.tick_size
                    or level.quantity % options.lot_size
                    or event.kind == "snapshot"
                    and level.quantity == 0
                ):
                    raise ValueError("Tick/lot mismatch or zero snapshot quantity")
        identity = (event.kind, event.first_sequence, event.last_sequence)
        fingerprint = digest({"bids": event.bids, "asks": event.asks})
        if identity in seen and seen[identity] != fingerprint:
            raise ValueError("Conflicting replay event")
        seen[identity] = fingerprint
        status = "applied"
        if event.kind == "snapshot":
            if sequence is not None and event.last_sequence < sequence:
                raise ValueError("Stale snapshot cannot rewind book")
            state = {side: {x.price: x.quantity for x in getattr(event, side)} for side in state}
            sequence = event.last_sequence
            needs_snapshot = False
            status = "snapshot"
        elif needs_snapshot:
            status = "resync_required"
        elif event.last_sequence <= sequence:
            status = "duplicate"
        elif event.first_sequence > sequence + 1:
            needs_snapshot = True
            status = "gap_resync_required"
        elif event.first_sequence <= sequence + 1 <= event.last_sequence:
            for side in state:
                for level in getattr(event, side):
                    if level.quantity == 0:
                        state[side].pop(level.price, None)
                    else:
                        state[side][level.price] = level.quantity
            sequence = event.last_sequence
        bins = {}
        if not needs_snapshot:
            if state["bids"] and state["asks"] and max(state["bids"]) >= min(state["asks"]):
                raise ValueError("Locked or crossed book requires source review")
            for side, levels in state.items():
                for price, quantity in levels.items():
                    bin_start = (price // options.bin_width) * options.bin_width
                    bins.setdefault(bin_start, {"bids": Decimal(0), "asks": Decimal(0)})[side] += (
                        quantity
                    )
        levels = (
            {
                side: [
                    {"price": p, "quantity": q}
                    for p, q in sorted(values.items(), reverse=side == "bids")
                ]
                for side, values in state.items()
            }
            if not needs_snapshot
            else None
        )
        frames.append(
            {
                "event_at": event.event_at,
                "source_id": record.source_id,
                "status": status,
                "sequence": sequence,
                "book": levels,
                "bins": [{"price_bin_start": p, **v} for p, v in sorted(bins.items())],
                "book_sha256": None if levels is None else digest(levels),
            }
        )
    return {
        "venue": context[0],
        "instrument": context[1],
        "frames": frames,
        "resync_required": needs_snapshot,
        "tick_size": options.tick_size,
        "lot_size": options.lot_size,
        "bin_width": options.bin_width,
        "depth_scope": "only observed snapshot levels plus eligible updates; absence outside coverage is unknown",
    }, [
        "Displayed quantity disappearance cannot distinguish cancellations from executions.",
        "Generic range-bridging replay requires a separately qualified venue-specific capture adapter.",
    ]
