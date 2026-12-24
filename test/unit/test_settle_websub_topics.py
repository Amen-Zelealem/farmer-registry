"""A fresh install leaves the shared hub's topics registered; the Farmer topics must end PROCESSED."""
import asyncio
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "settle_websub_topics", ROOT / "scripts/operations/commons/settle_websub_topics.py")
settle_websub_topics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(settle_websub_topics)

DENIED = "hub.mode=denied&hub.reason=Topic+has+already+registered+with+the+Hub"
CROP = ("farmer_search_response_crop_topic", "farmer-registry.search-response.crop.v1")
LIVESTOCK = ("farmer_search_response_livestock_topic", "farmer-registry.search-response.livestock.v1")
CHANGED = ("farmer_registry_farmer_profile_changed_v1_topic", "farmer-registry.farmer-profile.changed.v1")
CONSENT = ("farmer_registry_farmer_profile_v1_topic", "farmer-registry.farmer-profile.v1")


class Database:
    """The outgoing_topics columns the script reads and writes."""

    def __init__(self, rows):
        self.rows = {topic: {"websub_topic": websub, "is_active": active, "status": status}
                     for (topic, websub), active, status in rows}

    async def fetch(self, query, processed):
        assert "outgoing_topics" in query
        return [{"topic_id": t, "websub_topic": r["websub_topic"]} for t, r in sorted(self.rows.items())
                if r["is_active"] and r["status"] != processed]  # NULL counts as unsettled

    async def execute(self, query, processed, topic_id):
        assert query.startswith("UPDATE outgoing_topics")
        assert "websub_register_latest_error_code = NULL" in query
        self.rows[topic_id]["status"] = processed

    def status(self, topic):
        return self.rows[topic[0]]["status"]


def run(database, register):
    return asyncio.run(settle_websub_topics.settle(database, register, pause=0, rounds=5))


def test_hub_that_knows_the_topic_counts_as_registered():
    assert settle_websub_topics.hub_accepts(200, DENIED)
    assert settle_websub_topics.hub_accepts(200, "hub.mode=accepted")
    assert settle_websub_topics.hub_accepts(200, "")


def test_other_refusals_stay_errors():
    with pytest.raises(RuntimeError, match="denied the registration: not allowed"):
        settle_websub_topics.hub_accepts(200, "hub.mode=denied&hub.reason=not+allowed")
    with pytest.raises(RuntimeError, match="HTTP 503"):
        settle_websub_topics.hub_accepts(503, DENIED)


def test_topics_failed_against_a_hub_that_knows_them_end_processed():
    database = Database([(CROP, True, "FAILED"), (LIVESTOCK, True, "PROCESSING"),
                         (CHANGED, True, "PENDING"), (CONSENT, False, "PENDING")])
    asked = []

    async def register(topic):
        asked.append(topic)
        assert settle_websub_topics.hub_accepts(200, DENIED)

    assert run(database, register) == 0
    assert [database.status(t) for t in (CROP, LIVESTOCK, CHANGED)] == ["PROCESSED"] * 3
    assert sorted(asked) == sorted([CROP[1], LIVESTOCK[1], CHANGED[1]])


def test_the_consent_topic_stays_inactive_and_untouched():
    database = Database([(CROP, True, "FAILED"), (CONSENT, False, "FAILED")])

    async def register(topic):
        assert topic != CONSENT[1]

    assert run(database, register) == 0
    assert database.status(CONSENT) == "FAILED" and not database.rows[CONSENT[0]]["is_active"]


def test_a_second_install_changes_nothing():
    database = Database([(CROP, True, "PROCESSED"), (LIVESTOCK, True, "PROCESSED")])

    async def register(topic):
        raise AssertionError("a registered topic is not asked again")

    assert run(database, register) == 0


def test_a_worker_retry_that_resets_a_topic_is_settled_again():
    database = Database([(CROP, True, "FAILED")])
    resets = [1]

    async def register(topic):
        pass

    original = database.fetch

    async def fetch(query, processed):
        rows = await original(query, processed)
        if not rows and resets:
            resets.pop()
            database.rows[CROP[0]]["status"] = "FAILED"
        return rows

    database.fetch = fetch
    assert run(database, register) == 0
    assert database.status(CROP) == "PROCESSED"


def test_a_hub_that_refuses_for_another_reason_fails_the_step():
    database = Database([(CROP, True, "PENDING")])

    async def register(topic):
        settle_websub_topics.hub_accepts(200, "hub.mode=denied&hub.reason=not+allowed")

    with pytest.raises(RuntimeError):
        run(database, register)
    assert database.status(CROP) == "PENDING"
