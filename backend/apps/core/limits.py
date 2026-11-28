"""Limits that keep one person or one script from wearing the service down
(docs/architecture.md, Abuse limits)."""

# Open sockets per person across every workspace and tab.
SOCKETS_PER_PERSON = 20
# New socket connections per person per minute; reconnect backoff stays far below this.
CONNECTS_PER_MINUTE = 30
# Frames a socket may send per window. The client sends a ping every 25 s and typing notices
# at most every few seconds per place.
FRAMES_PER_WINDOW = 30
FRAME_WINDOW_SECONDS = 10.0
MAX_FRAME_CHARS = 4096
# Contact form messages kept per sending address per day; more get the usual answer and go.
CONTACTS_PER_ADDRESS_PER_DAY = 3
# Signed GitHub deliveries older than this are refused, and a body seen once is refused for
# longer than that, so a captured delivery can't be posted again (headers aren't signed).
WEBHOOK_MAX_AGE_DAYS = 7
WEBHOOK_SEEN_DAYS = 8


def within(
    times: list[float], now: float, *, limit: int, window: float
) -> tuple[bool, list[float]]:
    """Sliding window: whether one more event fits, and the times to keep."""
    recent = [at for at in times if at > now - window]
    if len(recent) >= limit:
        return False, recent
    return True, [*recent, now]
