import asyncio

import httpx
import pytest

from app.discovery.retry import fetch_with_retry


def test_fetch_with_retry_returns_result_on_first_success():
    async def _check():
        calls = {"n": 0}

        async def fetch_fn():
            calls["n"] += 1
            return "ok"

        result = await fetch_with_retry(fetch_fn, source_name="Test", max_attempts=3, base_delay_seconds=0)
        assert result == "ok"
        assert calls["n"] == 1

    asyncio.run(_check())


def test_fetch_with_retry_retries_on_timeout_then_succeeds():
    async def _check():
        calls = {"n": 0}

        async def fetch_fn():
            calls["n"] += 1
            if calls["n"] < 3:
                raise httpx.TimeoutException("timed out")
            return "ok"

        result = await fetch_with_retry(fetch_fn, source_name="Test", max_attempts=3, base_delay_seconds=0)
        assert result == "ok"
        assert calls["n"] == 3

    asyncio.run(_check())


def test_fetch_with_retry_gives_up_after_max_attempts():
    async def _check():
        calls = {"n": 0}

        async def fetch_fn():
            calls["n"] += 1
            raise httpx.ConnectError("connection refused")

        with pytest.raises(httpx.ConnectError):
            await fetch_with_retry(fetch_fn, source_name="Test", max_attempts=3, base_delay_seconds=0)
        assert calls["n"] == 3

    asyncio.run(_check())


def test_fetch_with_retry_retries_on_429_and_5xx():
    async def _check():
        request = httpx.Request("GET", "https://example.test")

        calls = {"n": 0}

        async def fetch_fn():
            calls["n"] += 1
            if calls["n"] == 1:
                response = httpx.Response(429, request=request)
                raise httpx.HTTPStatusError("rate limited", request=request, response=response)
            return "ok"

        result = await fetch_with_retry(fetch_fn, source_name="Test", max_attempts=3, base_delay_seconds=0)
        assert result == "ok"
        assert calls["n"] == 2

    asyncio.run(_check())


def test_fetch_with_retry_never_retries_non_transient_errors():
    async def _check():
        request = httpx.Request("GET", "https://example.test")
        response = httpx.Response(404, request=request)

        calls = {"n": 0}

        async def fetch_fn():
            calls["n"] += 1
            raise httpx.HTTPStatusError("not found", request=request, response=response)

        with pytest.raises(httpx.HTTPStatusError):
            await fetch_with_retry(fetch_fn, source_name="Test", max_attempts=3, base_delay_seconds=0)
        # A 404 is never going to change on retry - must fail fast, on the first attempt.
        assert calls["n"] == 1

    asyncio.run(_check())


def test_fetch_with_retry_never_retries_value_errors():
    async def _check():
        calls = {"n": 0}

        async def fetch_fn():
            calls["n"] += 1
            raise ValueError("malformed response shape")

        with pytest.raises(ValueError):
            await fetch_with_retry(fetch_fn, source_name="Test", max_attempts=3, base_delay_seconds=0)
        assert calls["n"] == 1

    asyncio.run(_check())
