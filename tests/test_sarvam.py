import base64
import http.client
import io
import json
import unittest
import urllib.error
import urllib.request
from unittest import mock

from sayafterme import guard, sarvam

KEY = "test-key-not-real"


class FakeSend:
    """Stands in for the network: records each request and returns a canned reply."""

    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def __call__(self, url, body, headers, timeout):
        self.calls.append({"url": url, "body": body, "headers": headers})
        return json.dumps(self.reply).encode()


def chat_reply(content, finish_reason="stop"):
    return {
        "choices": [{"finish_reason": finish_reason, "message": {"content": content}}]
    }


class TranscribeTests(unittest.TestCase):
    def test_sends_the_documented_multipart_request(self):
        send = FakeSend({"transcript": "hello", "language_code": "en-IN"})

        sarvam.SarvamClient(KEY, send).transcribe(
            b"\x00AUDIO\xff", "audio/webm;codecs=opus"
        )

        call = send.calls[0]
        self.assertEqual(call["url"], "https://api.sarvam.ai/speech-to-text")
        self.assertEqual(call["headers"]["api-subscription-key"], KEY)
        boundary = call["headers"]["Content-Type"].split("boundary=")[1]
        self.assertIn(boundary.encode(), call["body"])
        for name, value in (
            ("model", "saaras:v4"),
            ("mode", "transcribe"),
            ("language_code", "unknown"),
        ):
            self.assertIn(f'name="{name}"\r\n\r\n{value}\r\n'.encode(), call["body"])
        self.assertIn(
            b'filename="recording.webm"\r\nContent-Type: audio/webm\r\n\r\n',
            call["body"],
        )
        self.assertIn(b"\x00AUDIO\xff", call["body"])
        self.assertNotIn(b"codecs", call["body"])

    def test_returns_the_words_and_the_language(self):
        send = FakeSend({"transcript": "  नमस्ते  ", "language_code": "hi-IN"})

        result = sarvam.SarvamClient(KEY, send).transcribe(b"x", "audio/mp4")

        self.assertEqual(result, ("नमस्ते", "hi-IN"))


class ChatTests(unittest.TestCase):
    def test_sends_model_and_token_limit_and_returns_the_text(self):
        send = FakeSend(chat_reply("ok"))

        text = sarvam.SarvamClient(KEY, send).chat([{"role": "user", "content": "hi"}])

        self.assertEqual(text, "ok")
        call = send.calls[0]
        self.assertEqual(call["url"], "https://api.sarvam.ai/v2/chat/completions")
        payload = json.loads(call["body"])
        self.assertEqual(payload["model"], "sarvam-105b-conversations")
        self.assertGreater(payload["max_tokens"], 0)
        self.assertEqual(payload["messages"], [{"role": "user", "content": "hi"}])

    def test_a_cut_off_reply_is_a_failure(self):
        send = FakeSend(chat_reply("half a", finish_reason="length"))

        with self.assertRaises(sarvam.SarvamError):
            sarvam.SarvamClient(KEY, send).chat([])


class ChatShapeTests(unittest.TestCase):
    def sent_format(self, **options):
        send = FakeSend(chat_reply("ok"))
        sarvam.SarvamClient(KEY, send).chat([], **options)
        return json.loads(send.calls[0]["body"])["response_format"]

    def test_the_first_try_asks_for_any_json_object(self):
        self.assertEqual(self.sent_format(), {"type": "json_object"})

    def test_a_strict_try_fixes_the_shape_to_four_lines(self):
        sent = self.sent_format(strict=True)

        self.assertEqual(sent["type"], "json_schema")
        schema = sent["json_schema"]["schema"]
        self.assertEqual(schema["required"], ["lines"])
        lines_schema = schema["properties"]["lines"]
        self.assertEqual((lines_schema["minItems"], lines_schema["maxItems"]), (4, 4))


class UnusableReplyTests(unittest.TestCase):
    def test_a_cut_off_or_empty_reply_can_be_retried(self):
        for reply in (chat_reply("half", finish_reason="length"), chat_reply(None)):
            with self.assertRaises(sarvam.UnusableReply):
                sarvam.SarvamClient(KEY, FakeSend(reply)).chat([])


class RedirectTests(unittest.TestCase):
    def test_the_key_is_not_carried_to_a_redirect_target(self):
        with mock.patch(
            "urllib.request.urlopen", side_effect=urllib.error.URLError("x")
        ) as opened:
            with self.assertRaises(sarvam.SarvamError):
                sarvam.send_http(
                    "https://api.sarvam.ai/x", b"{}", {"api-subscription-key": KEY}, 5
                )
        request = opened.call_args.args[0]

        redirected = urllib.request.HTTPRedirectHandler().redirect_request(
            request, None, 302, "Found", {}, "http://elsewhere.example/"
        )

        self.assertEqual(request.get_header("Api-subscription-key"), KEY)
        self.assertIsNone(redirected.get_header("Api-subscription-key"))


class SpeakTests(unittest.TestCase):
    def test_uses_the_voice_for_the_language_and_decodes_the_audio(self):
        send = FakeSend({"audios": [base64.b64encode(b"MP3DATA").decode()]})

        audio = sarvam.SarvamClient(KEY, send).speak("வணக்கம்", "ta-IN")

        self.assertEqual(audio, b"MP3DATA")
        payload = json.loads(send.calls[0]["body"])
        self.assertEqual(payload["model"], "bulbul:v4-flash")
        self.assertEqual(payload["language_code"], "ta-IN")
        self.assertEqual(payload["speaker"], "nila_ta_customer")
        self.assertEqual(payload["output_audio_codec"], "mp3")

    def test_an_unexpected_reply_is_a_sarvam_error(self):
        send = FakeSend({"audios": []})

        with self.assertRaises(sarvam.SarvamError):
            sarvam.SarvamClient(KEY, send).speak("hello", "en-IN")


class ReadingAidTests(unittest.TestCase):
    def spelt(self, content, line="नमस्ते", language="hi-IN"):
        send = FakeSend(chat_reply(content))
        return send, sarvam.SarvamClient(KEY, send).transliterate(line, language)

    def test_english_letters_are_asked_of_the_chat_model(self):
        send, text = self.spelt('{"roman": "namaste"}')

        self.assertEqual(text, "namaste")
        self.assertEqual(
            send.calls[0]["url"], "https://api.sarvam.ai/v2/chat/completions"
        )
        payload = json.loads(send.calls[0]["body"])
        system, said = payload["messages"]
        self.assertIn("Hindi", system["content"])
        self.assertIn("Never translate", system["content"])
        self.assertEqual(said, {"role": "user", "content": "नमस्ते"})
        # One line, so a reply that runs away is cut off early and costs little.
        self.assertLess(payload["max_tokens"], sarvam.CHAT_MAX_TOKENS)

    def test_a_full_stop_in_the_line_stays_a_full_stop(self):
        _, text = self.spelt('{"roman": "Maine chai banai।"}', line="मैंने चाय बनाई।")

        self.assertEqual(text, "Maine chai banai.")

    def test_a_reply_never_costs_more_than_was_set_aside_for_its_line(self):
        for line in ("हाँ", "मैं आज सुबह बाज़ार गया था।", "क" * 200):
            send, _ = self.spelt('{"roman": "x"}', line=line)
            room = json.loads(send.calls[0]["body"])["max_tokens"]
            # About 200 tokens in at Rs 10 and the reply at Rs 25 a million, plus 18% tax.
            dearest = (200 * 10 + room * 25) * 1.18
            with self.subTest(length=len(line)):
                self.assertGreaterEqual(room, min(sarvam.ROMAN_MAX_TOKENS, len(line) + 30))
                self.assertLessEqual(dearest, len(line) * guard.READING_COST_PER_CHAR)

    def test_indian_digits_and_marks_do_not_spoil_a_good_reply(self):
        replies = {
            '{"roman": "mee ५ vaajta yein."}': "mee 5 vaajta yein.",
            '{"roman": "Dr॰ Sharma aaye."}': "Dr. Sharma aaye.",
            '{"roman": "ami ৫tay ashbo."}': "ami 5tay ashbo.",
        }
        for content, expected in replies.items():
            with self.subTest(expected):
                self.assertEqual(self.spelt(content, line="वह ५ बजे आया।")[1], expected)

    def test_a_cut_off_reply_says_which_call_it_was(self):
        send = FakeSend(chat_reply('{"roman": "na', finish_reason="length"))

        with self.assertRaises(sarvam.SarvamError) as raised:
            sarvam.SarvamClient(KEY, send).transliterate("नमस्ते", "hi-IN")

        self.assertIn("/v2/chat/completions", raised.exception.where)

    def test_a_reply_that_is_not_english_letters_is_refused(self):
        replies = {
            "still in its own script": '{"roman": "नमस्ते"}',
            "half in its own script": '{"roman": "nama स्ते"}',
            "empty": '{"roman": "  "}',
            "not JSON": "namaste",
            "another shape": '{"text": "namaste"}',
            "not a string": '{"roman": 4}',
            "stuck repeating": json.dumps({"roman": "gharana" + "-na" * 80}),
        }
        for why, content in replies.items():
            with self.subTest(why), self.assertRaises(sarvam.SarvamError):
                self.spelt(content)

    def test_translate_asks_mayura(self):
        send = FakeSend({"translated_text": "வணக்கம்"})

        text = sarvam.SarvamClient(KEY, send).translate("नमस्ते", "hi-IN", "ta-IN")

        self.assertEqual(text, "வணக்கம்")
        self.assertEqual(send.calls[0]["url"], "https://api.sarvam.ai/translate")
        self.assertEqual(
            json.loads(send.calls[0]["body"]),
            {
                "input": "नमस्ते",
                "source_language_code": "hi-IN",
                "target_language_code": "ta-IN",
                "model": "mayura:v1",
            },
        )

    def test_a_reply_without_the_text_is_a_sarvam_error(self):
        for reply in ({}, {"translated_text": 3}, {"translated_text": "  "}, []):
            client = sarvam.SarvamClient(KEY, FakeSend(reply))

            with self.assertRaises(sarvam.SarvamError) as caught:
                client.translate("नमस्ते", "hi-IN", "ta-IN")

            self.assertIn("/translate", caught.exception.where, reply)


class WhereTests(unittest.TestCase):
    def where_from(self, reply: bytes, call):
        client = sarvam.SarvamClient(KEY, lambda url, body, headers, timeout: reply)
        with self.assertRaises(sarvam.SarvamError) as caught:
            call(client)
        return caught.exception.where

    def test_an_unreadable_reply_still_says_which_call_it_was(self):
        marker = "my-private-sentence"
        calls = {
            "/speech-to-text": lambda client: client.transcribe(b"a", "audio/webm"),
            "/v2/chat/completions": lambda client: client.chat([]),
            "/text-to-speech": lambda client: client.speak("hello", "en-IN"),
        }
        for path, call in calls.items():
            for reply in (f"<html>{marker}".encode(), json.dumps({marker: 1}).encode()):
                with self.subTest(path=path, reply=reply):
                    where = self.where_from(reply, call)

                    self.assertIn(path, where)
                    self.assertNotIn(marker, where)


class HttpErrorTests(unittest.TestCase):
    def raise_from_urlopen(self, status, body):
        error = urllib.error.HTTPError(
            "https://api.sarvam.ai/x", status, "no", {}, io.BytesIO(body)
        )
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(sarvam.SarvamError) as caught:
                sarvam.send_http(
                    "https://api.sarvam.ai/x", b"", {"api-subscription-key": KEY}, 5
                )
        return caught.exception

    def test_each_status_gets_a_plain_message_without_the_key(self):
        expected = {402: "credits", 403: "API key", 429: "too many", 500: "Try again"}
        for status, phrase in expected.items():
            error = self.raise_from_urlopen(status, b'{"error":{"message":"internal"}}')
            self.assertIn(phrase, error.message)
            self.assertNotIn("internal", error.message)
            self.assertNotIn(KEY, error.message + error.detail)

    def test_says_which_call_failed_and_how_without_the_reply(self):
        error = self.raise_from_urlopen(400, b'{"error":{"message":"internal"}}')

        self.assertEqual(error.where, "HTTP 400 from https://api.sarvam.ai/x")

    def test_says_which_call_could_not_be_reached(self):
        with mock.patch(
            "urllib.request.urlopen", side_effect=urllib.error.URLError("offline")
        ):
            with self.assertRaises(sarvam.SarvamError) as caught:
                sarvam.send_http("https://api.sarvam.ai/x", b"", {}, 5)

        self.assertEqual(
            caught.exception.where, "URLError from https://api.sarvam.ai/x"
        )

    def test_a_long_recording_says_so(self):
        error = self.raise_from_urlopen(
            400,
            b'{"error":{"message":"Audio duration exceeds the maximum limit of 30 seconds"}}',
        )

        self.assertIn("30 seconds", error.message)

    def test_a_reply_cut_off_on_the_way_is_a_sarvam_error(self):
        with mock.patch(
            "urllib.request.urlopen", side_effect=http.client.IncompleteRead(b"ab")
        ):
            with self.assertRaises(sarvam.SarvamError) as caught:
                sarvam.send_http("https://api.sarvam.ai/x", b"", {}, 5)

        self.assertIn("reach Sarvam", caught.exception.message)

    def test_no_connection_is_a_sarvam_error(self):
        with mock.patch(
            "urllib.request.urlopen", side_effect=urllib.error.URLError("offline")
        ):
            with self.assertRaises(sarvam.SarvamError) as caught:
                sarvam.send_http("https://api.sarvam.ai/x", b"", {}, 5)

        self.assertIn("reach Sarvam", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
