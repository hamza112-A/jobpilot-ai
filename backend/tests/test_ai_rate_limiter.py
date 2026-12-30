"""Unit tests for app.ai.rate_limiter - the client-side Groq throttle."""

import asyncio
import time

from app.ai.rate_limiter import wait_for_slot


def test_wait_for_slot_delays_a_second_call_within_the_interval():
    async def _check():
        start = time.monotonic()
        await wait_for_slot(0.2)
        await wait_for_slot(0.2)
        elapsed = time.monotonic() - start
        assert elapsed >= 0.2

    asyncio.run(_check())


def test_wait_for_slot_does_not_delay_when_interval_is_zero():
    async def _check():
        start = time.monotonic()
        await wait_for_slot(0.0)
        await wait_for_slot(0.0)
        elapsed = time.monotonic() - start
        assert elapsed < 0.1

    asyncio.run(_check())
