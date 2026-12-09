"""Bounded in-process login failure throttle.

State lives in this process only. Production must therefore run a single
uvicorn worker (or accept that limits are per worker). Checking never creates
entries; only failures do, and the store is an LRU capped at
``MAX_TRACKED_KEYS`` so memory stays bounded under key-spraying attacks.
"""

import math
import time
from collections import OrderedDict, deque
from collections.abc import Callable

MAX_TRACKED_KEYS = 10_000
WINDOW_SECONDS = 300
MAX_FAILURES = 5


class LoginThrottle:
    """Sliding-window failure counter keyed by arbitrary strings."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = MAX_TRACKED_KEYS,
        window: float = WINDOW_SECONDS,
        max_failures: int = MAX_FAILURES,
    ) -> None:
        self._clock = clock
        self._max_keys = max_keys
        self._window = window
        self._max_failures = max_failures
        self._failures: OrderedDict[str, deque[float]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._failures)

    def reset(self) -> None:
        """Forget everything (tests)."""
        self._failures.clear()

    def _live(self, key: str) -> deque[float] | None:
        attempts = self._failures.get(key)
        if attempts is None:
            return None
        cutoff = self._clock() - self._window
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        if not attempts:
            del self._failures[key]
            return None
        return attempts

    def retry_after(self, *keys: str) -> int:
        """Seconds until a blocked key frees up; 0 when none is blocked."""
        wait = 0
        for key in keys:
            attempts = self._live(key)
            if attempts is not None and len(attempts) >= self._max_failures:
                remaining = attempts[0] + self._window - self._clock()
                wait = max(wait, math.ceil(remaining))
        return max(wait, 1) if wait else 0

    def record_failure(self, *keys: str) -> None:
        """Record one failure per key, evicting the least recently used keys."""
        now = self._clock()
        for key in keys:
            attempts = self._live(key)
            if attempts is None:
                attempts = deque()
                self._failures[key] = attempts
            attempts.append(now)
            self._failures.move_to_end(key)
        while len(self._failures) > self._max_keys:
            self._failures.popitem(last=False)

    def clear(self, key: str) -> None:
        """Drop a key (successful login)."""
        self._failures.pop(key, None)


login_throttle = LoginThrottle()
