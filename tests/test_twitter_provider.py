from unittest.mock import AsyncMock

import httpx
import pytest

from app.services import twitter_service as twitter


@pytest.fixture
def search(monkeypatch):
    monkeypatch.setattr(twitter.settings, "TWITTER_API_KEY", "legacy")
    monkeypatch.setattr(twitter.settings, "TWITTER_PROVIDER", "blipbird")
    monkeypatch.setattr(twitter.settings, "BLIPBIRD_API_KEY", "new")
    for obj, attr, result in [
        (twitter.social_cache, "get", None), (twitter.social_cache, "set", None),
        (twitter.db, "get_known_ids", set()), (twitter.db, "save_tweets", None),
        (twitter.db, "get_recent_tweets", []),
    ]:
        monkeypatch.setattr(obj, attr, AsyncMock(return_value=result))
    get = AsyncMock()
    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    return get


@pytest.mark.asyncio
@pytest.mark.parametrize("cursor, calls", [(True, 1), ("same", 2), (None, 1)])
async def test_pagination(search, cursor, calls):
    search.side_effect = [
        httpx.Response(200, json={"data": {"tweets": [{"id": str(i)}]},
                                  "has_next_page": True, "next_cursor": cursor})
        for i in range(calls)
    ]
    result = await twitter.TwitterService().fetch_tweets("BTC")
    assert result["count"] == calls
    assert search.await_count == calls
    for call in search.await_args_list:
        assert call.args == ("https://api.blipbird.com/twitter/tweet/advanced_search",)
        assert call.kwargs["headers"] == {"X-API-Key": "new"}
        assert call.kwargs["params"]["queryType"] == "Latest"
    if calls == 2:
        assert search.await_args.kwargs["params"]["cursor"] == cursor


@pytest.mark.asyncio
async def test_missing_blipbird_key_does_not_use_legacy_or_simulate(search, monkeypatch):
    monkeypatch.setattr(twitter.settings, "BLIPBIRD_API_KEY", None)
    with pytest.raises(RuntimeError, match="BLIPBIRD_API_KEY"):
        await twitter.TwitterService().fetch_tweets("BTC")
    search.assert_not_awaited()


@pytest.mark.asyncio
async def test_discontinued_is_not_cached_as_empty(search, monkeypatch):
    monkeypatch.setattr(twitter.settings, "TWITTER_PROVIDER", "twitterapi-io")
    search.return_value = httpx.Response(410)
    with pytest.raises(RuntimeError, match="410"):
        await twitter.TwitterService().fetch_tweets("BTC")
    assert search.await_args.kwargs["headers"] == {"X-API-Key": "legacy"}
    twitter.social_cache.set.assert_not_awaited()
