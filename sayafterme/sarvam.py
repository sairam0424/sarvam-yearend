"""The Sarvam calls this app makes: speech to text, chat, text to speech, and two
reading aids (English letters and meaning)."""

import base64
import binascii
import http.client
import json
import math
import re
import urllib.error
import urllib.request
import uuid

from . import config
from .lines import LINE_COUNT

BASE_URL = "https://api.sarvam.ai"
STT_MODEL = "saaras:v4"
CHAT_MODEL = "sarvam-105b-conversations"
TTS_MODEL = "bulbul:v4-flash"
TRANSLATE_MODEL = "mayura:v1"
TIMEOUT_SECONDS = 45
CHAT_MAX_TOKENS = 800
# Low on purpose: at 0.6 the model changed facts ("first three days" became "last three").
CHAT_TEMPERATURE = 0.2
ANY_JSON = {"type": "json_object"}
# Forces the shape. Used only on the retry: on short input it pads more than ANY_JSON does.
FOUR_LINES = {
    "type": "json_schema",
    "json_schema": {
        "name": "lines",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "lines": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": LINE_COUNT,
                    "maxItems": LINE_COUNT,
                }
            },
            "required": ["lines"],
            "additionalProperties": False,
        },
    },
}
TRY_AGAIN = "Sarvam could not finish that. Try again."
# A line is at most 200 characters, so this is room to spare. A shorter line gets less,
# so a reply that runs away never costs more than guard.py set aside for that line.
ROMAN_MAX_TOKENS = 300
# Devanagari to Malayalam, without the two full stops (U+0964, U+0965) they share.
_INDIAN_LETTERS = re.compile("[\u0900-\u0963\u0966-\u0d7f]")
# Marks a good reply may keep from the line: the full stop and the abbreviation sign, and
# each script's digits, which sit at the same place in every block.
_AS_ENGLISH = str.maketrans(
    {
        "\u0964": ".",
        "\u0970": ".",
        **{
            chr(block + 0x66 + digit): str(digit)
            for block in range(0x0900, 0x0D80, 0x80)
            for digit in range(10)
        },
    }
)
_SPELL_IT = (
    "The user sends one sentence written in {language}. Write the same sentence in "
    "English letters, so that someone who cannot read the script can say it aloud. Spell "
    "each word the way it is pronounced in {language}. Never translate, never replace a "
    "word with one from another language, never add or leave out a word. Use only plain "
    "letters a to z, with no accents. Keep the punctuation. Write a word that is English "
    'to begin with in its usual English spelling. Reply with JSON only: {{"roman": "..."}}'
)


class SarvamError(Exception):
    """A failed call. `message` is safe to show.

    `detail` is for the log on your own computer and can repeat what someone said. `where`
    names the call and how it failed, never words, so a public copy may log it.
    """

    def __init__(self, message: str, detail: str = "", where: str = ""):
        super().__init__(message)
        self.message = message
        self.detail = detail
        self.where = where


class UnusableReply(SarvamError):
    """The model answered, but not with anything usable. Worth asking once more."""


def describe_failure(status: int, body: str) -> str:
    """Turn an HTTP failure into a sentence the person can act on."""
    if status == 402:
        return "The Sarvam credits for this key have run out."
    if status == 403:
        return "Sarvam did not accept the API key."
    if status == 429:
        return "Sarvam is getting too many requests. Wait a minute and try again."
    if status == 400 and "maximum limit of 30 seconds" in body:
        return "That recording is longer than 30 seconds. Record a shorter one."
    return TRY_AGAIN


def send_http(url: str, body: bytes, headers: dict, timeout: float) -> bytes:
    """POST `body` and return the reply, or raise SarvamError. Never logs headers."""
    request = urllib.request.Request(url, data=body, method="POST")
    for name, value in headers.items():
        # Unredirected: the key must never follow a redirect to another address.
        request.add_unredirected_header(name, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        with error:
            reply = error.read().decode(errors="replace")[:300]
        raise SarvamError(
            describe_failure(error.code, reply),
            f"HTTP {error.code} from {url}: {reply}",
            f"HTTP {error.code} from {url}",
        ) from error
    except (OSError, http.client.HTTPException) as error:
        raise SarvamError(
            "Could not reach Sarvam. Check your connection and try again.",
            f"{url}: {error}",
            f"{type(error).__name__} from {url}",
        ) from error


def build_multipart(fields: dict, filename: str, content_type: str, content: bytes):
    """Return (body, content type header) for a multipart upload with one file."""
    boundary = f"sayafterme-{uuid.uuid4().hex}"
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name, value in fields.items()
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"'
        f"\r\nContent-Type: {content_type}\r\n\r\n".encode()
    )
    parts.append(content)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def media_type(content_type: str) -> str:
    """'audio/webm;codecs=opus' -> 'audio/webm'."""
    return content_type.split(";")[0].strip().lower()


class Transcript(tuple):
    """(the words, the language code or None), with when each word was said in `words`:
    ((word, start, end), ...), in seconds, empty where Sarvam gave no times."""

    def __new__(cls, text: str, language, words: tuple = ()):
        heard = super().__new__(cls, (text, language))
        heard.words = words
        return heard


def _seconds(value):
    """A time Sarvam gave, or None: it cannot time every word."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) else None


def _timed_words(found) -> tuple:
    """(word, start, end) for each word of the reply; either time may be None."""
    if not isinstance(found, list):
        return ()
    return tuple(
        (word["text"], _seconds(word.get("start")), _seconds(word.get("end")))
        for word in found
        if isinstance(word, dict) and isinstance(word.get("text"), str)
    )


class SarvamClient:
    def __init__(self, api_key: str, send=send_http):
        self._api_key = api_key
        self._send = send

    def _post(self, path: str, body: bytes, content_type: str) -> dict:
        headers = {"api-subscription-key": self._api_key, "Content-Type": content_type}
        raw = self._send(BASE_URL + path, body, headers, TIMEOUT_SECONDS)
        try:
            return json.loads(raw)
        except ValueError as error:
            why = f"reply was not JSON from {path}"
            raise SarvamError(TRY_AGAIN, why, why) from error

    def _post_json(self, path: str, payload: dict) -> dict:
        return self._post(path, json.dumps(payload).encode(), "application/json")

    def transcribe(
        self,
        audio: bytes,
        content_type: str,
        language: str = "unknown",
        mode: str = "transcribe",
    ):
        """Return a Transcript: (the words, the language code or None) and their times.

        "transcribe" writes numbers as digits; "verbatim" writes them as they were said.
        """
        kind = media_type(content_type)
        fields = {
            "model": STT_MODEL,
            "mode": mode,
            "language_code": language,
            "timestamp_granularity": "word",
        }
        body, header = build_multipart(
            fields, config.AUDIO_TYPES.get(kind, "recording.webm"), kind, audio
        )
        reply = self._post("/speech-to-text", body, header)
        try:
            return Transcript(
                reply["transcript"].strip(),
                reply.get("language_code"),
                _timed_words(reply.get("words")),
            )
        except (KeyError, AttributeError, TypeError) as error:
            raise SarvamError(
                TRY_AGAIN,
                f"speech-to-text reply: {reply!r:.200}",
                "unexpected reply from /speech-to-text",
            ) from error

    def chat(
        self, messages: list, strict: bool = False, max_tokens: int = CHAT_MAX_TOKENS
    ) -> str:
        reply = self._post_json(
            "/v2/chat/completions",
            {
                "model": CHAT_MODEL,
                "messages": messages,
                "temperature": CHAT_TEMPERATURE,
                "max_tokens": max_tokens,
                "response_format": FOUR_LINES if strict else ANY_JSON,
            },
        )
        try:
            choice = reply["choices"][0]
            text, finished = choice["message"]["content"], choice.get("finish_reason")
        except (KeyError, IndexError, TypeError) as error:
            raise SarvamError(
                TRY_AGAIN,
                f"chat reply: {reply!r:.200}",
                "unexpected reply from /v2/chat/completions",
            ) from error
        if finished == "length" or not isinstance(text, str):
            raise UnusableReply(
                TRY_AGAIN,
                f"chat stopped early: {finished}",
                "unfinished reply from /v2/chat/completions",
            )
        return text

    def speak(self, text: str, language_code: str) -> bytes:
        """Return MP3 audio of `text` in the voice for `language_code`."""
        reply = self._post_json(
            "/text-to-speech",
            {
                "text": text,
                "language_code": language_code,
                "model": TTS_MODEL,
                "speaker": config.LANGUAGES[language_code][1],
                "output_audio_codec": "mp3",
            },
        )
        try:
            return base64.b64decode(reply["audios"][0], validate=True)
        except (KeyError, IndexError, TypeError, binascii.Error) as error:
            raise SarvamError(
                TRY_AGAIN,
                "text-to-speech reply had no audio",
                "no audio from /text-to-speech",
            ) from error

    def transliterate(self, text: str, source_language: str) -> str:
        """Return `text` written in English letters.

        The chat model does this. Tried on 27 Dec 2026, Sarvam's Transliterate put other
        languages' words into some lines ("Maine" for the Bengali word for "I") and wrote
        "evening" where a Telugu line said "morning".
        """
        name = config.LANGUAGES[source_language][0]
        reply = self.chat(
            [
                {"role": "system", "content": _SPELL_IT.format(language=name)},
                {"role": "user", "content": text},
            ],
            max_tokens=min(ROMAN_MAX_TOKENS, 40 + 2 * len(text)),
        )
        try:
            answer = json.loads(reply[reply.find("{") : reply.rfind("}") + 1])
            found = answer["roman"].translate(_AS_ENGLISH).strip()
        except (ValueError, KeyError, TypeError, AttributeError):
            found = ""
        # Nothing here can tell a wrong word from a right one. It catches the rest: no
        # answer, a line left in its own script, and a reply stuck repeating itself.
        too_long = len(found) > 4 * len(text) + 20
        if not found or too_long or _INDIAN_LETTERS.search(found):
            raise SarvamError(
                TRY_AGAIN, f"English letters reply: {reply!r:.200}", "unusable spelling"
            )
        return found

    def translate(self, text: str, source_language: str, target_language: str) -> str:
        """Return what `text` means, in `target_language`."""
        payload = {
            "input": text,
            "source_language_code": source_language,
            "target_language_code": target_language,
            "model": TRANSLATE_MODEL,
        }
        return self._text_from("/translate", payload, "translated_text")

    def _text_from(self, path: str, payload: dict, field: str) -> str:
        reply = self._post_json(path, payload)
        try:
            text = reply[field].strip()
        except (KeyError, AttributeError, TypeError):
            text = ""
        if not text:
            raise SarvamError(
                TRY_AGAIN, f"{path} reply: {reply!r:.200}", f"unexpected reply from {path}"
            )
        return text
