"""Read a bounded public Kraken L2 WebSocket session with per-frame checksums."""

import argparse
import hashlib
import json
import sys
import time
import zlib
from datetime import UTC, datetime
from decimal import Context, Decimal, localcontext

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from .boundary import canonical, decimal_value, no_duplicates, utc

ENDPOINT = "wss://ws.kraken.com/v2"
LIMIT = 256_000
PAIRS = ("BTC/USD", "ETH/USD")
DEPTH = 10
SIDES = ("asks", "bids")


class ResyncRequired(ValueError):
    """No view may be published until a new snapshot succeeds."""


def digits(value):
    return format(value, "f").replace(".", "").lstrip("0")


def ordered(side, levels):
    return sorted(levels.values(), key=lambda level: level[0], reverse=side == "bids")[:DEPTH]


def checksum(book):
    material = "".join(
        digits(value) for side in SIDES for level in ordered(side, book[side]) for value in level
    )
    return zlib.crc32(material.encode("ascii"))


def reject_nonfinite(_):
    raise ValueError("Nonfinite book value")


class Book:
    def __init__(self, pair):
        if pair not in PAIRS:
            raise ValueError("Unsupported pair")
        self.pair = pair
        self.levels = None
        self.ordinal = 0

    def accept(self, raw, received):
        try:
            return self._accept(raw, received)
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            self.levels = None
            raise ResyncRequired("Discard the book and subscribe for a fresh snapshot") from exc

    def _accept(self, raw, received):
        if len(raw) > LIMIT or received.tzinfo is None or received.utcoffset():
            raise ValueError("Invalid message size or UTC clock")
        obj = json.loads(
            raw,
            parse_float=Decimal,
            object_pairs_hook=no_duplicates,
            parse_constant=reject_nonfinite,
        )
        if not isinstance(obj, dict) or obj.get("channel") != "book":
            raise ValueError("Expected book channel")
        kind = obj.get("type")
        if kind == "snapshot":
            updated = {side: {} for side in SIDES}
        elif kind == "update" and self.levels is not None:
            updated = {side: dict(levels) for side, levels in self.levels.items()}
        else:
            raise ValueError("Snapshot required before updates")
        rows = obj.get("data")
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise ValueError("Expected one subscribed book")
        row = rows[0]
        published = row.get("timestamp")
        if published is not None:
            utc(published)
        if row.get("symbol") != self.pair or type(row.get("checksum")) is not int:
            raise ValueError("Book identity or checksum missing")
        for side in SIDES:
            changes = row.get(side, [] if kind == "update" else None)
            if not isinstance(changes, list) or len(changes) > (
                DEPTH if kind == "snapshot" else 1000
            ):
                raise ValueError("Invalid level list")
            levels = updated[side]
            for entry in changes:
                if not isinstance(entry, dict) or set(entry) != {"price", "qty"}:
                    raise ValueError("Invalid level")
                if any(type(entry[key]) not in (Decimal, int) for key in ("price", "qty")):
                    raise ValueError("Provider level must have JSON numbers")
                price, quantity = (decimal_value(str(entry[key])) for key in ("price", "qty"))
                if (
                    price <= 0
                    or quantity < 0
                    or kind == "snapshot"
                    and (quantity == 0 or price in levels)
                ):
                    raise ValueError("Invalid snapshot or update level")
                if quantity:
                    levels[price] = (price, quantity)
                else:
                    levels.pop(price, None)
            # Do this once per frame, after the last update at each price.
            updated[side] = {price: (price, quantity) for price, quantity in ordered(side, levels)}
        if checksum(updated) != row["checksum"]:
            raise ValueError("Checksum mismatch")
        with localcontext(Context(prec=80)):
            asks = ordered("asks", updated["asks"])
            bids = ordered("bids", updated["bids"])
            spread = asks[0][0] - bids[0][0] if asks and bids else None
            if spread is not None and spread <= 0:
                raise ValueError("Book is locked or crossed")
        self.levels = updated
        self.ordinal += 1
        return {
            "schema_version": "kraken-l2-frame-v1",
            "pair": self.pair,
            "frame_kind": kind,
            "local_accepted_frame_ordinal": self.ordinal,
            "exchange_sequence": None,
            "provider_timestamp": published,
            "received_at": received,
            "top10_checksum": row["checksum"],
            "message_sha256": hashlib.sha256(raw).hexdigest(),
            "spread": spread,
            "asks": asks,
            "bids": bids,
        }


def capture(pair, frames):
    if type(frames) is not int or not 1 <= frames <= 50:
        raise ValueError("Choose 1 to 50 frames")
    book = Book(pair)
    results = []
    with connect(
        ENDPOINT,
        proxy=None,
        compression=None,
        open_timeout=8,
        close_timeout=1,
        max_size=LIMIT,
        max_queue=8,
    ) as session:
        session.send(
            json.dumps(
                {
                    "method": "subscribe",
                    "params": {
                        "channel": "book",
                        "symbol": [pair],
                        "depth": DEPTH,
                        "snapshot": True,
                    },
                    "req_id": 1,
                }
            )
        )
        deadline = time.monotonic() + 10
        for _ in range(frames + 100):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ResyncRequired("Timed out waiting for a complete book")
            raw = session.recv(timeout=remaining, decode=False)
            received = datetime.now(UTC)
            # Identify control messages without losing the original numeric scale.
            header = json.loads(
                raw,
                parse_float=Decimal,
                object_pairs_hook=no_duplicates,
                parse_constant=reject_nonfinite,
            )
            if header.get("channel") == "book":
                results.append(book.accept(raw, received))
                if len(results) == frames:
                    return results
            elif header.get("method") == "subscribe":
                ack = header.get("result")
                if (
                    header.get("success") is not True
                    or not isinstance(ack, dict)
                    or ack.get("symbol") != pair
                    or ack.get("depth") != DEPTH
                ):
                    raise ResyncRequired("Subscription rejected")
            elif header.get("channel") not in {"status", "heartbeat"}:
                raise ResyncRequired("Unexpected message")
    raise ResyncRequired("Incomplete book capture")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", choices=PAIRS, default="BTC/USD")
    parser.add_argument("--frames", type=int, default=5)
    parser.add_argument("--personal-research", action="store_true", required=True)
    args = parser.parse_args()
    try:
        for row in capture(args.pair, args.frames):
            print(canonical(row))
        return 0
    except (ValueError, TypeError, AttributeError, OSError, WebSocketException, RecursionError):
        print("Kraken L2 unavailable. Retry with a fresh snapshot.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
