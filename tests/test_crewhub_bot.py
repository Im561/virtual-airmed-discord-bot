"""The bot's Crew Hub side against a local Crew Hub (see vairmed-flight-desk/tests/crewhub/setup_phpvms.sh).

  PHPVMS_ROOT=/root/phpvms710 HUB_URL=http://127.0.0.1:8098 HUB_TESTS=/path/to/vairmed-flight-desk/tests/crewhub \
    python3 -m pytest -q tests

No Discord connection is made: the commands run against a stand-in interaction.
"""
import asyncio
import importlib
import os
import sys

import pytest

HUB_TESTS = os.environ.get("HUB_TESTS", "/home/claude/vairmed-flight-desk/tests/crewhub")
sys.path.insert(0, HUB_TESTS)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import hub  # noqa: E402
import test_crewhub as flows  # noqa: E402

ADMIN = "testadminapikey"


@pytest.fixture()
def bot(monkeypatch):
    hub.reset()
    monkeypatch.setenv("CREWHUB_URL", hub.URL)
    monkeypatch.setenv("CREWHUB_API_KEY", ADMIN)
    monkeypatch.setenv("DISCORD_TOKEN", "")
    import crewhub
    importlib.reload(crewhub)
    import bot as b
    importlib.reload(b)
    return b


class Followup:
    def __init__(self):
        self.sent = []

    async def send(self, content=None, **kw):
        self.sent.append({"content": content, **kw})


class Response:
    async def defer(self, **kw):
        pass

    async def send_message(self, content=None, **kw):
        pass


class Interaction:
    def __init__(self):
        self.followup = Followup()
        self.response = Response()


def run(cmd, *args, **kw):
    i = Interaction()
    asyncio.run(cmd.callback(i, *args, **kw))
    return i.followup.sent


def make_mission(title, stops, **extra):
    body = {"title": title, "kind": "scene", "wing": "rotor", "priority": "emergent", "stops": stops, "slots": 2, "publish": "yes",
            "patient": "34M rollover, GCS 13", "briefing": "Land at the scene, transport to the trauma center.", "est_minutes": 45}
    body.update(extra)
    _, d = hub.api(ADMIN, "POST", "airmed/ops/missions", body, expect=200)
    mid = d["data"]["mission"]["id"]
    hub.php("sql", f"update airmed_ops_missions set status='published' where id={mid}")
    return mid


def test_missions_come_from_crew_hub_with_positions_and_links(bot):
    mid = make_mission("Rollover on I-95", "KSUA:base > KPBI:scene > KMIA:receiving > KSUA:return", aircraft="N228TX")
    asyncio.run(bot.store.refresh_if_needed(force=True))
    assert bot.store.source == "Crew Hub" and bot.store.last_error is None
    m = next(x for x in bot.store.missions if x.raw["crewhub_id"] == str(mid))
    assert (m.source_base, m.helipad, m.return_airport, m.priority, m.duration) == ("KSUA", "KMIA", "KSUA", "Emergency", "Medium")
    assert m.base_lat and m.incident_lat and m.distance_nm and 30 < m.distance_nm < 60
    assert m.raw["crewhub_url"] == f"{hub.URL}/ops/missions/{mid}"
    assert "N228TX" in m.aircraft
    embed = bot.make_embed(m)
    fields = {f.name: f.value for f in embed.fields}
    assert fields["Mission Type"] == "Scene response" and "Claim it on Crew Hub" in fields["Crew Hub"]
    assert "Rollover" in fields["Incident Type"] and "GCS 13" in fields["Patient Injuries / Presentation"]
    assert "`KSUA` → `KSUA`" in fields["Quick Flight Plan"]
    view = bot.MissionLinksView(m)
    assert [c.label for c in view.children][-1] == "Claim on Crew Hub"
    assert ("KSUA", "Witham Field (KSUA)") in bot.store.bases() or any(code == "KSUA" for code, _ in bot.store.bases())


def test_mission_command_picks_an_open_crew_hub_mission(bot):
    make_mission("Cardiac arrest at the marina", "KSUA:base > KPBI:scene > KMIA:receiving")
    sent = run(bot.mission_cmd, base="KSUA", duration="random")
    assert sent and sent[0].get("embed") is not None, sent
    assert sent[0]["embed"].title.startswith("🚨 Mission Assignment:")


def test_ferries_lists_the_ferry_board(bot):
    ferry, _ = flows.new_ferry()
    sent = run(bot.ferries_cmd)
    text = sent[0]["embed"].description
    assert "N228TX" in text and "**KMIA**" in text and "Fly" in text and "High" in text and "next leg open" in text, text


def test_stats_shows_va_totals(bot):
    flows.fly(flows.PILOT, flows.H160, "KSUA", "KMIA", {"Patients transported": "2", "Mission type": "scene"})
    sent = run(bot.stats_cmd)
    e = sent[0]["embed"]
    fields = {f.name: f.value for f in e.fields}
    assert fields["Flights"] == "1" and fields["Patients transported"] == "2", fields
    assert "MEJ" not in fields.get("Leaders", "") or "(2)" in fields["Leaders"]


def test_without_a_key_the_bot_stays_on_the_sheets(monkeypatch):
    monkeypatch.setenv("CREWHUB_API_KEY", "")
    monkeypatch.setenv("MISSION_SOURCE", "auto")
    import crewhub
    importlib.reload(crewhub)
    assert crewhub.uses_crewhub() is False


def test_a_wrong_key_reports_clearly(bot, monkeypatch):
    bot.crewhub.hub.api_key = "wrong"
    asyncio.run(bot.store.refresh_if_needed(force=True))
    assert "401" in (bot.store.last_error or "")
    sent = run(bot.ferries_cmd)
    assert "refused the API key" in sent[0]["content"]
