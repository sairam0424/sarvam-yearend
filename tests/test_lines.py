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

    def test_little_said_is_filled_with_questions_not_inventions(self):
        # Asked for four new lines from one sentence, the model made up what happened next.
        system = lines.build_messages("I made tea", "English")[0]["content"]

        self.assertIn("fill the other lines with short questions", system)
        self.assertNotIn("cut it into smaller pieces", system)

    def test_a_short_take_is_told_how_many_lines_may_state_facts(self):
        # A general rule did not hold the model back, so a short take is given a number.
        for said, stated in (
            ("I made tea at home today.", 1),
            ("आज मैंने घर पर चाय बनाई।", 1),
            ("I made tea. Mum drank it all!", 2),
            ("I made tea", 1),
        ):
            with self.subTest(said=said):
                system = lines.build_messages(said, "English")[0]["content"]

                self.assertIn(f"Exactly {stated} of the lines may state", system)

    def test_a_short_take_with_several_facts_keeps_them_all(self):
        for said in (
            "Today I woke up early, made dosa for breakfast, and my sister came to visit.",
            "I made tea, went out, met Ravi.",
            "I woke up early I made dosa my sister came to visit and we watched a film",
        ):
            with self.subTest(said=said[:30]):
                system = lines.build_messages(said, "English")[0]["content"]

                self.assertNotIn("of the lines may state", system)

    def test_a_decimal_is_not_the_end_of_a_sentence(self):
        system = lines.build_messages("I ran 2.5 kilometres today.", "English")[0]["content"]

        self.assertIn("Exactly 1 of the lines may state", system)

    def test_a_longer_take_is_not_told_to_ask_instead(self):
        for said in (
            "I made tea. The ginger was too much. Mum drank all of it.",
            "I went for a walk this morning and it was raining a little and then I met "
            "an old school friend near the gate and we had hot samosas together after.",
        ):
            with self.subTest(said=said[:30]):
                system = lines.build_messages(said, "English")[0]["content"]

                self.assertNotIn("of the lines may state", system)


if __name__ == "__main__":
    unittest.main()
