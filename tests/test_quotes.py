import json
import unittest
from unittest.mock import patch

from simplepomodoro.quotes import (
    MAX_QUOTE_CHARACTERS,
    MAX_RESPONSE_BYTES,
    OFFLINE_QUOTES,
    REQUEST_TIMEOUT_SECONDS,
    CompletionQuotes,
    Quote,
    fetch_quote,
)


class QuoteFetchTests(unittest.TestCase):
    def setUp(self):
        connection = self.enterContext(patch("simplepomodoro.quotes.HTTPSConnection"))
        self.connection_factory = connection
        self.connection = connection.return_value
        self.response = self.connection.getresponse.return_value.__enter__.return_value
        self.response.status = 200

    def test_reads_plain_text_from_fixed_https_endpoint(self):
        self.response.read.return_value = json.dumps([
            {"q": "  A place to\n start. ", "a": "Example Author", "h": "<blockquote>Ignored</blockquote>"},
        ]).encode()
        self.assertEqual(fetch_quote(), Quote("A place to start.", "Example Author"))
        self.connection_factory.assert_called_once_with("zenquotes.io", timeout=REQUEST_TIMEOUT_SECONDS)
        self.connection.request.assert_called_once_with("GET", "/api/random", headers={"Accept": "application/json"})
        self.response.read.assert_called_once_with(MAX_RESPONSE_BYTES + 1)
        self.connection.close.assert_called_once()

    def test_falls_back_when_server_is_unreachable_or_returns_an_error(self):
        self.response.status = 429
        self.assertIsNone(fetch_quote())
        self.response.read.assert_not_called()
        self.connection.request.side_effect = TimeoutError
        self.assertIsNone(fetch_quote())

    def test_rejects_malformed_and_unsuitable_payloads(self):
        for contents in (
            b"not-json",
            b"x" * (MAX_RESPONSE_BYTES + 1),
            b'{"q":"A quote","a":"An author"}',
            b'[{"q":9,"a":"An author"}]',
            b'[{"q":"Too <b>bold</b>","a":"An author"}]',
            b'[{"q":"A quote","a":"  "}]',
            b'[{"q":"A quote","a":"Bad\\u0000author"}]',
            json.dumps([{"q": "x" * (MAX_QUOTE_CHARACTERS + 1), "a": "An author"}]).encode(),
        ):
            with self.subTest(contents=contents[:40]):
                self.response.read.return_value = contents
                self.assertIsNone(fetch_quote())


class CompletionQuotesTests(unittest.TestCase):
    def test_prefetch_and_consume_without_waiting(self):
        quotes = CompletionQuotes()
        online = Quote("A quote worth keeping.", "Example Author")
        with (
            patch("simplepomodoro.quotes.Thread") as thread,
            patch("simplepomodoro.quotes.fetch_quote", return_value=online) as fetch,
            patch("simplepomodoro.quotes.time.monotonic", return_value=0) as clock,
        ):
            quotes.prefetch()
            thread.return_value.start.assert_called_once()
            self.assertTrue(thread.call_args.kwargs["daemon"])
            fetch.assert_not_called()
            self.assertIn(quotes.take().text, OFFLINE_QUOTES)

            clock.return_value = 31
            quotes.prefetch()
            thread.assert_called_once()  # The first fetch is still pending.
            thread.call_args.kwargs["target"]()
            fetch.assert_called_once()
            quotes.prefetch()
            thread.assert_called_once()  # A quote is ready.
            self.assertEqual(quotes.take(), online)
            self.assertIn(quotes.take().text, OFFLINE_QUOTES)

            quotes.prefetch()
            self.assertEqual(thread.call_count, 2)

    def test_retry_respects_interval_after_failure(self):
        quotes = CompletionQuotes()
        with (
            patch("simplepomodoro.quotes.Thread") as thread,
            patch("simplepomodoro.quotes.fetch_quote", return_value=None),
            patch("simplepomodoro.quotes.time.monotonic", return_value=0) as clock,
        ):
            quotes.prefetch()
            thread.call_args.kwargs["target"]()
            self.assertIn(quotes.take().text, OFFLINE_QUOTES)

            clock.return_value = 29
            quotes.prefetch()
            thread.assert_called_once()
            clock.return_value = 30
            quotes.prefetch()
            self.assertEqual(thread.call_count, 2)
