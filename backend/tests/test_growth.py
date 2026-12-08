"""Social posts and topic ideas: prompt inputs and how replies are cleaned. No real AI."""

from types import SimpleNamespace

import pytest

from app.services import growth


class Fake:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def generate_json(self, prompt, schema, thinking=None, models=None):
        self.prompts.append(prompt)
        return self.reply


PROJECT = SimpleNamespace(title="How RAG works", topic="RAG", language="hi", duration_seconds=60)
CONTENT = {"scenes": [{"narration": "Your chatbot is guessing."}, {"narration": "RAG looks it up first."}]}


def test_social_posts_one_per_platform_in_order_with_clean_hashtags():
    fake = Fake({"posts": [
        {"platform": "linkedin", "title": "ignored", "text": "A post.", "hashtags": ["AI", "#ai", "RAG search", "#LLM"]},
        {"platform": "youtube", "title": "Why chatbots guess", "text": "Desc.", "hashtags": []},
        {"platform": "youtube", "title": "dupe", "text": "Second youtube post.", "hashtags": []},
        {"platform": "tiktok", "title": "", "text": "Unknown platform.", "hashtags": []},
        {"platform": "instagram", "title": "", "text": "  ", "hashtags": []},
    ]})
    posts = growth.social_posts(fake, PROJECT, CONTENT)
    assert [p["platform"] for p in posts] == ["youtube", "linkedin"]  # empty instagram text dropped
    assert posts[0]["title"] == "Why chatbots guess" and posts[1]["title"] == ""
    assert posts[1]["hashtags"] == ["#AI", "#RAGsearch", "#LLM"]
    assert "RAG looks it up first." in fake.prompts[0] and "Hindi" in fake.prompts[0]


def test_social_posts_need_a_script():
    with pytest.raises(ValueError):
        growth.social_posts(Fake({}), PROJECT, {"scenes": []})


def test_ideas_skip_what_was_made_and_dedupe():
    made = [SimpleNamespace(title="How RAG works", topic="RAG"), SimpleNamespace(title="Untitled video", topic="")]
    fake = Fake({"ideas": [{"topic": "How RAG works", "why": "repeat"}, {"topic": "What is an embedding?", "why": "next step"},
                           {"topic": "what is an embedding?", "why": "dupe"}, {"topic": "", "why": "empty"}]})
    ideas = growth.next_topics(fake, made, "en")
    assert ideas == [{"topic": "What is an embedding?", "why": "next step"}]
    assert "How RAG works" in fake.prompts[0] and "Untitled video" not in fake.prompts[0]
