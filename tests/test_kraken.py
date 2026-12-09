import json
import sys
from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from order_book_visualizer import kraken as k

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def response():
    return {
        "error": [],
        "result": {"BTC/USD": {"asks": [["101.010", "2", 123]], "bids": [["100.990", "3", 124]]}},
    }


def test_capture_and_private_receipt(monkeypatch, tmp_path, capsys):
    dest = tmp_path / "receipt"
    monkeypatch.setattr(sys, "argv", ["depth", "--personal-research", "--save", str(dest)])
    with patch.object(k, "HTTPSConnection") as client:
        http = client.return_value
        reply = http.getresponse.return_value
        reply.status = 200
        reply.read.return_value = json.dumps(response()).encode()
        assert k.main() == 0
        http.request.assert_called_once_with(
            "GET", "/0/public/Depth?pair=BTC/USD&count=10&assetVersion=1"
        )
        http.close.assert_called_once()
        assert "spread 0.020" in capsys.readouterr().out
        saved = json.loads(dest.read_text())
        assert saved["venue_sequence"] is saved["published_at"] is None
        assert json.loads(saved["raw_utf8"]) == response()
        assert dest.stat().st_mode & 0o077 == 0
        assert k.main() == 1
        reply.status = 429
        assert k.main() == 1
        assert reply.read.call_count == 2


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [["102", "1", 1]],
        [["101.010", "1", 1]],
        [["99", "0", 1]],
        [["99", "1", True]],
        [["99", "1", 9999999999]],
        [["99", "1"]],
        [["99", 1, 1]],
        [["99", "1", 1], ["99", "2", 1]],
        [["98", "1", 1], ["99", "2", 1]],
    ],
)
def test_invalid_levels(rows):
    data = response()
    data["result"]["BTC/USD"]["bids"] = rows
    with pytest.raises(ValueError):
        k.snapshot(json.dumps(data).encode(), "BTC/USD", 2, NOW)


@pytest.mark.parametrize(
    "raw",
    [
        b'{"error":[],"error":[]}',
        b'{"error":["rate limit"]}',
        b'{"error":[],"result":{"ETH/USD":{}}}',
        b'{"error":[],"result":{"BTC/USD":{}}}',
        b"x" * (k.LIMIT + 1),
    ],
)
def test_bad_response(raw):
    with pytest.raises(ValueError):
        k.snapshot(raw, "BTC/USD", 2, NOW)


def test_bound_before_network():
    with patch.object(k, "HTTPSConnection") as client:
        with pytest.raises(ValueError):
            k.capture("BTC/USD", 501)
        client.assert_not_called()


def test_replay_is_offline_and_revalidates_every_field(tmp_path, monkeypatch, capsys):
    view = k.snapshot(json.dumps(response()).encode(), "BTC/USD", 2, NOW)
    path = tmp_path / "receipt.json"
    path.write_text(k.canonical(view))
    monkeypatch.setattr(sys, "argv", ["depth", "--personal-research", "--replay", str(path)])
    with patch.object(k, "HTTPSConnection") as live:
        assert k.main() == 0
        assert "Saved observation" in capsys.readouterr().out
        live.assert_not_called()
    for field, bad in [
        ("count", True),
        ("sha256", "0" * 64),
        ("spread", "99"),
        ("venue_sequence", 42),
        ("raw_utf8", json.dumps(response()) + " "),
        ("received_at", "2126-01-01T00:00:00Z"),
    ]:
        stored = json.loads(k.canonical(view))
        stored[field] = bad
        path.write_text(json.dumps(stored))
        with pytest.raises(ValueError):
            k.replay(path, now=NOW)
