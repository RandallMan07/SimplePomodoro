"""Random completion quotes with an offline fallback."""
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
import json
import random
from threading import Lock, Thread
import time


ZENQUOTES_HOST = "zenquotes.io"
ZENQUOTES_URL = f"https://{ZENQUOTES_HOST}/"
REQUEST_TIMEOUT_SECONDS = 3
MIN_REQUEST_INTERVAL_SECONDS = 30
MAX_RESPONSE_BYTES = 8192
MAX_QUOTE_CHARACTERS = 140
OFFLINE_QUOTES = (
    "A small step taken today makes tomorrow's starting point a little closer.",
    "There is room to rest between one good effort and the next.",
    "You practiced showing up today. That counts.",
    "Let the next thing you do be something kind to yourself.",
    "A little time with your full attention is worth keeping.",
    "Close the books knowing a question may make more sense tomorrow.",
    "Give what you learned a quiet moment to settle.",
    "You made time for something that mattered to you.",
)


@dataclass(frozen=True)
class Quote:
    text: str
    author: str = ""


def _plain_text(value, max_length):
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    # Notification servers disagree on whether a body supports markup.
    if len(text) > max_length or not text.isprintable() or any(char in text for char in "<>&"):
        return ""
    return text


def fetch_quote():
    """Fetch one plain-text quote over HTTPS, or return None on failure."""
    try:
        with closing(HTTPSConnection(ZENQUOTES_HOST, timeout=REQUEST_TIMEOUT_SECONDS)) as connection:
            connection.request("GET", "/api/random", headers={"Accept": "application/json"})
            with connection.getresponse() as response:
                if response.status != 200:
                    return None
                contents = response.read(MAX_RESPONSE_BYTES + 1)
        if len(contents) > MAX_RESPONSE_BYTES:
            return None
        data = json.loads(contents)
    except (HTTPException, OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
        return None
    text = _plain_text(data[0].get("q"), MAX_QUOTE_CHARACTERS)
    author = _plain_text(data[0].get("a"), 80)
    return Quote(text, author) if text and author else None


class CompletionQuotes:
    """Keep one quote ready so the desktop notification never waits on I/O."""

    def __init__(self):
        self._lock = Lock()
        self._ready_quote = None
        self._in_flight = False
        self._next_request_seconds = None

    def prefetch(self):
        now_seconds = time.monotonic()
        with self._lock:
            if self._ready_quote is not None or self._in_flight:
                return
            if self._next_request_seconds is not None and now_seconds < self._next_request_seconds:
                return
            self._next_request_seconds = now_seconds + MIN_REQUEST_INTERVAL_SECONDS
            self._in_flight = True
        try:
            Thread(target=self._fetch, daemon=True).start()
        except RuntimeError:
            with self._lock:
                self._in_flight = False

    def _fetch(self):
        quote = None
        try:
            quote = fetch_quote()
        finally:
            with self._lock:
                self._ready_quote = quote
                self._in_flight = False

    def take(self):
        with self._lock:
            quote = self._ready_quote
            self._ready_quote = None
        return quote if quote is not None else Quote(random.choice(OFFLINE_QUOTES))
