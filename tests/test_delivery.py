"""How a line was said: its length, its long pauses and the filler sounds added to it."""

import json
import unittest

from sayafterme import heard, sarvam

from .test_sarvam import KEY, FakeSend


def timed(*words):
    """(text, start, end) for each "text@start-end"."""
    found = []
    for word in words:
        text, _, times = word.partition("@")
        start, _, end = times.partition("-")
        found.append((text, float(start), float(end)))
    return tuple(found)


class DeliveryTests(unittest.TestCase):
    def test_the_time_from_the_first_word_to_the_last(self):
        said = timed("I@0.4-0.6", "cooked@0.6-1.1", "dal@1.2-1.9")

        found = heard.delivery("I cooked dal.", said)

        self.assertEqual(found["seconds"], 1.5)

    def test_only_a_long_silence_is_a_pause(self):
        said = timed("I@0-0.2", "cooked@1.0-1.4", "dal@3.0-3.4")

        found = heard.delivery("I cooked dal.", said)

        self.assertEqual((found["pauses"], found["longest_pause"]), (1, 1.6))

    def test_no_long_silence_no_pause(self):
        said = timed("I@0-0.2", "cooked@0.3-0.6", "dal@0.7-1.0")

        found = heard.delivery("I cooked dal.", said)

        self.assertEqual((found["pauses"], found["longest_pause"]), (0, 0))

    def test_counts_the_sounds_added_to_the_line(self):
        said = timed("um@0-0.2", "I@0.3-0.4", "um@0.5-0.7", "cooked@0.8-1", "dal@1.1-1.4")

        found = heard.delivery("I cooked dal.", said)

        self.assertEqual(found["fillers"], {"um": 2})

    def test_a_filler_the_line_itself_has_is_not_counted(self):
        said = timed("I@0-0.2", "like@0.3-0.5", "like@0.6-0.8", "dal@0.9-1.2")

        found = heard.delivery("I like dal.", said)

        self.assertEqual(found["fillers"], {"like": 1})

    def test_a_two_word_filler_counts_once(self):
        said = timed("you@0-0.2", "know@0.2-0.4", "I@0.5-0.6", "cooked@0.7-1.0")

        found = heard.delivery("I cooked.", said)

        self.assertEqual(found["fillers"], {"you know": 1})

    def test_counts_hindi_hesitation_sounds_and_punctuation_is_ignored(self):
        said = timed("उम,@0-0.3", "आज@0.4-0.6", "खाना@0.7-1.0", "बनाया।@1.1-1.5")

        found = heard.delivery("आज खाना बनाया।", said)

        self.assertEqual(found["fillers"], {"उम": 1})

    def test_an_untimed_word_is_not_a_pause(self):
        said = (("I", 0.0, 0.3), ("cooked", None, None), ("dal", 2.0, 2.4))

        found = heard.delivery("I cooked dal.", said)

        self.assertEqual((found["pauses"], found["seconds"]), (0, 2.4))

    def test_an_untimed_first_or_last_word_gives_no_length(self):
        said = (("um", None, None), ("I", 0.2, 0.4), ("cooked", 0.5, 0.9))

        found = heard.delivery("I cooked.", said)

        self.assertEqual((found["seconds"], found["fillers"]), (0, {"um": 1}))

    def test_says_nothing_without_the_times_of_two_words(self):
        self.assertIsNone(heard.delivery("I cooked dal.", ()))
        self.assertIsNone(heard.delivery("I cooked dal.", timed("I@0-0.2")))


class WordTimeTests(unittest.TestCase):
    def reply(self, **extra):
        return FakeSend({"transcript": "hi there", "language_code": "en-IN", **extra})

    def test_asks_for_the_time_of_each_word(self):
        send = self.reply()

        sarvam.SarvamClient(KEY, send).transcribe(b"x", "audio/webm", "en-IN")

        self.assertIn(
            b'name="timestamp_granularity"\r\n\r\nword\r\n', send.calls[0]["body"]
        )

    def test_the_times_come_with_the_words_and_the_language(self):
        words = [{"text": "hi", "start": 0.1, "end": 0.4}]

        reply = sarvam.SarvamClient(KEY, self.reply(words=words)).transcribe(
            b"x", "audio/webm"
        )

        self.assertEqual(reply, ("hi there", "en-IN"))
        self.assertEqual(reply.words, (("hi", 0.1, 0.4),))

    def test_a_word_without_times_is_kept_and_nonsense_is_left_out(self):
        words = [
            {"text": "hi", "start": None, "end": None},
            {"text": 3, "start": 0, "end": 1},
            "there",
            {"text": "you", "start": True, "end": float("nan")},
        ]

        reply = sarvam.SarvamClient(KEY, self.reply(words=words)).transcribe(
            b"x", "audio/webm"
        )

        self.assertEqual(reply.words, (("hi", None, None), ("you", None, None)))

    def test_a_reply_without_times_still_gives_the_words(self):
        for extra in ({}, {"words": None}, {"words": "no"}):
            reply = sarvam.SarvamClient(KEY, self.reply(**extra)).transcribe(
                b"x", "audio/webm"
            )

            self.assertEqual((reply, reply.words), (("hi there", "en-IN"), ()))


if __name__ == "__main__":
    unittest.main()
