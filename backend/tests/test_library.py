import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.services import library, web_research
from tests.auth_helpers import auth_header, make_token

client = TestClient(app)
WORDS = ["upi", "payments", "bank", "rag", "retrieval", "model", "kerala", "monsoon"]


def fake_embed(texts, task):
    """A bag-of-words vector over WORDS: similar texts get similar vectors, no API call."""
    return [[float(t.lower().count(w)) + 0.01 for w in WORDS] for t in texts]


def test_chunks_respect_the_size_and_keep_sentences():
    body = "\n\n".join(["Short paragraph."] * 3 + ["A long sentence about payments. " * 80])
    parts = library.chunks(body)
    assert all(len(p) <= library.CHUNK_CHARS for p in parts) and parts[0].startswith("Short paragraph.\nShort")
    assert all(p.endswith(".") for p in parts[1:])


def test_library_api_add_search_delete_and_research_pages(monkeypatch):
    monkeypatch.setattr(library, "embed", fake_embed)
    headers = auth_header(make_token(sub=f"user_{uuid.uuid4().hex[:8]}"))
    upi = "UPI moves payments between bank accounts in seconds. " * 6 + "UPI handled 21.7 billion payments in January 2026."
    rag = "Retrieval augmented generation lets a model read documents before it answers. " * 6
    for title, text in (("UPI notes", upi), ("RAG notes", rag)):
        r = client.post("/api/v1/library/text", json={"title": title, "text": text}, headers=headers)
        assert r.status_code == 201, r.text
    docs = client.get("/api/v1/library", headers=headers).json()
    assert {d["title"] for d in docs} == {"UPI notes", "RAG notes"}

    hits = client.get("/api/v1/library/search", params={"q": "how do UPI payments work"}, headers=headers).json()
    assert hits[0]["doc"] == "UPI notes"

    # Research reads library chunks as L1, L2, ... and a quoted number survives verification.
    from app.db.session import SessionLocal
    from app.models.library import LibraryDoc
    with SessionLocal() as db:
        owner = db.get(LibraryDoc, uuid.UUID(docs[0]["id"])).owner_id
        pages = library.pages(db, owner, "UPI payments in 2026")
    assert pages[0]["id"] == "L1" and pages[0]["title"] == "UPI notes"
    fact = {"fact": "UPI volume", "number": "21.7", "source": "UPI notes", "confidence": "high", "source_id": "L1",
            "quote": "UPI handled 21.7 billion payments in January 2026."}
    assert web_research.verify({"key_facts": [fact]}, pages, "evergreen")["key_facts"][0]["source_url"] == "library://UPI notes"

    other = auth_header(make_token(sub=f"user_{uuid.uuid4().hex[:8]}"))
    assert client.delete(f"/api/v1/library/{docs[0]['id']}", headers=other).status_code == 404  # not theirs
    assert client.get("/api/v1/library", headers=other).json() == []
    assert client.delete(f"/api/v1/library/{docs[0]['id']}", headers=headers).status_code == 204
    assert len(client.get("/api/v1/library", headers=headers).json()) == 1
