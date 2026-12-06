import httpx
from types import SimpleNamespace
from api import insights

DATA = {"metrics": {"sales": "1"}, "cards": []}
SETTINGS = SimpleNamespace(ai_base_url="https://ai.example/v1", ai_api_key="k", ai_model="m")


def run(content, monkeypatch):
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
    real = httpx.Client
    monkeypatch.setattr(insights.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    return insights.provider_explanation(SETTINGS, "How are collections?", "en", DATA)


def test_null_content_falls_back(monkeypatch):
    assert run(None, monkeypatch) is None


def test_think_block_is_removed(monkeypatch):
    assert run("<think>internal notes</think>Follow up with the largest balances first.", monkeypatch) == "Follow up with the largest balances first."


def test_unclosed_think_is_ignored(monkeypatch):
    assert run("<think>ran out of tokens", monkeypatch) is None
