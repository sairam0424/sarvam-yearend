import json
import unittest

from sayafterme import lines
from sayafterme.line_style import LINE_STYLE

FOUR = ["one", "two", "three", "four"]


class ParseTests(unittest.TestCase):
    def test_reads_a_json_object(self):
        self.assertEqual(lines.parse_lines(json.dumps({"lines": FOUR})), FOUR)

    def test_reads_json_inside_a_code_fence(self):
        reply = "```json\n" + json.dumps({"lines": FOUR}) + "\n```"

        self.assertEqual(lines.parse_lines(reply), FOUR)

    def test_reads_numbered_keys(self):
        reply = json.dumps({f"line{n}": word for n, word in enumerate(FOUR, 1)})

        self.assertEqual(lines.parse_lines(reply), FOUR)

    def test_reads_four_plain_numbered_lines(self):
        self.assertEqual(lines.parse_lines('1. one\n2) two\n- three\n"four"\n'), FOUR)

    def test_keeps_the_first_four_of_a_longer_list(self):
        self.assertEqual(
            lines.parse_lines(json.dumps({"lines": FOUR + ["five"]})), FOUR
        )

    def test_keeps_a_number_that_starts_a_sentence(self):
        sentences = ["2026 was a big year", "two", "three", "four"]

        self.assertEqual(lines.parse_lines(json.dumps({"lines": sentences})), sentences)

    def test_rejects_replies_that_are_not_four_usable_lines(self):
        bad = [
            json.dumps({"lines": FOUR[:3]}),
            json.dumps({"lines": ["one", "", "three", "four"]}),
            json.dumps({"lines": ["one", "two", "three", "two"]}),
            json.dumps({"lines": ["x" * 500, "two", "three", "four"]}),
            '{"lines": ["one", "two"',
            "Here are your lines:\none\ntwo\nthree\nfour",
            "Here are your lines:\none\ntwo\nthree",
            "",
        ]
        for reply in bad:
            with self.subTest(reply=reply[:40]):
                with self.assertRaises(ValueError):
                    lines.parse_lines(reply)


class PromptTests(unittest.TestCase):
    def test_names_the_language_the_style_and_fences_off_the_speech(self):
        system, user = lines.build_messages("I cooked dinner", "Tamil")

        self.assertEqual(system["role"], "system")
        self.assertIn("Tamil", system["content"])
        self.assertIn(LINE_STYLE.strip(), system["content"])
        self.assertIn('{"lines"', system["content"])
        self.assertIn("gender", system["content"])
        self.assertEqual(
            user, {"role": "user", "content": "<said>\nI cooked dinner\n</said>"}
        )


if __name__ == "__main__":
    unittest.main()
