"""One public Kraken spot snapshot per invocation. No credentials or trading endpoints."""

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import UTC, datetime
from decimal import Context, localcontext
from http.client import HTTPException, HTTPSConnection
from pathlib import Path

from .boundary import MAX_BYTES, canonical, read_json, utc
from .engine import Level

LIMIT = 512_000


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate response key")
        result[key] = value
    return result


def snapshot(raw: bytes, pair: str, count: int, received: datetime):
    if not re.fullmatch("[A-Z0-9]{2,12}/[A-Z0-9]{2,12}", pair) or not 1 <= count <= 500:
        raise ValueError("Invalid market or depth")
    if received.tzinfo is None or received.utcoffset().total_seconds() or len(raw) > LIMIT:
        raise ValueError("UTC and bounded input required")
    data = json.loads(raw.decode(), object_pairs_hook=unique)
    if not isinstance(data, dict) or data.get("error") != []:
        raise ValueError("Provider error")
    result = data.get("result")
    if not isinstance(result, dict) or list(result) != [pair]:
        raise ValueError("Unexpected market")
    market = result[pair]
    if not isinstance(market, dict) or set(market) != {"asks", "bids"}:
        raise ValueError("Invalid depth")
    book = {}
    for side, rows in market.items():
        if not isinstance(rows, list) or not 1 <= len(rows) <= count:
            raise ValueError("Incomplete or excessive depth")
        levels = []
        for row in rows:
            if not isinstance(row, list) or len(row) != 3:
                raise ValueError("Invalid level")
            price, volume, stamp = row
            if type(stamp) is not int or not 0 < stamp <= int(received.timestamp()):
                raise ValueError("Invalid level update time")
            level = Level(price=price, quantity=volume)
            if not level.quantity or (
                levels
                and (
                    level.price >= levels[-1].price
                    if side == "bids"
                    else level.price <= levels[-1].price
                )
            ):
                raise ValueError("Nonpositive quantity or unordered depth")
            levels.append(level)
        book[side] = levels
    with localcontext(Context(prec=80)):
        spread = book["asks"][0].price - book["bids"][0].price
        if spread <= 0:
            raise ValueError("Locked or crossed market")
        return {
            "schema": "kraken-depth-v1",
            "pair": pair,
            "count": count,
            "received_at": received,
            "venue_sequence": None,
            "published_at": None,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "spread": spread,
            "book": book,
            "raw_utf8": raw.decode(),
        }


def render(view):
    with localcontext(Context(prec=80)):
        book = view["book"]
        peak = max(x.quantity for levels in book.values() for x in levels)
        lines = [
            f"Kraken {view['pair']} | received {view['received_at'].isoformat()} | displayed size"
        ]
        for side in ("asks", "bids"):
            if side == "bids":
                lines.append(f"--- spread {view['spread']:f} ---")
            for level in reversed(book[side]) if side == "asks" else book[side]:
                bar = "#" * max(1, int(32 * level.quantity / peak))
                lines.append(f"{side:4} {level.price:18f} {level.quantity:16f}  {bar}")
        return "\n".join(lines)


def capture(pair, count):
    if pair not in ("BTC/USD", "ETH/USD") or not 1 <= count <= 500:
        raise ValueError("Unsupported request")
    client = HTTPSConnection("api.kraken.com", timeout=8)
    try:
        client.request("GET", f"/0/public/Depth?pair={pair}&count={count}&assetVersion=1")
        response = client.getresponse()
        if response.status != 200:
            raise ValueError("HTTP failure")
        raw = response.read(LIMIT + 1)
        return snapshot(raw, pair, count, datetime.now(UTC))
    finally:
        client.close()


def replay(path, *, now=None):
    """Rebuild the display from raw recorded bytes, then check the whole receipt."""
    stored = read_json(str(path))
    if not isinstance(stored, dict) or stored.get("schema") != "kraken-depth-v1":
        raise ValueError("Invalid snapshot receipt")
    pair, count = stored.get("pair"), stored.get("count")
    raw = stored.get("raw_utf8")
    if pair not in ("BTC/USD", "ETH/USD") or type(count) is not int or not isinstance(raw, str):
        raise ValueError("Invalid receipt metadata")
    received = utc(stored.get("received_at"))
    if received > (now or datetime.now(UTC)):
        raise ValueError("Snapshot receipt is in the future")
    view = snapshot(raw.encode(), pair, count, received)
    if canonical(view) != canonical(stored):
        raise ValueError("Snapshot receipt differs from reconstructed contents")
    return view


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", choices=["BTC/USD", "ETH/USD"], default=None)
    parser.add_argument("--count", type=int)
    parser.add_argument("--personal-research", action="store_true", required=True)
    parser.add_argument("--save", type=Path)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    try:
        if args.replay:
            if args.save or args.count is not None or args.pair is not None:
                parser.error("--replay cannot be combined with --save, --count or --pair")
            print("Saved observation\n" + render(replay(args.replay)))
            return 0
        view = capture(args.pair or "BTC/USD", 10 if args.count is None else args.count)
        if args.save:
            encoded = (canonical(view) + "\n").encode()
            if len(encoded) > MAX_BYTES:
                raise ValueError("Receipt exceeds replay byte limit")
            with os.fdopen(
                os.open(args.save, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                "wb",
            ) as stream:
                stream.write(encoded)
        print(render(view))
    except (ValueError, OSError, HTTPException, RecursionError):
        print(
            "Snapshot unavailable. Check market, connection, rate limits and output path.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
