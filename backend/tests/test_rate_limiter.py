"""Unit tests for the per-IP rate limiter."""

import time
from unittest.mock import patch

from app.services.rate_limiter import RateLimitEntry, RateLimiter


class TestRateLimitEntry:
    """Tests for the RateLimitEntry dataclass."""

    def test_not_rate_limited_when_empty(self):
        entry = RateLimitEntry()
        assert entry.is_rate_limited() is False

    def test_not_rate_limited_below_threshold(self):
        entry = RateLimitEntry()
        now = time.time()
        entry.request_timestamps = [now - i for i in range(19)]
        assert entry.is_rate_limited() is False

    def test_rate_limited_at_threshold(self):
        entry = RateLimitEntry()
        now = time.time()
        entry.request_timestamps = [now - i for i in range(20)]
        assert entry.is_rate_limited() is True

    def test_expired_timestamps_removed(self):
        entry = RateLimitEntry()
        now = time.time()
        # All timestamps are older than 60 seconds
        entry.request_timestamps = [now - 61 for _ in range(25)]
        assert entry.is_rate_limited() is False
        assert len(entry.request_timestamps) == 0

    def test_record_request_adds_timestamp(self):
        entry = RateLimitEntry()
        assert len(entry.request_timestamps) == 0
        entry.record_request()
        assert len(entry.request_timestamps) == 1

    def test_sliding_window_mixed_timestamps(self):
        entry = RateLimitEntry()
        now = time.time()
        # 10 expired + 15 valid = only 15 in window (below 20)
        entry.request_timestamps = [now - 70 for _ in range(10)] + [
            now - i for i in range(15)
        ]
        assert entry.is_rate_limited() is False
        # After cleanup, only 15 remain
        assert len(entry.request_timestamps) == 15


class TestRateLimiter:
    """Tests for the RateLimiter class."""

    def test_new_ip_not_rate_limited(self):
        limiter = RateLimiter()
        assert limiter.is_rate_limited("192.168.1.1") is False

    def test_ip_rate_limited_after_max_requests(self):
        limiter = RateLimiter(max_requests=5, window_seconds=60)
        ip = "10.0.0.1"
        for _ in range(5):
            limiter.record_request(ip)
        assert limiter.is_rate_limited(ip) is True

    def test_different_ips_tracked_independently(self):
        limiter = RateLimiter(max_requests=3, window_seconds=60)
        for _ in range(3):
            limiter.record_request("ip_a")
        assert limiter.is_rate_limited("ip_a") is True
        assert limiter.is_rate_limited("ip_b") is False

    def test_rate_limit_expires_after_window(self):
        limiter = RateLimiter(max_requests=2, window_seconds=10)
        ip = "10.0.0.5"

        # Simulate requests at a time in the past (> 10 seconds ago)
        now = time.time()
        entry = limiter._entries[ip]
        entry.request_timestamps = [now - 11, now - 12]

        # Should not be rate limited since timestamps are outside window
        assert limiter.is_rate_limited(ip) is False

    def test_reset_clears_all_entries(self):
        limiter = RateLimiter(max_requests=2, window_seconds=60)
        limiter.record_request("ip1")
        limiter.record_request("ip2")
        limiter.reset()
        assert limiter.is_rate_limited("ip1") is False
        assert limiter.is_rate_limited("ip2") is False

    def test_default_config_20_per_minute(self):
        limiter = RateLimiter()
        assert limiter.max_requests == 20
        assert limiter.window_seconds == 60

    def test_record_then_check_flow(self):
        limiter = RateLimiter(max_requests=3, window_seconds=60)
        ip = "client_ip"

        # First 3 requests should be allowed
        for i in range(3):
            assert limiter.is_rate_limited(ip) is False
            limiter.record_request(ip)

        # 4th request should be blocked
        assert limiter.is_rate_limited(ip) is True
