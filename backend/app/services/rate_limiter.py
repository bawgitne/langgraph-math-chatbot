"""Per-IP rate limiter using a sliding window of timestamps."""

import time
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class RateLimitEntry:
    """Per-IP rate limit tracking using a sliding window of request timestamps."""

    request_timestamps: list[float] = field(default_factory=list)

    def is_rate_limited(self, max_requests: int = 20, window_seconds: int = 60) -> bool:
        """Check if this entry has exceeded the rate limit.

        Removes expired timestamps outside the sliding window before checking.

        Args:
            max_requests: Maximum number of requests allowed in the window.
            window_seconds: Size of the sliding window in seconds.

        Returns:
            True if the number of requests in the window >= max_requests.
        """
        now = time.time()
        # Remove timestamps outside the sliding window
        self.request_timestamps = [
            ts for ts in self.request_timestamps if now - ts < window_seconds
        ]
        return len(self.request_timestamps) >= max_requests

    def record_request(self) -> None:
        """Record a new request timestamp."""
        self.request_timestamps.append(time.time())


class RateLimiter:
    """Per-IP rate limiter with configurable sliding window.

    Tracks request timestamps per IP address and enforces a maximum
    number of requests within a sliding time window.

    Default configuration: 20 requests per minute per IP (60-second window).
    """

    def __init__(
        self, max_requests: int = 20, window_seconds: int = 60
    ) -> None:
        """Initialize the rate limiter.

        Args:
            max_requests: Maximum requests allowed per IP within the window.
            window_seconds: Sliding window duration in seconds.
        """
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._entries: dict[str, RateLimitEntry] = defaultdict(RateLimitEntry)

    def is_rate_limited(self, ip: str) -> bool:
        """Check if the given IP address is currently rate limited.

        Cleans up expired timestamps from the sliding window before checking.

        Args:
            ip: The client IP address to check.

        Returns:
            True if the IP has exceeded the rate limit.
        """
        entry = self._entries[ip]
        return entry.is_rate_limited(self.max_requests, self.window_seconds)

    def record_request(self, ip: str) -> None:
        """Record a request from the given IP address.

        Args:
            ip: The client IP address making the request.
        """
        entry = self._entries[ip]
        entry.record_request()

    def reset(self) -> None:
        """Reset all rate limit tracking data. Useful for testing."""
        self._entries.clear()
