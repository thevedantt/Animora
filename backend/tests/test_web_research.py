import httpx
import pytest

from app.services import cache, limits, web_research

PAGES = [
    {"id": "W1", "url": "https://www.npci.org.in/upi", "title": "UPI statistics", "domain": "npci.org.in",
     "content": "| October-2026 | 758 | 25,466.70 | 31,52,929.46 |\nUPI processed 25,466.70 million transactions in October 2026."},
    {"id": "W2", "url": "https://news.example.in/upi", "title": "UPI hits record", "domain": "news.example.in",
     "content": "Payments on UPI reached 25,466.70 million in October, NPCI data showed."},
]


def test_topics_are_classified_and_the_setting_wins():
    assert web_research.decide("How does RAG work?") == "evergreen"
    assert web_research.decide("Latest UPI numbers in 2026") == "recent"
    assert web_research.decide("RBI announced a new rate today") == "news"
    assert web_research.decide("How does RAG work?", "on") == "recent"
    assert web_research.decide("RBI announced a new rate today", "off") == "evergreen"


def test_reply_annotations_become_pages_without_duplicates_or_blocked_sites():
    def cite(url, content="text " * 10):
        return {"type": "url_citation", "url_citation": {"url": url, "title": "", "content": content}}
    data = {"choices": [{"message": {"annotations": [
        cite("https://www.npci.org.in/a"), cite("https://www.npci.org.in/a"), cite("https://www.quora.com/x"), cite("ftp://x")]}}]}
    pages = web_research.parse(data)
    assert [p["url"] for p in pages] == ["https://www.npci.org.in/a"] and pages[0]["title"] == "npci.org.in"


def fact(**kw):
    return {"id": "f1", "fact": "UPI volume", "source": "NPCI", "confidence": "high", **kw}


def test_only_facts_quoted_word_for_word_with_their_number_survive():
    brief = {"key_facts": [
        fact(id="ok", number="25,466.70", source_id="W1", quote="UPI processed 25,466.70 million transactions in October 2026."),
        fact(id="made-up-quote", number="25,466.70", source_id="W1", quote="UPI processed 25,466.70 million payments last year."),
        fact(id="number-not-in-quote", number="30,000", source_id="W1", quote="UPI processed 25,466.70 million transactions"),
        fact(id="part-of-a-number", number="466", source_id="W1", quote="UPI processed 25,466.70 million transactions"),
        fact(id="memory-number", number="40%"),
        fact(id="memory-background", fact="UPI links bank accounts to phone numbers"),
    ]}
    out = web_research.verify(brief, PAGES, "recent")
    assert [f["id"] for f in out["key_facts"]] == ["ok", "memory-background"]
    assert out["key_facts"][0]["source_url"] == "https://www.npci.org.in/upi"
    assert out["web_sources"] == [{"id": "W1", "url": "https://www.npci.org.in/upi", "title": "UPI statistics"}]


def test_news_numbers_need_a_second_site():
    quoted = fact(number="25,466.70", source_id="W1", quote="UPI processed 25,466.70 million transactions in October 2026.")
    assert len(web_research.verify({"key_facts": [quoted]}, PAGES, "news")["key_facts"]) == 1
    assert web_research.verify({"key_facts": [quoted]}, PAGES[:1], "news")["key_facts"] == []


def test_no_call_for_evergreen_cached_or_over_budget(monkeypatch):
    def no_http(*a, **k):
        raise AssertionError("no search call expected")
    monkeypatch.setattr(httpx, "post", no_http)
    assert web_research.search("How does RAG work?", "evergreen") == []
    topic = "UPI numbers 2026 cache test"
    cache.put(cache.key_of("web-search", "recent", topic.lower()), {"pages": PAGES}, __import__("datetime").timedelta(minutes=5))
    assert web_research.search(topic, "recent") == PAGES
    monkeypatch.setattr(limits, "over_budget", lambda user_id: True)
    assert web_research.search("Something new in 2026 that is not cached", "recent") == []


def test_a_search_records_its_cost(monkeypatch):
    spent = []
    monkeypatch.setattr(limits, "over_budget", lambda user_id: False)
    monkeypatch.setattr(limits, "record_spend", lambda user_id, cost: spent.append(cost))
    monkeypatch.setattr(web_research, "get_settings", lambda: type("S", (), {"openrouter_api_key": "k"})())

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"usage": {"cost": 0.0073}, "choices": [{"message": {"annotations": [
                {"url_citation": {"url": "https://rbi.org.in/x", "title": "RBI", "content": "The repo rate is 5.5 percent."}}]}}]}
    monkeypatch.setattr(httpx, "post", lambda *a, **k: Reply())
    import uuid
    pages = web_research.search(f"Repo rate news today {uuid.uuid4().hex}", "news")
    assert spent == [pytest.approx(0.0073)] and pages[0]["domain"] == "rbi.org.in"


def test_library_numbers_skip_the_second_site_rule():
    lib = {"id": "L1", "url": "library://Notes", "title": "Notes", "domain": "Notes", "content": "Our team grew to 42 people in 2026."}
    f = fact(number="42", source_id="L1", quote="Our team grew to 42 people in 2026.")
    assert len(web_research.verify({"key_facts": [f]}, [lib], "news")["key_facts"]) == 1
