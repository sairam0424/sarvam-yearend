"""Changing one line: punchier, shorter or easier to say, without new facts."""

import json
import unittest

from sayafterme import guard, rewrite

from .test_public import PublicTestCase
from .test_server import ServerTestCase

LINE = "Today I cooked dal at home for everyone."


def reply(line):
    return json.dumps({"line": line})


class ParseTests(unittest.TestCase):
    def test_reads_the_new_line_and_tidies_its_spaces(self):
        found = rewrite.parse(reply("  Dal for  everyone! "), LINE, "en-IN")

        self.assertEqual(found, "Dal for everyone!")

    def test_refuses_a_reply_that_is_not_one_usable_line(self):
        for bad in (
            "no json here",
            "{}",
            reply(""),
            reply(7),
            reply("x" * 201),
            "[1, 2]",
        ):
            with self.assertRaises(ValueError, msg=bad):
                rewrite.parse(bad, LINE, "en-IN")

    def test_refuses_a_line_in_another_script(self):
        with self.assertRaises(ValueError):
            rewrite.parse(reply("आज मैंने दाल बनाई"), LINE, "en-IN")

    def test_keeps_english_words_inside_a_hindi_line(self):
        line = "आज मैंने office में presentation दिया"

        found = rewrite.parse(reply("Office में आज presentation!"), line, "hi-IN")

        self.assertEqual(found, "Office में आज presentation!")

    def test_a_statement_never_comes_back_as_a_question(self):
        # Seen from the real model: "Shorter" added "?" to a statement.
        line = "आज मैंने पहली बार घर पर बिरयानी बनाई।"

        with self.assertRaises(ValueError):
            rewrite.parse(reply("आज पहली बार बिरयानी बनाई?"), line, "hi-IN")

    def test_a_question_stays_a_question(self):
        line = "Have you ever cooked biryani?"

        with self.assertRaises(ValueError):
            rewrite.parse(reply("Cook biryani."), line, "en-IN")
        self.assertEqual(
            rewrite.parse(reply("Ever cooked biryani?"), line, "en-IN"),
            "Ever cooked biryani?",
        )

    def test_refuses_a_number_the_line_did_not_have(self):
        with self.assertRaises(ValueError):
            rewrite.parse(reply("I cooked dal for 20 people."), LINE, "en-IN")

    def test_keeps_a_number_the_line_had(self):
        line = "I woke at 5 and ran 3 km."

        found = rewrite.parse(reply("Up at 5, ran 3 km."), line, "en-IN")

        self.assertEqual(found, "Up at 5, ran 3 km.")

    def test_a_mostly_english_hindi_line_still_has_to_stay_hindi(self):
        line = "आज मैंने office में presentation दिया"

        found = rewrite.parse(reply("आज मैंने दफ़्तर में बात रखी"), line, "hi-IN")

        self.assertEqual(found, "आज मैंने दफ़्तर में बात रखी")
        with self.assertRaises(ValueError):
            rewrite.parse(reply("I gave a talk at work today"), line, "hi-IN")

    def test_a_number_cannot_be_cut_apart_into_another(self):
        for line, changed in (
            ("I ran 2.5 km.", "I ran 5 km."),
            ("We sold 1,00,000 units.", "We sold 1 unit."),
        ):
            with self.assertRaises(ValueError, msg=changed):
                rewrite.parse(reply(changed), line, "en-IN")

    def test_a_number_may_be_written_in_the_lines_own_digits(self):
        found = rewrite.parse(reply("मैं ५ बजे उठा"), "मैं सुबह 5 बजे उठा", "hi-IN")

        self.assertEqual(found, "मैं ५ बजे उठा")


class MessageTests(unittest.TestCase):
    def test_every_style_names_the_language_and_forbids_new_facts(self):
        for style in rewrite.STYLES:
            system, user = rewrite.build_messages(LINE, "English", style)

            self.assertIn("English", system["content"], style)
            self.assertIn("Never add", system["content"], style)
            self.assertIn(f"<line>\n{LINE}\n</line>", user["content"], style)

    def test_there_are_three_styles(self):
        self.assertEqual(set(rewrite.STYLES), {"punchier", "shorter", "easier"})


class RewriteRequestTests(ServerTestCase):
    def setUp(self):
        super().setUp()
        chat = self.client.chat
        self.client.chat = lambda messages, max_tokens=None: chat(messages)

    def ask(self, **fields):
        body = json.dumps(
            {"text": LINE, "language": "en-IN", "style": "shorter", **fields}
        ).encode()
        headers = {"Content-Type": "application/json", "Origin": f"http://{self.host}"}
        response, sent = self.request("POST", "/api/rewrite", body, headers)
        return response.status, json.loads(sent)

    def test_gives_the_new_line(self):
        self.client.replies = [reply("I cooked dal for all.")]

        status, data = self.ask()

        self.assertEqual((status, data), (200, {"text": "I cooked dal for all."}))

    def test_asks_only_once_so_the_chat_limit_holds(self):
        # Sarvam takes 60 chat calls a minute, and the other two users of it need them.
        self.client.replies = ["not json"]

        status, data = self.ask()

        self.assertEqual(status, 502)
        self.assertIn("line", data["error"])
        self.assertEqual(len(self.client.chats), 1)

    def test_a_reply_is_capped_in_length(self):
        asked = []
        chat = self.client.chat

        def capped(messages, max_tokens=None):
            asked.append(max_tokens)
            return chat(messages)

        self.client.chat = capped
        self.client.replies = [reply("Dal for all.")]

        self.ask()

        self.assertEqual(asked, [rewrite.MAX_TOKENS])

    def test_refuses_an_unknown_style_without_asking(self):
        for style in ("longer", None, ["shorter"]):
            status, _ = self.ask(style=style)

            self.assertEqual(status, 400, style)
        self.assertEqual(self.client.chats, [])


class PublicRewriteTests(PublicTestCase):
    def ask(self, token, text=LINE):
        body = json.dumps(
            {"text": text, "language": "en-IN", "style": "punchier", "token": token}
        ).encode()
        response, sent = self.post("/api/rewrite", body, "application/json")
        return response.status, json.loads(sent)

    def test_changes_only_a_line_it_wrote_itself(self):
        status, _ = self.ask("0" * 64)

        self.assertEqual(status, 403)
        self.assertEqual(self.client.chats, [])
        self.assertEqual(self.counter.values, {})

    def setUp(self):
        super().setUp()
        chat = self.client.chat
        self.client.chat = lambda messages, max_tokens=None: chat(messages)

    def test_a_tiny_line_still_pays_for_what_a_reply_can_cost(self):
        self.client.replies = [reply("Hi!")]

        self.ask(self.limits.sign("Dal.", "en-IN"), "Dal.")

        self.assertEqual(self.counter.values[guard.TOTAL_KEY], guard.REWRITE_MIN_COST)
        # A full reply and its question, at Rs 25 and Rs 10 a million tokens plus tax.
        worst = (rewrite.MAX_TOKENS * 25 + 300 * 10) * 118 // 100
        self.assertGreaterEqual(guard.REWRITE_MIN_COST, worst)

    def test_the_new_line_is_signed_and_paid_for(self):
        self.client.replies = [reply("Dal night for everyone!")]

        status, data = self.ask(self.limits.sign(LINE, "en-IN"))

        self.assertEqual(status, 200)
        self.assertTrue(self.limits.signed(data["token"], data["text"], "en-IN"))
        spent = self.counter.values[guard.TOTAL_KEY]
        self.assertEqual(spent, len(LINE) * guard.READING_COST_PER_CHAR)
        self.assertGreater(spent, guard.REWRITE_MIN_COST)


if __name__ == "__main__":
    unittest.main()
