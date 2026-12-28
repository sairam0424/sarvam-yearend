"""The public copy asks for its own front page so a free host does not put it to sleep."""

import contextlib
import datetime
import io
import os
import sys
import threading
import unittest
import urllib.error
from unittest import mock

import app
from sayafterme import keep_awake

HOST = "say.example.test"
PUBLIC = {
    "SARVAM_API_KEY": "fake-key-value",
    "RENDER_EXTERNAL_HOSTNAME": HOST,
    "UPSTASH_REDIS_REST_URL": "https://db.example.upstash.io",
    "UPSTASH_REDIS_REST_TOKEN": "tok",
}
FAR = datetime.date(2999, 1, 1)


class Reply:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class Ticks:
    """Stands in for the stop event: lets `count` waits pass, then says stop."""

    def __init__(self, count):
        self.left = count
        self.waited = []

    def wait(self, seconds):
        self.waited.append(seconds)
        self.left -= 1
        return self.left < 0


class AskTests(unittest.TestCase):
    def test_asks_for_the_front_page_with_head(self):
        sent = []

        def opener(request, timeout):
            sent.append((request.get_method(), request.full_url, timeout > 0))
            return Reply()

        self.assertTrue(keep_awake.ask(f"https://{HOST}/", opener))
        self.assertEqual(sent, [("HEAD", f"https://{HOST}/", True)])

    def test_an_unanswered_request_is_not_an_error(self):
        def opener(request, timeout):
            raise urllib.error.URLError("no route")

        self.assertFalse(keep_awake.ask(f"https://{HOST}/", opener))


class RunTests(unittest.TestCase):
    def test_asks_inside_renders_fifteen_minutes_until_told_to_stop(self):
        asked, ticks = [], Ticks(3)

        keep_awake.run("u", ticks, FAR, ask=lambda url: asked.append(url) or True)

        self.assertEqual(asked, ["u", "u", "u"])
        self.assertLess(max(ticks.waited), 15 * 60)

    def test_a_failed_request_does_not_end_it(self):
        asked = []

        keep_awake.run("u", Ticks(2), FAR, ask=lambda url: asked.append(url) and False)

        self.assertEqual(len(asked), 2)

    def test_stops_after_the_last_day(self):
        asked = []
        last = datetime.date(2027, 1, 31)

        keep_awake.run(
            "u",
            Ticks(5),
            last,
            today=lambda: datetime.date(2027, 2, 1),
            ask=lambda url: asked.append(url) or True,
        )

        self.assertEqual(asked, [])


class LastDayTests(unittest.TestCase):
    def test_ends_in_mid_january_unless_told_otherwise(self):
        self.assertEqual(keep_awake.last_day({}), datetime.date(2027, 1, 15))
        self.assertEqual(
            keep_awake.last_day({"KEEP_AWAKE_UNTIL": " 2027-01-20 "}),
            datetime.date(2027, 1, 20),
        )

    def test_a_badly_written_date_is_ignored_and_said_so(self):
        with self.assertLogs("sayafterme", "WARNING"):
            last = keep_awake.last_day({"KEEP_AWAKE_UNTIL": "soon"})

        self.assertEqual(last, datetime.date(2027, 1, 15))


class StartTests(unittest.TestCase):
    def test_asks_its_own_https_address(self):
        called = threading.Event()
        seen = []

        def run(url, stop, until):
            seen.append((url, until))
            called.set()

        with mock.patch.object(keep_awake, "run", run):
            stop = keep_awake.start(HOST, {})

        self.assertTrue(called.wait(5))
        self.assertEqual(seen, [(f"https://{HOST}/", datetime.date(2027, 1, 15))])
        stop.set()

    def start_app(self, settings):
        started = []

        class Stopped:
            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                pass

        def start(host, environ):
            started.append((host, threading.Event()))
            return started[-1][1]

        with mock.patch.dict(os.environ, settings, clear=True):
            with mock.patch.object(
                app.server, "create_server", lambda *a, **k: Stopped()
            ):
                with mock.patch.object(app.logging, "basicConfig"):
                    with mock.patch.object(app.keep_awake, "start", start):
                        with mock.patch.object(sys, "argv", ["app.py"]):
                            with contextlib.redirect_stdout(io.StringIO()):
                                self.assertEqual(app.main(), 0)
        return started

    def test_the_public_copy_keeps_itself_awake_and_stops_when_it_stops(self):
        started = self.start_app(PUBLIC)

        self.assertEqual([host for host, _ in started], [HOST])
        self.assertTrue(started[0][1].is_set())

    def test_a_persons_own_computer_does_not(self):
        self.assertEqual(self.start_app({"SARVAM_API_KEY": "fake-key-value"}), [])


if __name__ == "__main__":
    unittest.main()
