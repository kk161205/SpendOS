"""Paces Groq calls so that they stay inside the free tier's per-model limits.

Every LLM call in a process goes through here, whichever node or analysis it
belongs to. A call waits its turn instead of being sent and refused.
"""

import asyncio
import time
from collections import deque
from contextlib import asynccontextmanager

WINDOW_SECONDS = 60.0


class ModelRateLimiter:
    """One call at a time, within a request and a token budget per minute."""

    def __init__(self, requests_per_minute: int, tokens_per_minute: int,
                 clock=time.monotonic, sleep=asyncio.sleep):
        self.requests_per_minute = requests_per_minute
        self.tokens_per_minute = tokens_per_minute
        self._clock = clock
        self._sleep = sleep
        self._lock = asyncio.Lock()
        self._calls: deque[list] = deque()  # [sent at, tokens]

    def _wait_needed(self, tokens: int) -> float:
        now = self._clock()
        while self._calls and now - self._calls[0][0] >= WINDOW_SECONDS:
            self._calls.popleft()

        requests, used = len(self._calls), sum(t for _, t in self._calls)
        # Find how many of the oldest calls must leave the window first. A call
        # larger than the whole budget goes out once the window is empty.
        wait = 0.0
        for sent_at, spent in self._calls:
            if requests < self.requests_per_minute and used + tokens <= self.tokens_per_minute:
                break
            wait = sent_at + WINDOW_SECONDS - now
            requests -= 1
            used -= spent
        return wait

    @asynccontextmanager
    async def slot(self, estimated_tokens: int):
        """Wait for room, then yield the call's record. Set record[1] to the real usage."""
        async with self._lock:
            while (wait := self._wait_needed(estimated_tokens)) > 0:
                await self._sleep(wait)
            record = [self._clock(), estimated_tokens]
            self._calls.append(record)
            yield record
