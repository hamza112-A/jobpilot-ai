"""A minimal, in-process client-side rate limiter for Groq calls
(Phase 7 Part F).

Groq's free tier enforces its own server-side rate limit (the client
already handles a 429 from that gracefully - see groq_client.py), but
nothing previously stopped this single-process app from firing several
evaluate-with-AI requests back-to-back if a user clicks multiple "AI
Evaluate" buttons in quick succession, which just wastes calls on
avoidable 429s. This enforces a minimum spacing between successive
*actual* Groq calls (cache hits never wait) - process-local only, which
is correct for this single-user, single-process MVP.
"""

import asyncio
import time

_lock = asyncio.Lock()
_last_call_at: float = 0.0


async def wait_for_slot(min_interval_seconds: float) -> None:
    global _last_call_at
    if min_interval_seconds <= 0:
        return
    async with _lock:
        now = time.monotonic()
        elapsed = now - _last_call_at
        if elapsed < min_interval_seconds:
            await asyncio.sleep(min_interval_seconds - elapsed)
        _last_call_at = time.monotonic()
