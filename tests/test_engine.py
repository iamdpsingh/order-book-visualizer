import copy
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from av_order_book_visualizer.boundary import digest, execute


def calculate(sample, policy):
    for record in sample["records"]:
        record["payload_sha256"] = digest(record["payload"])
    return execute(sample, policy, "researcher", now=datetime(2026, 12, 5, 12, tzinfo=UTC))["data"]


def test_absolute_replacement_deletion_gap_and_snapshot_recovery(sample, policy):
    frames = calculate(sample, policy)["frames"]
    assert Decimal(frames[0]["book"]["bids"][0]["quantity"]) == 4
    assert Decimal(frames[1]["book"]["bids"][0]["quantity"]) == 7
    assert frames[2]["book"]["bids"] == []
    assert frames[3]["status"] == "gap_resync_required" and frames[3]["book"] is None
    assert (
        frames[4]["status"] == "snapshot" and Decimal(frames[4]["book"]["bids"][0]["quantity"]) == 2
    )


def test_duplicate_event_does_not_double_apply(sample, policy):
    duplicate = copy.deepcopy(sample["records"][1])
    duplicate["source_id"] = "duplicate"
    sample["records"].insert(2, duplicate)
    policy["permitted_sources"].append("duplicate")
    frames = calculate(sample, policy)["frames"]
    assert (
        frames[2]["status"] == "duplicate"
        and Decimal(frames[2]["book"]["bids"][0]["quantity"]) == 7
    )


def test_unbridged_delta_waits_for_snapshot(sample, policy):
    sample["records"].pop(0)
    assert calculate(sample, policy)["frames"][0]["status"] == "resync_required"


@pytest.mark.parametrize(
    "change", ["tick", "crossed", "sequence", "duplicate_price", "reverse_clock", "frame_budget"]
)
def test_malformed_book_rejected(sample, policy, change):
    p = sample["records"][0]["payload"]
    if change == "tick":
        p["bids"][0]["price"] = "100.001"
    elif change == "crossed":
        p["bids"][0]["price"] = "103"
    elif change == "sequence":
        p["first_sequence"] = 501
    elif change == "duplicate_price":
        p["bids"].append(p["bids"][0])
    elif change == "reverse_clock":
        sample["records"][1]["payload"]["event_at"] = "2025-01-01T00:00:00Z"
    elif change == "frame_budget":
        sample["options"]["max_frames"] = 1
    with pytest.raises(ValueError):
        calculate(sample, policy)


def test_binning_preserves_total_displayed_quantity(sample, policy):
    frame = calculate(sample, policy)["frames"][0]
    assert sum(Decimal(b["bids"]) for b in frame["bins"]) == 4
    assert sum(Decimal(b["asks"]) for b in frame["bins"]) == 5
