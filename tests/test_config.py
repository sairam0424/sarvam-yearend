import pathlib
import tempfile
import unittest

from sayafterme import config


class LoadKeyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.env_file = pathlib.Path(folder.name) / "settings"

    def test_environment_wins_over_the_file(self):
        self.env_file.write_text("SARVAM_API_KEY=from-file\n", encoding="utf-8")

        key = config.load_key(self.env_file, {"SARVAM_API_KEY": " from-env "})

        self.assertEqual(key, "from-env")

    def test_reads_the_file_and_strips_quotes(self):
        self.env_file.write_text('OTHER=1\nSARVAM_API_KEY="quoted"\n', encoding="utf-8")

        self.assertEqual(config.load_key(self.env_file, {}), "quoted")

    def test_missing_file_gives_an_empty_key(self):
        self.assertEqual(config.load_key(self.env_file, {}), "")


class KeyShapeTests(unittest.TestCase):
    def test_a_normal_key_has_no_problem(self):
        self.assertEqual(config.key_problem("sk_abc-123"), "")

    def test_stray_characters_are_named_without_repeating_the_key(self):
        for key in ("sk_ab\u201d", "sk_a b", "sk_ab\x07"):
            problem = config.key_problem(key)
            self.assertIn("Paste it again", problem)
            self.assertNotIn("sk_", problem)


class LanguageTests(unittest.TestCase):
    def test_eleven_languages_each_with_a_name_and_its_own_voice(self):
        self.assertEqual(len(config.LANGUAGES), 11)
        for code, (name, voice) in config.LANGUAGES.items():
            tag = "or" if code == "od-IN" else code.split("-")[0]
            self.assertTrue(name)
            self.assertIn(f"_{tag}_", voice, code)

    def test_fallback_language_is_one_of_them(self):
        self.assertIn(config.FALLBACK_LANGUAGE, config.LANGUAGES)


if __name__ == "__main__":
    unittest.main()
