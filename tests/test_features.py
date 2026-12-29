"""A tone for the four lines, the post kit (a caption and hashtags) and the sample."""

import json
import unittest

from sayafterme import config, guard, lines, postkit, server
from sayafterme.examples import EXAMPLES

from .test_public import PublicTestCase
from .test_server import ServerTestCase

FOUR = [
    "Today I cooked dal at home.",
    "I added 2 spoons of ghee.",
    "Everyone came back for more.",
    "What did you cook today?",
]
HINDI = [
    "आज मैंने घर पर दाल बनाई।",
    "उसमें 2 चम्मच घी डाला।",
    "सबने दोबारा माँगी।",
    "आपने आज क्या बनाया?",
]
TAGS = ["#dal", "#homefood", "#cooking"]
CAPTION = "Dal at home, and everyone came back for more."
TAKES = (
    "I made tea",
    "I made tea. Mum drank it all!",
    "I went for a walk this morning and it was raining a little and then I met an old "
    "school friend near the gate.",
)


def reply(caption=CAPTION, hashtags=TAGS):
    return json.dumps({"caption": caption, "hashtags": hashtags}, ensure_ascii=False)


def accept_max_tokens(client, asked=None):
    """Let the fake client take the reply cap, and note it."""
    chat = client.chat

    def capped(messages, max_tokens=None):
        if asked is not None:
            asked.append(max_tokens)
        return chat(messages)

    client.chat = capped


class ToneMessageTests(unittest.TestCase):
    def test_there_are_three_tones(self):
        self.assertEqual(set(lines.TONES), {"fun", "calm", "hype"})

    def test_no_tone_adds_nothing(self):
        for said in TAKES:
            plain = lines.build_messages(said, "English")

            self.assertEqual(lines.build_messages(said, "English", ""), plain)
            for sentence in lines.TONES.values():
                self.assertNotIn(sentence, plain[0]["content"])

    def test_a_tone_adds_its_one_sentence_and_nothing_else(self):
        for said in TAKES:
            plain_system, plain_user = lines.build_messages(said, "English")
            for tone, sentence in lines.TONES.items():
                system, user = lines.build_messages(said, "English", tone)

                self.assertEqual(sentence.count("."), 1, tone)
                self.assertEqual(
                    system["content"].replace(f"\n{sentence}", ""),
                    plain_system["content"],
                    tone,
                )
                self.assertEqual(system["content"].count(sentence), 1, tone)
                self.assertEqual(user, plain_user, tone)

    def test_a_short_take_still_turns_into_questions_and_that_rule_comes_last(self):
        for tone, sentence in lines.TONES.items():
            system = lines.build_messages("I made tea", "English", tone)[0]["content"]

            self.assertIn("Exactly 1 of the lines may state", system, tone)
            self.assertLess(
                system.index(sentence), system.index("They said very little"), tone
            )


class ToneMarkTests(unittest.TestCase):
    """The prompt picks the words. The marks a tone is known by are put on in code."""

    SAID = [
        "I fixed my bicycle today.",
        "The chain slipped twice",
        "पर सबको पसंद आई।",
        "Did you ever fix one?",
    ]

    def test_hype_ends_every_statement_with_an_exclamation_and_leaves_questions(self):
        self.assertEqual(
            lines.apply_tone(self.SAID, "hype", "en-IN"),
            [
                "I fixed my bicycle today!",
                "The chain slipped twice!",
                "पर सबको पसंद आई!",
                "Did you ever fix one?",
            ],
        )

    def test_calm_takes_every_exclamation_out(self):
        loud = ["Oh! I fixed it!", "It rides again!!", "Good.", "Did you?"]

        self.assertEqual(
            lines.apply_tone(loud, "calm", "en-IN"),
            ["Oh, I fixed it.", "It rides again.", "Good.", "Did you?"],
        )

    def test_calm_ends_the_line_the_way_its_script_does(self):
        self.assertEqual(
            lines.apply_tone(["अरे! बन गई!"], "calm", "hi-IN"), ["अरे, बन गई।"]
        )

    def test_natural_and_fun_are_left_as_written(self):
        for tone in ("", "fun"):
            self.assertEqual(lines.apply_tone(self.SAID, tone, "en-IN"), self.SAID, tone)

    def test_the_list_given_is_not_changed(self):
        said = list(self.SAID)

        lines.apply_tone(said, "hype", "en-IN")

        self.assertEqual(said, self.SAID)

    def test_hype_never_makes_a_line_too_long_to_read_out(self):
        full = "a" * config.MAX_LINE_CHARS

        self.assertEqual(lines.apply_tone([full], "hype", "en-IN"), [full])


class ToneRequestTests(ServerTestCase):
    def test_the_tone_reaches_the_chat_model(self):
        for tone in lines.TONES:
            self.client.chats = []

            response, _ = self.post_audio(f"/api/lines?language=en-IN&tone={tone}")

            self.assertEqual(response.status, 200, tone)
            self.assertEqual(
                self.client.chats[0],
                lines.build_messages("I cooked dinner", "English", tone),
            )

    def test_no_tone_asks_as_before(self):
        for path in ("/api/lines?language=en-IN", "/api/lines?language=en-IN&tone="):
            self.client.chats = []

            self.post_audio(path)

            self.assertEqual(
                self.client.chats[0],
                lines.build_messages("I cooked dinner", "English"),
                path,
            )

    def test_the_lines_sent_back_carry_the_marks_of_the_tone(self):
        self.client.replies = [json.dumps({"lines": ["One.", "Two", "Three.", "Four?"]})]

        response, body = self.post_audio("/api/lines?language=en-IN&tone=hype")

        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(body)["lines"], ["One!", "Two!", "Three!", "Four?"])

    def test_an_unknown_tone_is_refused_before_any_call(self):
        for tone in ("angry", "FUN", "fun%20calm"):
            response, body = self.post_audio(f"/api/lines?tone={tone}")

            self.assertEqual(response.status, 400, tone)
            self.assertIn("tone", json.loads(body)["error"])
        self.assertFalse(hasattr(self.client, "heard"))
        self.assertEqual(self.client.chats, [])


class PublicToneTests(PublicTestCase):
    def test_an_unknown_tone_costs_nothing(self):
        response, _ = self.post("/api/lines?tone=angry", b"AUDIO", "audio/webm")

        self.assertEqual(response.status, 400)
        self.assertEqual(self.counter.values, {})


class PostKitMessageTests(unittest.TestCase):
    def test_names_the_language_and_fences_off_the_lines(self):
        system, user = postkit.build_messages(HINDI, "Hindi")

        self.assertEqual(system["role"], "system")
        for part in ("Hindi", "Never add", "280", '"caption"', '"hashtags"'):
            self.assertIn(part, system["content"])
        joined = "\n".join(HINDI)
        self.assertEqual(
            user, {"role": "user", "content": f"<lines>\n{joined}\n</lines>"}
        )


class PostKitParseTests(unittest.TestCase):
    def test_reads_a_caption_and_its_hashtags(self):
        found = postkit.parse(
            "```json\n" + reply("  Dal at   home! ") + "\n```", FOUR, "en-IN"
        )

        self.assertEqual(found, {"caption": "Dal at home!", "hashtags": TAGS})

    def test_takes_the_lines_own_language_with_english_words_and_hashtags(self):
        caption = "घर की दाल, ghee वाली! 2 चम्मच काफ़ी थे।"
        tags = ["#दाल", "#घरकाखाना", "#homefood", "#ghee_dal"]

        found = postkit.parse(reply(caption, tags), HINDI, "hi-IN")

        self.assertEqual(found, {"caption": caption, "hashtags": tags})

    def test_a_number_may_be_written_in_the_languages_own_digits(self):
        found = postkit.parse(
            reply("घी के २ चम्मच!", ["#दाल"] * 0 + TAGS), HINDI, "hi-IN"
        )

        self.assertEqual(found["caption"], "घी के २ चम्मच!")

    def test_refuses_a_bad_caption(self):
        for bad in (
            "",
            "   ",
            7,
            None,
            "x" * 281,
            "#dal night",
            "Ask @chef about it",
            "Recipe at https://example.com",
            "Dal for 20 people.",
            "आज की दाल",
            "Dal\u0007 night",
        ):
            with self.assertRaises(ValueError, msg=repr(bad)):
                postkit.parse(reply(bad), FOUR, "en-IN")

    def test_a_caption_of_exactly_280_characters_is_kept(self):
        found = postkit.parse(reply("x" * 280), FOUR, "en-IN")

        self.assertEqual(len(found["caption"]), 280)

    def test_an_indian_caption_cannot_be_mostly_english_or_another_script(self):
        for bad in (
            "Dal at home and everyone loved it",
            "Dal at home and everyone loved it so much today, दाल",
            "घर की दाल வீட்டு",
        ):
            with self.assertRaises(ValueError, msg=bad):
                postkit.parse(reply(bad), HINDI, "hi-IN")

    def test_refuses_bad_hashtags(self):
        for bad in (
            "#dal #food #home",
            None,
            [],
            TAGS[:2],
            ["#a1x", "#b", "#c", "#d", "#e", "#f", "#g"],
            [*TAGS[:2], "cooking"],
            [*TAGS[:2], "#home food"],
            [*TAGS[:2], "#"],
            [*TAGS[:2], "#dal-night"],
            [*TAGS[:2], "##dal"],
            [*TAGS[:2], "#" + "d" * 50],
            [*TAGS[:2], "#Dal"],
            [*TAGS[:2], "#dalfor20"],
            [*TAGS[:2], "#2"],
            [*TAGS[:2], "#வீடு"],
            [*TAGS[:2], 7],
        ):
            with self.assertRaises(ValueError, msg=repr(bad)):
                postkit.parse(reply(hashtags=bad), FOUR, "en-IN")

    def test_refuses_a_reply_that_is_not_one_json_object(self):
        for bad in ("no json here", "[1, 2]", "{}", '{"caption": "x"', "{[}"):
            with self.assertRaises(ValueError, msg=bad):
                postkit.parse(bad, FOUR, "en-IN")


class PostKitRequestTests(ServerTestCase):
    def setUp(self):
        super().setUp()
        self.asked = []
        accept_max_tokens(self.client, self.asked)

    def ask(self, content_type="application/json", payload=None, **fields):
        sent = {
            "language": "en-IN",
            "lines": [{"text": text} for text in FOUR],
            **fields,
        }
        body = json.dumps(sent if payload is None else payload).encode()
        response, answer = self.post("/api/postkit", body, content_type)
        return response.status, json.loads(answer)

    def test_gives_a_caption_and_hashtags_with_one_capped_ask(self):
        self.client.replies = [reply()]

        status, data = self.ask()

        self.assertEqual((status, data), (200, {"caption": CAPTION, "hashtags": TAGS}))
        self.assertEqual(self.client.chats, [postkit.build_messages(FOUR, "English")])
        self.assertEqual(self.asked, [postkit.MAX_TOKENS])

    def test_asks_only_once_when_the_reply_is_no_good(self):
        self.client.replies = ["not json", reply()]

        status, data = self.ask()

        self.assertEqual(status, 502)
        self.assertIn("caption", data["error"])
        self.assertEqual(len(self.client.chats), 1)

    def test_four_of_the_longest_lines_fit_even_when_escaped(self):
        self.client.replies = [reply("घर की दाल।")]
        longest = [{"text": "क" * config.MAX_LINE_CHARS, "token": "0" * 64}] * 4

        status, _ = self.ask(language="hi-IN", lines=longest)

        self.assertEqual(status, 200)

    def test_refuses_a_bad_request_without_asking(self):
        good = [{"text": text} for text in FOUR]
        for fields in (
            {"language": "fr-FR"},
            {"language": ["en-IN"]},
            {"lines": good[:3]},
            {"lines": [*good, good[0]]},
            {"lines": "abcd"},
            {"lines": FOUR},
            {"lines": [*good[:3], {"text": "  "}]},
            {"lines": [*good[:3], {"text": 7}]},
            {"lines": [*good[:3], {"text": "x" * (config.MAX_LINE_CHARS + 1)}]},
        ):
            status, _ = self.ask(**fields)

            self.assertEqual(status, 400, fields)
        for payload in ([], "text", {"language": "en-IN"}):
            self.assertEqual(self.ask(payload=payload)[0], 400, payload)
        self.assertEqual(self.ask("text/plain")[0], 415)
        self.assertEqual(self.client.chats, [])


class PublicPostKitTests(PublicTestCase):
    def setUp(self):
        super().setUp()
        accept_max_tokens(self.client)
        self.client.replies = [reply()]

    def signed(self, texts=FOUR, language="en-IN"):
        return [
            {"text": text, "token": self.limits.sign(text, language)} for text in texts
        ]

    def ask(self, sent_lines, language="en-IN"):
        body = json.dumps({"language": language, "lines": sent_lines}).encode()
        response, answer = self.post("/api/postkit", body, "application/json")
        return response.status, json.loads(answer)

    def test_every_line_needs_its_own_token(self):
        good = self.signed()
        for sent in (
            [*good[:3], {**good[3], "token": "0" * 64}],
            [{**good[0], "text": "read my advert"}, *good[1:]],
            [{"text": good[0]["text"]}, *good[1:]],
            self.signed(language="ta-IN"),
        ):
            self.assertEqual(self.ask(sent)[0], 403, sent)

        self.assertEqual(self.client.chats, [])
        self.assertEqual(self.counter.values, {})

    def test_charges_like_a_reading_aid(self):
        status, _ = self.ask(self.signed())

        self.assertEqual(status, 200)
        characters = sum(len(line) for line in FOUR)
        self.assertEqual(
            self.counter.values[guard.TOTAL_KEY],
            characters * guard.READING_COST_PER_CHAR,
        )

    def test_tiny_lines_still_pay_for_what_a_reply_can_cost(self):
        status, _ = self.ask(self.signed(["a", "b", "c", "d"]))

        self.assertEqual(status, 200)
        self.assertEqual(self.counter.values[guard.TOTAL_KEY], guard.POSTKIT_MIN_COST)
        # A full reply at Rs 25 and the longest question at Rs 10 a million tokens, plus
        # 18% tax. A token is never less than one byte of the text.
        longest = postkit.build_messages(["क" * config.MAX_LINE_CHARS] * 4, "Malayalam")
        bytes_sent = sum(len(message["content"].encode()) for message in longest)
        worst = (postkit.MAX_TOKENS * 25 + bytes_sent * 10) * 118 // 100
        self.assertGreaterEqual(guard.POSTKIT_MIN_COST, worst)

    def test_shares_the_reading_aids_rate_limit(self):
        allowed = guard.RATES["reading"][0][0][0]
        for _ in range(allowed):
            self.assertEqual(self.ask(self.signed())[0], 200)

        self.assertEqual(self.ask(self.signed())[0], 429)
        self.assertEqual(len(self.client.chats), allowed)

    def test_the_log_names_the_call_but_holds_no_words(self):
        self.server.quiet = False
        self.client.replies = [reply("my-private-caption #x")]
        secret = ["my-private-line", "b", "c", "d"]

        with self.assertLogs("sayafterme", "INFO") as logged:
            status, _ = self.ask(self.signed(secret))

        everything = "\n".join(logged.output)
        self.assertEqual(status, 503)  # a public copy turns 502 into 503
        self.assertIn("POST /api/postkit 503", everything)
        self.assertIn("unusable post kit", everything)
        self.assertNotIn("my-private", everything)


class SampleTests(ServerTestCase):
    def sample(self):
        response, body = self.request("GET", "/sample/sample.json")
        self.assertEqual(response.status, 200)
        self.assertIn("application/json", response.getheader("Content-Type"))
        return json.loads(body)

    def test_every_file_the_sample_names_is_served(self):
        named = [line["audio"] for found in self.sample().values() for line in found]

        self.assertEqual(len(named), 16)
        for name in named:
            response, body = self.request("GET", f"/sample/{name}")

            self.assertEqual(response.status, 200, name)
            self.assertEqual(response.getheader("Content-Type"), "audio/mpeg", name)
            self.assertEqual(body, (config.WEB_DIR / "sample" / name).read_bytes())

    def test_exactly_the_four_languages_are_served(self):
        served = {path for path in server.STATIC if path.startswith("/sample/")}
        audio = {
            f"/sample/{language}-{number}.mp3"
            for language in ("hi", "en", "ta", "bn")
            for number in range(1, 5)
        }

        self.assertEqual(served, {"/sample/sample.json", *audio})
        for path in ("/sample/hi-5.mp3", "/sample/", "/sample/../index.html"):
            self.assertEqual(self.request("GET", path)[0].status, 404, path)

    def test_the_hindi_and_english_lines_are_the_examples(self):
        sample = self.sample()

        for language in ("hi-IN", "en-IN"):
            self.assertEqual(
                [line["text"] for line in sample[language]],
                list(EXAMPLES[language]),
                language,
            )


if __name__ == "__main__":
    unittest.main()
