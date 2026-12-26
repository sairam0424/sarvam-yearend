"""The say-back check: which words of a line speech to text picked up."""

import http.client
import json
import unittest
import urllib.parse

from sayafterme import guard, heard, sarvam
from sayafterme.sarvam import SarvamError
from sayafterme.word_match import word_matches

from .test_public import ORIGIN, PublicTestCase
from .test_sarvam import KEY, FakeSend
from .test_server import FakeClient, ServerTestCase

LINE = "I cooked paneer for the family."
SAID = "i cooked paneer for the family"


def marks(line: str, transcript: str) -> list:
    return [mark for _, mark in heard.compare(line, transcript)["words"]]


class SameWordsTests(unittest.TestCase):
    def test_every_word_said_is_picked_up_and_keeps_its_punctuation(self):
        result = heard.compare(LINE, SAID)

        self.assertTrue(result["caught"])
        self.assertEqual(
            result["words"],
            [
                [word, True]
                for word in ["I", "cooked", "paneer", "for", "the", "family."]
            ],
        )

    def test_a_skipped_word_is_the_only_one_not_picked_up(self):
        self.assertEqual(
            marks(LINE, "i cooked for the family"),
            [True, True, False, True, True, True],
        )

    def test_a_changed_word_is_the_only_one_not_picked_up(self):
        self.assertEqual(
            marks(LINE, "i burnt paneer for the family"),
            [True, False, True, True, True, True],
        )

    def test_one_heard_word_is_not_counted_twice(self):
        self.assertEqual(marks("very very good", "very good").count(True), 2)

    def test_the_order_of_the_words_matters(self):
        self.assertEqual(
            marks("the match stopped for rain", "the rain stopped for match"),
            [True, False, True, True, False],
        )


class NothingCaughtTests(unittest.TestCase):
    def assertNothingCaught(self, line, transcript):
        result = heard.compare(line, transcript)

        self.assertFalse(result["caught"], transcript)
        self.assertEqual({mark for _, mark in result["words"]}, {None}, transcript)

    def test_silence(self):
        self.assertNothingCaught(LINE, "")

    def test_a_different_sentence(self):
        self.assertNothingCaught(LINE, "what time does the train leave tomorrow")

    def test_fewer_than_a_third_of_the_words(self):
        self.assertNothingCaught(LINE, "the weather")

    def test_a_noise_written_as_a_filler(self):
        self.assertNothingCaught(LINE, "hmm")


class IndianSpellingTests(unittest.TestCase):
    """The same word, written the two ways each script allows."""

    def assertAllPickedUp(self, line, transcript):
        self.assertEqual(set(marks(line, transcript)), {True}, f"{line} / {transcript}")

    def test_hindi_words_stay_whole(self):
        result = heard.compare("मैंने आज पनीर बनाया।", "मैंने आज पनीर बनाया")

        self.assertEqual(len(result["words"]), 4)
        self.assertEqual({mark for _, mark in result["words"]}, {True})

    def test_half_nasal_and_anusvara(self):
        self.assertAllPickedUp("सबको पसन्द आया", "सबको पसंद आया")
        self.assertAllPickedUp("अम्बर और ठण्ड", "अंबर और ठंड")

    def test_chandrabindu_and_anusvara(self):
        self.assertAllPickedUp("पाँच लोग आए", "पांच लोग आए")

    def test_nukta(self):
        self.assertAllPickedUp("ज़रूर चलो", "जरूर चलो")

    def test_malayalam_chillu(self):
        # U+0D7B against na + virama + zero-width joiner.
        self.assertAllPickedUp("അവ\u0d7b വന്നു", "അവ\u0d28\u0d4d\u200d വന്നു")

    def test_gurmukhi_tippi_and_bindi(self):
        self.assertAllPickedUp("\u0a2a\u0a70\u0a1c ਲੋਕ", "\u0a2a\u0a02\u0a1c ਲੋਕ")

    def test_tamil_without_the_full_stop(self):
        self.assertAllPickedUp("நன்றாக இருந்தது.", "நன்றாக இருந்தது")

    def test_digits_of_either_script(self):
        self.assertAllPickedUp("मेरे पास ४ किताबें हैं", "मेरे पास 4 किताबें हैं")

    def test_a_word_heard_in_two_parts(self):
        self.assertAllPickedUp("my weekend went well", "my week end went well")

    def test_two_words_heard_as_one(self):
        self.assertAllPickedUp("the ice cream was good", "the icecream was good")


class CannotCheckTests(unittest.TestCase):
    """Differences in writing must never be shown as words the person missed."""

    def mark_of(self, word, line, transcript):
        return dict(heard.compare(line, transcript)["words"])[word]

    def test_a_number_written_as_digits(self):
        self.assertIsNot(
            self.mark_of("four", "I read four books", "i read 4 books"), False
        )
        self.assertIsNot(
            self.mark_of("20", "I walked 20 minutes", "i walked twenty minutes"), False
        )

    def test_an_english_word_written_in_the_other_script(self):
        self.assertIsNot(
            self.mark_of("app", "मुझे यह app पसंद है", "मुझे यह ऐप पसंद है"), False
        )

    def test_a_contraction_heard_in_full(self):
        self.assertIsNot(
            self.mark_of("I'm", "I'm happy with it", "i am happy with it"), False
        )

    def test_a_curly_apostrophe_is_the_same_word(self):
        self.assertIs(
            self.mark_of("I’m", "I’m happy with it", "I'm happy with it"), True
        )

    def test_a_dash_is_not_a_word(self):
        self.assertIsNone(self.mark_of("—", "Rain — again today", "rain again today"))


class WritingDifferenceTests(unittest.TestCase):
    """Each came out of the review: a mark that would have wronged the person."""

    def assertAllPickedUp(self, line, transcript):
        self.assertEqual(set(marks(line, transcript)), {True}, f"{line} / {transcript}")

    def test_hindi_words_written_with_or_without_ya(self):
        self.assertAllPickedUp("वह घर गई।", "वह घर गयी")
        self.assertAllPickedUp("मेरे लिए नए जूते", "मेरे लिये नये जूते")

    def test_ya_at_the_start_of_a_word_is_its_own_sound(self):
        self.assertEqual(marks("ये घर मेरा है", "ए घर मेरा है"), [False, True, True, True])

    def test_bengali_long_and_short_vowels_sound_the_same(self):
        self.assertAllPickedUp("বেশি তৈরি করেছি", "বেশী তৈরী করেছি")

    def test_another_script_is_excused_beside_a_changed_neighbour(self):
        # Which heard word stands for which cannot be told, so neither is accused.
        self.assertEqual(
            marks("मेरा gym routine अच्छा है।", "मेरा जिम routines अच्छा है"),
            [True, None, None, True, True],
        )

    def test_a_decimal_is_not_the_number_without_its_point(self):
        for number, line, transcript in (
            ("2.5", "I walked 2.5 km today.", "i walked 25 km today"),
            ("25", "I walked 25 km today.", "i walked 2.5 km today"),
            ("5:30", "I came at 5:30 today.", "i came at 530 today"),
        ):
            result = heard.compare(line, transcript)
            self.assertIsNot(dict(result["words"])[number], True, line)

    def test_a_thousands_comma_does_not_change_a_number(self):
        self.assertAllPickedUp("It costs 1,00,000 rupees.", "it costs 100000 rupees")
        self.assertAllPickedUp("It costs 1000 rupees.", "it costs 1,000 rupees")

    def test_a_skipped_number_or_short_form_is_a_miss(self):
        self.assertIs(marks("I walked 20 km today.", "i walked km today")[2], False)
        self.assertIs(marks("I don't like the rain.", "i like the rain")[1], False)

    def test_a_short_form_heard_for_two_words_is_not_a_miss(self):
        self.assertEqual(
            marks("I am very happy today.", "i'm very happy today"),
            [None, None, True, True, True],
        )


class NotTooForgivingTests(unittest.TestCase):
    """Each came out of the second review: a real miss that was let through."""

    def test_short_words_one_vowel_apart_are_different_words(self):
        for line, transcript in (
            ("कल मिलते हैं", "काल मिलते हैं"),
            ("मन लगता है", "मान लगता है"),
            ("பால் வேண்டும் இன்று", "பல் வேண்டும் இன்று"),
        ):
            self.assertEqual(marks(line, transcript), [False, True, True], line)

    def test_one_odd_word_does_not_excuse_a_whole_stretch(self):
        for line, transcript, expected in (
            (
                "Tell me what you think today",
                "tell me I'm tired today",
                [True, True, False, False, False, True],
            ),
            (
                "आज मैंने बहुत अच्छा खाना बनाया",
                "आज मैंने pizza मंगाया बनाया",
                [True, True, False, False, False, True],
            ),
            (
                "I walked along the quiet river today",
                "i walked 5 today",
                [True, True, False, False, False, False, True],
            ),
        ):
            self.assertEqual(marks(line, transcript), expected, line)

    def test_quote_marks_do_not_make_a_short_form(self):
        self.assertIs(marks("I felt ‘calm’ all day", "i felt angry all day")[2], False)

    def test_a_symbol_is_not_a_word(self):
        result = heard.compare("Today was lovely ❤️", "today was lovely")

        self.assertEqual(result["words"][-1], ["❤️", None])

    def test_initials_written_with_dots_are_one_word(self):
        self.assertEqual(
            set(marks("I paid by U.P.I. today", "i paid by upi today")), {True}
        )


class NearSpellingTests(unittest.TestCase):
    """Both Tamil pairs came back from real Sarvam round trips of the app's own lines."""

    def test_a_doubled_letter_is_not_shown_as_a_miss(self):
        self.assertEqual(
            marks("இன்று பனீர் சமைத்தேன்", "இன்று பன்னீர் சமைத்தேன்"),
            [True, None, True],
        )

    def test_two_near_spellings_in_a_row(self):
        self.assertEqual(
            marks("நான் முறையா பனீர் செய்தேன்", "நான் முறையாக பன்னீர் செய்தேன்"),
            [True, None, None, True],
        )

    def test_another_word_in_the_same_script_is_still_a_miss(self):
        self.assertEqual(
            marks("நான் பனீர் சமைத்தேன்", "நான் சாதம் சமைத்தேன்"),
            [True, False, True],
        )

    def test_a_changed_ending_that_changes_who_is_meant_is_a_miss(self):
        self.assertEqual(
            marks("वह रोज़ पढ़ता है", "वह रोज़ पढ़ती है"), [True, True, False, True]
        )

    def test_english_is_held_to_its_spelling(self):
        self.assertEqual(marks("I walked home", "i walk home"), [True, False, True])


class WordMatchTests(unittest.TestCase):
    def test_the_same_word_matches_and_another_does_not(self):
        self.assertTrue(word_matches("paneer", "paneer"))
        self.assertFalse(word_matches("paneer", "dinner"))


class TranscribeLanguageTests(unittest.TestCase):
    def test_a_known_language_is_sent_and_numbers_stay_as_transcribe_writes_them(self):
        send = FakeSend({"transcript": "x", "language_code": "ta-IN"})

        sarvam.SarvamClient(KEY, send).transcribe(b"x", "audio/webm", "ta-IN")

        body = send.calls[0]["body"]
        self.assertIn(b'name="language_code"\r\n\r\nta-IN\r\n', body)
        self.assertIn(b'name="mode"\r\n\r\ntranscribe\r\n', body)

    def test_the_mode_asked_for_is_the_one_sent(self):
        send = FakeSend({"transcript": "x", "language_code": "en-IN"})

        sarvam.SarvamClient(KEY, send).transcribe(
            b"x", "audio/webm", "en-IN", "verbatim"
        )

        self.assertIn(b'name="mode"\r\n\r\nverbatim\r\n', send.calls[0]["body"])


class SayBackClient(FakeClient):
    def __init__(self):
        super().__init__()
        self.transcript = (SAID, "en-IN")
        self.asked = []

    def transcribe(self, audio, content_type, language="unknown", mode="transcribe"):
        self.asked.append((audio, content_type, language, mode))
        return super().transcribe(audio, content_type)


def line_header(line: str) -> str:
    return urllib.parse.quote(line, safe="")


class HeardServerTests(ServerTestCase):
    def setUp(self):
        super().setUp()
        self.client = SayBackClient()
        self.server.client = self.client

    def say(
        self,
        line=LINE,
        language="en-IN",
        body=b"AUDIO",
        content_type="audio/webm;codecs=opus",
        origin=None,
        header=None,
    ):
        headers = {
            "Content-Type": content_type,
            "Origin": origin or f"http://{self.host}",
            "X-Line": line_header(line) if header is None else header,
        }
        response, reply = self.request(
            "POST", f"/api/heard?language={language}", body, headers
        )
        return response.status, json.loads(reply)

    def test_says_which_words_were_picked_up(self):
        status, data = self.say()

        self.assertEqual(status, 200)
        self.assertEqual(data["transcript"], SAID)
        self.assertTrue(data["caught"])
        self.assertEqual(data["words"][-1], ["family.", True])
        self.assertEqual(
            self.client.asked, [(b"AUDIO", "audio/webm", "en-IN", "verbatim")]
        )

    def test_a_line_with_digits_is_heard_with_digits(self):
        for line, language in (
            ("I walked 20 minutes.", "en-IN"),
            ("मेरे पास ४ किताबें हैं", "hi-IN"),
        ):
            self.say(line=line, language=language)

        self.assertEqual([call[3] for call in self.client.asked], ["transcribe"] * 2)

    def test_a_line_in_another_script_arrives_whole(self):
        self.client.transcript = ("आज पनीर बनाया", "hi-IN")

        _, data = self.say(line="आज पनीर बनाया।", language="hi-IN")

        self.assertEqual([word for word, _ in data["words"]], ["आज", "पनीर", "बनाया।"])

    def test_silence_is_an_answer_not_an_error(self):
        self.client.transcript = ("", None)

        status, data = self.say()

        self.assertEqual(status, 200)
        self.assertFalse(data["caught"])

    def test_bad_requests_never_reach_sarvam(self):
        for expected, changes in (
            (400, {"line": ""}),
            (400, {"line": "   "}),
            (400, {"line": "a" * 201}),
            (400, {"header": "%ff%fe"}),
            (400, {"header": "caf\xe9"}),
            (400, {"language": "fr-FR"}),
            (400, {"language": ""}),
            (400, {"body": b""}),
            (415, {"content_type": "text/plain"}),
            (403, {"origin": "https://evil.example"}),
        ):
            status, data = self.say(**changes)
            self.assertEqual(status, expected, changes)
            self.assertIn("error", data)

        self.assertEqual(self.client.asked, [])

    def test_an_upload_over_one_megabyte_is_refused(self):
        line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(line.close)
        line.putrequest("POST", "/api/heard?language=en-IN")
        line.putheader("Content-Type", "audio/webm")
        line.putheader("Content-Length", str(1024 * 1024 + 1))
        line.endheaders()

        self.assertEqual(line.getresponse().status, 413)

    def test_a_sarvam_failure_is_passed_on(self):
        self.client.error = SarvamError("Credits have run out.")

        with self.assertLogs("sayafterme", "ERROR"):
            status, data = self.say()

        self.assertEqual((status, data), (502, {"error": "Credits have run out."}))

    def test_the_page_offers_the_check_and_serves_its_script(self):
        _, page = self.request("GET", "/")
        response, script = self.request("GET", "/check.js")

        self.assertIn(b'id="check"', page)
        self.assertIn(b'src="/check.js"', page)
        self.assertEqual(response.status, 200)
        self.assertIn(b"/api/heard", script)


class PublicSayBackTests(PublicTestCase):
    def setUp(self):
        super().setUp()
        self.client = SayBackClient()
        self.server.client = self.client

    def say(self, line, token, **headers):
        sent = {"X-Line": line_header(line), "Origin": ORIGIN, **headers}
        if token is not None:
            sent["X-Token"] = token
        response, reply = self.post(
            "/api/heard?language=en-IN", b"AUDIO", "audio/webm", **sent
        )
        return response.status, json.loads(reply)

    def written(self):
        """Lines the server itself wrote, with their tokens."""
        self.client.transcript = ("I cooked dinner", "en-IN")
        data = json.loads(self.record()[1])
        self.client.transcript = (SAID, "en-IN")
        self.client.asked.clear()
        return data

    def test_checks_only_a_line_it_wrote(self):
        data = self.written()

        for line, token in (
            (data["lines"][0], None),
            (data["lines"][0], "0" * 64),
            ("transcribe my own recording", data["tokens"][0]),
        ):
            self.assertEqual(self.say(line, token)[0], 403, line)

        self.assertEqual(self.client.asked, [])
        self.assertEqual(self.say(data["lines"][0], data["tokens"][0])[0], 200)

    def test_the_check_is_charged_to_the_counter(self):
        data = self.written()

        self.say(data["lines"][0], data["tokens"][0])

        self.assertEqual(
            self.counter.values["sayafterme:total"],
            guard.RECORDING_COST + guard.HEARD_COST,
        )

    def test_the_charge_covers_the_longest_clip_sarvam_accepts(self):
        # 30 seconds at Rs 0.49 a minute, plus 18% tax, in millionths of a credit.
        self.assertGreaterEqual(guard.HEARD_COST, 289_100)

    def test_one_visitor_is_limited(self):
        data = self.written()
        line, token = data["lines"][0], data["tokens"][0]

        statuses = [self.say(line, token)[0] for _ in range(13)]

        self.assertEqual(statuses, [200] * 12 + [429])
        self.assertEqual(len(self.client.asked), 12)

    def test_the_log_holds_neither_the_line_nor_what_was_heard(self):
        data = self.written()
        self.server.quiet = False

        with self.assertLogs("sayafterme", "INFO") as logged:
            self.say(data["lines"][0], data["tokens"][0])

        everything = "\n".join(logged.output)
        self.assertIn("POST /api/heard 200", everything)
        self.assertIn(f"reserved={guard.HEARD_COST}", everything)
        for private in ("paneer", data["tokens"][0], "language="):
            self.assertNotIn(private, everything)


if __name__ == "__main__":
    unittest.main()
