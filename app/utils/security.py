"""
Lightweight security helpers: rate limiting, client IP resolution, and validation.
Uses Redis automatically when connected, with a thread-safe in-memory fallback.
"""

from collections import deque
import re
import threading
import time

from flask import current_app, request

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def is_valid_email(value):
    return bool(value and len(value) <= 150 and EMAIL_RE.match(value))


def get_client_ip():
    if current_app.config.get("TRUST_PROXY_HEADERS"):
        forwarded = request.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


class RateLimiter:
    """Thread-safe sliding-window rate limiter (Redis optional, RAM fallback)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._buckets = {}  # {key: deque[timestamps]}
        self._last_cleanup = time.monotonic()

    def _cleanup(self, now, max_age=1800.0):
        if (now - self._last_cleanup) < 60.0:
            return
        self._last_cleanup = now
        stale = [k for k, dq in self._buckets.items() if not dq or (now - dq[-1]) > max_age]
        for k in stale:
            self._buckets.pop(k, None)

    def _redis_hit(self, redis_client, key, limit, window_sec):
        rkey = f"rl:{key}"
        pipe = redis_client.pipeline(transaction=True)
        pipe.incr(rkey)
        pipe.expire(rkey, int(window_sec), nx=True)
        count, _ = pipe.execute()
        return int(count) <= limit

    def _redis_blocked(self, redis_client, key, limit):
        raw = redis_client.get(f"rl:{key}")
        return raw is not None and int(raw) >= limit

    def is_limited(self, key, limit, window_sec, redis_client=None):
        """Return True if key has already reached `limit` within `window_sec`."""
        if redis_client is not None:
            try:
                return self._redis_blocked(redis_client, key, limit)
            except Exception:
                pass

        now = time.monotonic()
        cutoff = now - window_sec
        with self._lock:
            self._cleanup(now)
            dq = self._buckets.get(key)
            if not dq:
                return False
            while dq and dq[0] <= cutoff:
                dq.popleft()
            return len(dq) >= limit

    def hit(self, key, limit, window_sec, redis_client=None):
        """Record one event and return True if allowed, False if rate-limited."""
        if redis_client is not None:
            try:
                return self._redis_hit(redis_client, key, limit, window_sec)
            except Exception:
                pass

        now = time.monotonic()
        cutoff = now - window_sec
        with self._lock:
            self._cleanup(now)
            dq = self._buckets.setdefault(key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                return False
            dq.append(now)
            return True

    def reset(self, key, redis_client=None):
        if redis_client is not None:
            try:
                redis_client.delete(f"rl:{key}")
            except Exception:
                pass
        with self._lock:
            self._buckets.pop(key, None)


rate_limiter = RateLimiter()
