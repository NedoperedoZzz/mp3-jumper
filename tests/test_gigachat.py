import ssl

import httpx
import pytest

from app import llm
from app.metadata import format_prompt_metadata


@pytest.fixture
def gigachat(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gigachat")
    monkeypatch.setenv("GIGACHAT_AUTH_KEY", "example")
    monkeypatch.delenv("GIGACHAT_MODEL", raising=False)
    monkeypatch.setattr(llm, "_gigachat_cache", {"token": None, "expires_at": 0.0})


def test_gigachat_native_api_and_cached_token(gigachat, mocker):
    post = mocker.patch("app.llm.httpx.post")
    auth = mocker.Mock()
    auth.json.return_value = {"access_token": "demo"}
    chat = mocker.Mock()
    chat.json.return_value = {"choices": [{"message": {"content": "«Шёлковый дождь»"}}]}
    post.side_effect = [auth, chat, chat]
    for _ in range(2):
        assert llm.generate_mix_title("Test Track") == "Шёлковый дождь"
    assert post.call_count == 3
    oauth, call, _ = post.call_args_list
    assert oauth.kwargs["data"]["scope"] == "GIGACHAT_API_PERS"
    assert call.args[0] == "https://api.giga.chat/v1/chat/completions"
    assert call.kwargs["headers"]["Authorization"] == "Bearer demo"
    assert (
        call.kwargs["json"]["model"] == llm.llm_status()["model"] == "GigaChat-3-Ultra"
    )
    assert all(
        c.kwargs["verify"].verify_mode == ssl.CERT_REQUIRED for c in (oauth, call)
    )
    assert "example" not in str(llm.llm_status())


def test_auth_error_does_not_expose_provider_body(gigachat, mocker):
    req = httpx.Request("POST", "https://example.com")
    res = httpx.Response(401, text="hidden details", request=req)
    mocker.patch("app.llm.httpx.post", return_value=res)
    with pytest.raises(llm.LLMUnavailable) as err:
        llm.generate_mix_title("demo")
    assert "401" in str(err.value)
    assert "hidden details" not in str(err.value)


def test_unconfigured_gigachat(gigachat, monkeypatch):
    monkeypatch.delenv("GIGACHAT_AUTH_KEY")
    assert not llm.llm_status()["configured"]
    with pytest.raises(llm.LLMUnavailable):
        llm.generate_mix_title("demo")


def test_metadata_is_bounded():
    tags = [{"title": "Title" * 300, "artist": "Artist\nName"}] * 21
    lines = format_prompt_metadata(tags).splitlines()
    assert len(lines) == 21
    assert all(len(line) < 200 for line in lines)
