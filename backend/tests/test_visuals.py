import pytest

from app.video_templates import ScriptValidationError, registry, validate_script, visuals

T = registry.get("template2")


def script(*middle):
    intro = {"type": "intro", "narration": "Hi.", "slots": {"tag": "UPI", "headline": "Pay with a phone"}}
    recap = {"type": "recap", "narration": "Bye.", "slots": {"tag": "Remember", "headline": "UPI is a shared road"}}
    return {"title": "UPI", "scenes": [intro, *middle, recap,
                                       {**recap}, {**recap}][:max(4, len(middle) + 2)]}


def scene(stype, **slots):
    return {"type": stype, "narration": "Words.", "slots": {"tag": "Data", "headline": "UPI in numbers", **slots}}


def fill(*middle):
    s = script(*middle)
    while len(s["scenes"]) < 4:
        s["scenes"].insert(1, scene("explain", board="One\nTwo"))
    return s


def test_chart_drops_non_numbers_and_needs_two_bars():
    clean, warnings = validate_script(T, fill(scene("chart", bar1="UPI", bar1Value="21,700", bar2="Cards",
                                                    bar2Value="about 1k", bar3="Cash", bar3Value="900", barSource="NPCI")))
    slots = next(s for s in clean["scenes"] if s["type"] == "chart")["slots"]
    assert "bar2" not in slots and slots["bar1Value"] == "21,700" and slots["barKind"] == "bar"
    with pytest.raises(ScriptValidationError):
        validate_script(T, fill(scene("chart", bar1="UPI", bar1Value="21", bar2="Cards", bar2Value="many", barSource="NPCI")))


def test_map_places_come_from_the_gazetteer():
    clean, _ = validate_script(T, fill(scene("map", place1="Kerala", place2="Atlantis", place3="Mumbai")))
    slots = next(s for s in clean["scenes"] if s["type"] == "map")["slots"]
    assert slots["place1At"].startswith("10.") and "place2" not in slots and slots["place3At"].startswith("19.")
    assert visuals.place("Ladakh") and visuals.place("delhi")


def test_diagram_keeps_only_arrows_between_real_nodes():
    clean, _ = validate_script(T, fill(scene("diagram", part1="You", part2="Bank", part3="NPCI", partEdges="1>2, 2 -> 3, 3>9, 3>1")))
    assert next(s for s in clean["scenes"] if s["type"] == "diagram")["slots"]["partEdges"] == "1>2, 2>3, 3>1"
    with pytest.raises(ScriptValidationError):
        validate_script(T, fill(scene("diagram", part1="You", part2="Bank", part3="NPCI", partEdges="none")))


def test_timeline_dates_need_a_year():
    clean, _ = validate_script(T, fill(scene("timeline", event1="Launch", event1Date="Apr 2016", event2="Boom",
                                             event2Date="soon", event3="Record", event3Date="2026", event4="Abroad", event4Date="2024")))
    slots = next(s for s in clean["scenes"] if s["type"] == "timeline")["slots"]
    assert "event2" not in slots and slots["event1Date"] == "Apr 2016"


def test_source_lines_are_filled_from_the_brief():
    scenes = [{"type": "fact", "slots": {"number": "21.7B"}}, {"type": "recap", "slots": {}}]
    facts = [{"number": "21.7B", "source": "NPCI", "period": "January 2026"}]
    web = [{"url": "https://www.npci.org.in/x"}, {"url": "https://pib.gov.in/y"}]
    import datetime
    visuals.sources(T, scenes, facts, web, "news", datetime.date(2026, 12, 5))
    assert scenes[0]["slots"]["source"] == "Source: NPCI, 2026"
    assert scenes[1]["slots"]["sources"] == "Sources: npci.org.in, pib.gov.in · As of 05 Dec 2026"
