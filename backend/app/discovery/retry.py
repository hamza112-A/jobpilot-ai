"""Retry-with-backoff for transient source fetch failures (Phase 6,
Part D). An adapter's `fetch` still raises on any failure exactly as
before - this only decides whether to call it again before giving up,
and only for failure modes that are usually transient (timeouts,
connection errors, HTTP 429 or 5xx). Anything else (a 404, a malformed
response shape) is never retried, since calling again wouldn't change
the outcome. Backoff between attempts also acts as this project's
basic rate-limiting behavior on a source that's actively throttling
us (429), rather than hammering it immediately again.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
BASE_DELAY_SECONDS = 1.0

T = TypeVar("T")


def _is_transient(exc: Exception) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.ConnectError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        return status == 429 or status >= 500
    return False


async def fetch_with_retry(
    fetch_fn: Callable[[], Awaitable[T]],
    *,
    source_name: str,
    max_attempts: int = MAX_ATTEMPTS,
    base_delay_seconds: float = BASE_DELAY_SECONDS,
) -> T:
    """Calls the given zero-arg async callable, retrying with
    exponential backoff only on a transient failure, up to
    max_attempts total attempts. Re-raises the final exception
    unchanged if every attempt fails, so the caller's existing error
    handling/recording is unaffected."""
    attempt = 1
    while True:
        try:
            return await fetch_fn()
        except Exception as exc:  # noqa: BLE001 - deliberately broad: classify, then re-raise or retry
            if attempt >= max_attempts or not _is_transient(exc):
                raise
            delay = base_delay_seconds * (2 ** (attempt - 1))
            logger.warning(
                "Source %s fetch attempt %d/%d failed (%s); retrying in %.1fs",
                source_name,
                attempt,
                max_attempts,
                exc,
                delay,
            )
            await asyncio.sleep(delay)
            attempt += 1
