import json
import sys
import zlib
from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from order_book_visualizer import kraken_stream as k

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def message(kind, asks, bids, material):
    digest = zlib.crc32(material.encode())
    return f'{{"channel":"book","type":"{kind}","data":[{{"symbol":"BTC/USD","asks":{asks},"bids":{bids},"checksum":{digest}}}]}}'.encode()


SNAPSHOT = message(
    "snapshot", '[{"price":101.0,"qty":0.100}]', '[{"price":100.0,"qty":2.000}]', "101010010002000"
)
UPDATE = message(
    "update",
    '[{"price":101.0,"qty":0},{"price":102.0,"qty":3.100},{"price":102.0,"qty":4.100}]',
    "[]",
    "1020410010002000",
)


def test_crc_uses_server_scale_and_last_update_per_level():
    book = k.Book("BTC/USD")
    assert book.accept(SNAPSHOT, NOW)["spread"] == 1
    frame = book.accept(UPDATE, NOW)
    assert frame["spread"] == 2
    assert frame["local_accepted_frame_ordinal"] == 2
    assert frame["exchange_sequence"] is None


def test_bad_checksum_invalidates_until_new_snapshot():
    book = k.Book("BTC/USD")
    book.accept(SNAPSHOT, NOW)
    with pytest.raises(k.ResyncRequired):
        book.accept(UPDATE.replace(b"4.100", b"4.101"), NOW)
    assert book.levels is None
    with pytest.raises(k.ResyncRequired):
        book.accept(UPDATE, NOW)
    book.accept(SNAPSHOT, NOW)
    assert book.accept(UPDATE, NOW)["spread"] == 2


def test_cli_one_bounded_connection_and_rejection(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["stream", "--frames", "2", "--personal-research"])
    with patch.object(k, "connect") as factory:
        session = factory.return_value.__enter__.return_value
        session.recv.side_effect = [b'{"channel":"heartbeat"}', SNAPSHOT, UPDATE]
        assert k.main() == 0
        messages = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
        assert [x["spread"] for x in messages] == ["1.0", "2.0"]
        subscribe = json.loads(session.send.call_args.args[0])
        assert subscribe["params"]["depth"] == 10
        session.recv.side_effect = [b'{"method":"subscribe","success":false}']
        assert k.main() == 2
        assert "unavailable" in capsys.readouterr().err
