"""The limits on the public copy, tested without a network or a real counter."""

import io
import json
import unittest
import urllib.error
from unittest import mock

from sayafterme import guard

CREDIT = guard.MICRO


class FakeCounter:
    """Stands in for the Redis counter: add and return the new total."""

    def __init__(self):
        self.values = {}
        self.expiries = {}
        self.broken = False
        self.calls = 0

    def add(self, key, amount, expire_seconds=None):
        if self.broken:
            raise guard.StoreError("down")
        self.calls += 1
        self.values[key] = self.values.get(key, 0) + amount
        if expire_seconds:
            self.expiries[key] = expire_seconds
        return self.values[key]


class Clock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def make_guard(counter=None, daily=100, total=400, clock=None, **extra):
    clock = clock or Clock()
    return guard.Guard(
        counter or FakeCounter(),
        daily * CREDIT,
        total * CREDIT,
        clock=clock,
        monotonic=clock,
        **extra,
    )


def run(limits, kind="lines", visitor="203.0.113.1", cost=1):
    with limits.spend(kind, visitor, cost):
        pass


def refusal(test, limits, **wanted):
    with test.assertRaises(guard.Refused) as caught:
        run(limits, **wanted)
    return caught.exception


class RateTests(unittest.TestCase):
    def test_one_visitor_gets_three_recordings_a_minute(self):
        clock = Clock()
        limits = make_guard(clock=clock)
        for _ in range(3):
            run(limits)

        self.assertEqual(refusal(self, limits).status, 429)

        clock.now += 61
        run(limits)

    def test_one_visitor_gets_ten_recordings_a_day(self):
        clock = Clock()
        limits = make_guard(clock=clock)
        for _ in range(10):
            run(limits)
            clock.now += 61

        self.assertIn("today", refusal(self, limits).message)

    def test_one_visitor_gets_twelve_voice_lines_a_minute(self):
        limits = make_guard()
        for _ in range(12):
            run(limits, kind="speak")

        self.assertEqual(refusal(self, limits, kind="speak").status, 429)

    def test_all_visitors_together_are_limited_too(self):
        limits = make_guard()
        for number in range(10):
            run(limits, visitor=f"198.51.100.{number}")

        self.assertEqual(refusal(self, limits, visitor="192.0.2.9").status, 429)

    def test_a_refused_call_costs_nothing_and_uses_up_no_turn(self):
        counter, clock = FakeCounter(), Clock()
        limits = make_guard(counter, clock=clock)
        for _ in range(3):
            run(limits, cost=5)
        for _ in range(20):
            refusal(self, limits, cost=5)

        self.assertEqual(counter.values["sayafterme:total"], 15)
        clock.now += 61
        for _ in range(3):
            run(limits, cost=5)


class BudgetTests(unittest.TestCase):
    def test_every_call_is_counted_for_the_day_and_for_ever(self):
        counter = FakeCounter()
        run(make_guard(counter, clock=Clock(0)), cost=7)

        self.assertEqual(
            counter.values,
            {"sayafterme:day:1970-01-01": 7, "sayafterme:total": 7},
        )
        self.assertIn("sayafterme:day:1970-01-01", counter.expiries)
        self.assertNotIn("sayafterme:total", counter.expiries)

    def test_nothing_is_done_past_the_daily_cap(self):
        limits = make_guard(daily=1)
        run(limits, cost=CREDIT)
        done = []

        with self.assertRaises(guard.Refused) as caught:
            with limits.spend("lines", "203.0.113.2", 1):
                done.append(True)

        self.assertEqual(done, [])
        self.assertIn("Today's free limit", caught.exception.message)

    def test_refusals_for_today_do_not_eat_the_total(self):
        counter = FakeCounter()
        limits = make_guard(counter, daily=1)
        run(limits, cost=CREDIT)
        for number in range(5):
            refusal(self, limits, visitor=f"198.51.100.{number}", cost=CREDIT)

        self.assertEqual(counter.values["sayafterme:total"], CREDIT)

    def test_nothing_is_done_past_the_total_cap(self):
        clock = Clock()
        limits = make_guard(daily=100, total=2, clock=clock)
        run(limits, cost=CREDIT)
        clock.now += 86400
        run(limits, cost=CREDIT)
        clock.now += 86400

        self.assertIn("run it yourself", refusal(self, limits, cost=CREDIT).message)

    def test_no_counter_means_no_spending(self):
        counter = FakeCounter()
        counter.broken = True

        with self.assertLogs("sayafterme", "ERROR") as logged:
            refused = refusal(self, make_guard(counter))

        self.assertEqual(refused.status, 503)
        self.assertIn("spending counter failed", logged.output[0])

    def test_only_so_many_calls_run_at_once(self):
        limits = make_guard(slots=1, slot_wait=0)
        with limits.spend("lines", "203.0.113.1", 1):
            self.assertEqual(refusal(self, limits, visitor="192.0.2.1").status, 503)

        run(limits, visitor="192.0.2.1")

    def test_a_failed_call_gives_its_slot_back(self):
        limits = make_guard(slots=1, slot_wait=0)
        with self.assertRaises(RuntimeError):
            with limits.spend("lines", "203.0.113.1", 1):
                raise RuntimeError("boom")

        run(limits, visitor="192.0.2.1")


class RefusedByACapTests(unittest.TestCase):
    def test_a_call_refused_for_today_is_not_charged(self):
        counter = FakeCounter()
        limits = make_guard(counter, daily=1, clock=Clock(0))
        run(limits, cost=CREDIT)
        refusal(self, limits, visitor="192.0.2.1", cost=CREDIT)

        self.assertEqual(counter.values["sayafterme:day:1970-01-01"], CREDIT)
        self.assertEqual(counter.values["sayafterme:total"], CREDIT)

    def test_a_call_refused_by_the_total_is_not_charged_so_raising_it_reopens(self):
        counter, clock = FakeCounter(), Clock(0)
        limits = make_guard(counter, total=1, clock=clock)
        run(limits, cost=CREDIT)
        clock.now += 86400
        refusal(self, limits, cost=CREDIT)

        self.assertEqual(counter.values["sayafterme:total"], CREDIT)
        self.assertEqual(counter.values["sayafterme:day:1970-01-02"], 0)
        run(make_guard(counter, total=2, clock=clock), cost=CREDIT)

    def test_once_used_up_the_counter_is_left_alone(self):
        counter, clock = FakeCounter(), Clock(0)
        limits = make_guard(counter, daily=1, clock=clock)
        run(limits, cost=CREDIT)
        refusal(self, limits, visitor="192.0.2.1", cost=CREDIT)
        asked = counter.calls

        again = refusal(self, limits, visitor="192.0.2.2", cost=CREDIT)

        self.assertIn("Today's free limit", again.message)
        self.assertEqual(counter.calls, asked)
        clock.now += 86400
        run(limits, cost=CREDIT)


class StatedLimitTests(unittest.TestCase):
    """The numbers the README promises, written out so a slip in one of them shows."""

    def test_the_prices(self):
        self.assertEqual(guard.RECORDING_COST, 400_000)
        self.assertEqual(guard.SPEECH_COST_PER_CHAR, 2_500)

    def test_one_visitor_gets_forty_voice_lines_a_day(self):
        clock = Clock()
        limits = make_guard(clock=clock)
        for _ in range(40):
            run(limits, kind="speak")
            clock.now += 10

        self.assertIn("today", refusal(self, limits, kind="speak").message)

    def test_all_visitors_get_forty_voice_lines_a_minute(self):
        limits = make_guard()
        for number in range(40):
            run(limits, kind="speak", visitor=f"198.51.100.{number}")

        refused = refusal(self, limits, kind="speak", visitor="192.0.2.9")

        self.assertIn("Many people", refused.message)

    def test_reading_aids_are_priced_like_speech(self):
        self.assertEqual(guard.READING_COST_PER_CHAR, 2_500)

    def test_one_visitor_gets_sixteen_reading_aids_a_minute(self):
        limits = make_guard()
        for _ in range(16):
            run(limits, kind="reading")

        self.assertIn("Wait a minute", refusal(self, limits, kind="reading").message)

    def test_reading_aids_and_line_writing_fit_sarvams_sixty_chat_calls_a_minute(self):
        lines_together = guard.RATES["lines"][1][0]
        reading_together = guard.RATES["reading"][1][0]
        # A recording can ask the chat model twice.
        self.assertLessEqual(2 * lines_together + reading_together, 60)

        limits = make_guard()
        for number in range(40):
            run(limits, kind="reading", visitor=f"198.51.100.{number}")

        refused = refusal(self, limits, kind="reading", visitor="192.0.2.9")

        self.assertIn("Many people", refused.message)

    def test_eight_calls_at_once(self):
        limits = make_guard(slot_wait=0)
        for number in range(8):
            call = limits.spend("speak", f"198.51.100.{number}", 1)
            call.__enter__()
            self.addCleanup(call.__exit__, None, None, None)

        refused = refusal(self, limits, kind="speak", visitor="192.0.2.9")

        self.assertEqual(refused.status, 503)


class SigningTests(unittest.TestCase):
    def test_a_line_the_server_signed_is_accepted(self):
        limits = make_guard()
        token = limits.sign("नमस्ते", "hi-IN")

        self.assertTrue(limits.signed(token, "नमस्ते", "hi-IN"))

    def test_anything_else_is_not(self):
        limits = make_guard()
        token = limits.sign("hello", "en-IN")

        for wrong in (
            (token, "hello!", "en-IN"),
            (token, "hello", "hi-IN"),
            (make_guard().sign("hello", "en-IN"), "hello", "en-IN"),
            (None, "hello", "en-IN"),
            (5, "hello", "en-IN"),
            ("नमस्ते", "hello", "en-IN"),
            ("\ud800", "hello", "en-IN"),
            (token, "\ud800", "en-IN"),
        ):
            self.assertFalse(limits.signed(*wrong), repr(wrong))


class VisitorTests(unittest.TestCase):
    def test_the_proxy_header_names_the_visitor(self):
        self.assertEqual(
            guard.visitor_address("203.0.113.7", "10.0.0.1"), "203.0.113.7"
        )

    def test_a_missing_or_odd_header_falls_back_to_the_connection(self):
        for header in ("", "nonsense", "203.0.113.7, 10.1.1.1"):
            self.assertEqual(guard.visitor_address(header, "10.0.0.1"), "10.0.0.1")

    def test_one_household_of_ipv6_addresses_counts_as_one_visitor(self):
        first = guard.visitor_address("2001:db8:1:2::1", "10.0.0.1")
        second = guard.visitor_address("2001:db8:1:2:ffff::9", "10.0.0.1")

        self.assertEqual(first, second)

    def test_an_ipv4_address_in_ipv6_dress_stays_one_visitor_each(self):
        self.assertNotEqual(
            guard.visitor_address("::ffff:203.0.113.7", "10.0.0.1"),
            guard.visitor_address("::ffff:203.0.113.8", "10.0.0.1"),
        )


class CounterTests(unittest.TestCase):
    def counter(self, reply):
        self.sent = []

        def send(url, body, headers, timeout):
            self.sent.append((url, json.loads(body), headers))
            if isinstance(reply, Exception):
                raise reply
            return reply

        return guard.UpstashCounter("https://db.example.upstash.io", "tok", send)

    def test_adds_through_the_pipeline_endpoint(self):
        counter = self.counter(b'[{"result": 12}, {"result": 1}]')

        self.assertEqual(counter.add("k", 5, expire_seconds=60), 12)

        url, commands, headers = self.sent[0]
        self.assertEqual(url, "https://db.example.upstash.io/pipeline")
        self.assertEqual(commands, [["INCRBY", "k", "5"], ["EXPIRE", "k", "60"]])
        self.assertEqual(headers["Authorization"].split(), ["Bearer", "tok"])

    def test_every_kind_of_bad_answer_is_a_store_error(self):
        unauthorised = urllib.error.HTTPError(
            "https://db.example.upstash.io", 401, "no", {}, io.BytesIO(b"")
        )
        for reply in (
            b'[{"error": "ERR wrong type"}]',
            b'{"error": "nope"}',
            b"not json",
            b"[]",
            b'[{"result": "OK"}]',
            OSError("unreachable"),
            unauthorised,
        ):
            with self.subTest(reply=reply):
                with self.assertRaises(guard.StoreError):
                    self.counter(reply).add("k", 5)


class SendingTests(unittest.TestCase):
    def test_the_token_cannot_follow_a_redirect(self):
        with mock.patch.object(guard.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b"[]"
            guard.post_once(
                "https://db.example.upstash.io", b"[]", {"Authorization": "x"}, 5
            )

        request = urlopen.call_args[0][0]
        self.assertEqual(request.unredirected_hdrs, {"Authorization": "x"})
        self.assertNotIn("Authorization", request.headers)


class SetupTests(unittest.TestCase):
    SETTINGS = {
        "RENDER_EXTERNAL_HOSTNAME": "demo.onrender.com",
        "UPSTASH_REDIS_REST_URL": "https://db.example.upstash.io/",
        "UPSTASH_REDIS_REST_TOKEN": "tok",
    }

    def test_not_public_without_a_public_host_name(self):
        self.assertIsNone(guard.site_from({}))

    def test_a_public_copy_answers_to_its_host_over_https(self):
        site = guard.site_from(self.SETTINGS)

        self.assertEqual(site.host, "demo.onrender.com")
        self.assertEqual(site.origin, "https://demo.onrender.com")
        self.assertEqual(site.guard.daily_cap, 100 * CREDIT)
        self.assertEqual(site.guard.total_cap, 400 * CREDIT)

    def test_the_caps_can_be_changed(self):
        site = guard.site_from(
            {**self.SETTINGS, "DAILY_CAP_CREDITS": "5", "TOTAL_CAP_CREDITS": "9"}
        )

        self.assertEqual(site.guard.daily_cap, 5 * CREDIT)
        self.assertEqual(site.guard.total_cap, 9 * CREDIT)

    def test_will_not_start_without_a_working_counter_setting(self):
        for change in (
            {"UPSTASH_REDIS_REST_URL": ""},
            {"UPSTASH_REDIS_REST_URL": "http://db.example.upstash.io"},
            {"UPSTASH_REDIS_REST_TOKEN": ""},
            {"DAILY_CAP_CREDITS": "lots"},
            {"TOTAL_CAP_CREDITS": "-1"},
        ):
            with self.subTest(change=change):
                with self.assertRaises(guard.SetupError) as caught:
                    guard.site_from({**self.SETTINGS, **change})
                self.assertIn(next(iter(change)), str(caught.exception))


if __name__ == "__main__":
    unittest.main()
