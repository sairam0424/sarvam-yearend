"""The key, the languages, the voices and the limits."""

import datetime
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
WEB_DIR = ROOT / "web"
KEY_NAME = "SARVAM_API_KEY"

PORT = 8000

# A public copy is recognised by the address Render gives it; without one the app stays
# on this computer. See sayafterme/guard.py for what a public copy adds.
PUBLIC_HOST_NAME = "RENDER_EXTERNAL_HOSTNAME"
PUBLIC_BIND = "0.0.0.0"
PUBLIC_PORT = 10000  # Render's default for a web service
STORE_URL_NAME = "UPSTASH_REDIS_REST_URL"
STORE_TOKEN_NAME = "UPSTASH_REDIS_REST_TOKEN"
DAILY_CAP_NAME = "DAILY_CAP_CREDITS"
TOTAL_CAP_NAME = "TOTAL_CAP_CREDITS"
DAILY_CAP_CREDITS = 100
TOTAL_CAP_CREDITS = 400

# A public copy asks for its own front page so a free host does not put it to sleep
# (sayafterme/keep_awake.py). The host stops a free service after 15 quiet minutes. Its 750
# free hours a month are shared by the whole workspace, so this stops by itself mid-January.
KEEP_AWAKE_NAME = "KEEP_AWAKE_UNTIL"
KEEP_AWAKE_UNTIL = datetime.date(2027, 1, 15)
KEEP_AWAKE_EVERY_S = 600
KEEP_AWAKE_TIMEOUT_S = 30

# Languages that speech-to-text, the chat model and text-to-speech all cover.
# code: (name the chat model is told, bulbul:v4-flash voice)
LANGUAGES = {
    "hi-IN": ("Hindi", "ritu_hi_customer_warm"),
    "en-IN": ("English", "simran_en_customer"),
    "bn-IN": ("Bengali", "roopa_bn_conversational"),
    "ta-IN": ("Tamil", "nila_ta_customer"),
    "te-IN": ("Telugu", "bindu_te_customer"),
    "gu-IN": ("Gujarati", "pooja_gu_conversational"),
    "kn-IN": ("Kannada", "sahana_kn_customer"),
    "ml-IN": ("Malayalam", "nimisha_ml_companion"),
    "mr-IN": ("Marathi", "ishita_mr_conversational"),
    "pa-IN": ("Punjabi", "anand_pa_conversation"),
    "od-IN": ("Odia", "ipsita_or_customer"),
}
FALLBACK_LANGUAGE = "en-IN"
AUTO_LANGUAGE = "auto"

# Upload types browsers record in, and the file name sent on to Sarvam.
AUDIO_TYPES = {
    "audio/webm": "recording.webm",
    "audio/ogg": "recording.ogg",
    "audio/mp4": "recording.mp4",
    "audio/x-m4a": "recording.m4a",
    "audio/aac": "recording.aac",
    "audio/mpeg": "recording.mp3",
    "audio/wav": "recording.wav",
    "audio/x-wav": "recording.wav",
}
MAX_AUDIO_BYTES = 2 * 1024 * 1024
MAX_HEARD_BYTES = 1024 * 1024  # one say-back turn is a few seconds long
MAX_JSON_BYTES = 4 * 1024
# Four of the longest lines, even with every letter escaped.
MAX_POSTKIT_BYTES = 8 * 1024
MAX_LINE_CHARS = 200
MAX_SPEAK_CHARS = MAX_LINE_CHARS


def key_problem(key: str) -> str:
    """Say what is wrong with the look of a key, without ever repeating it."""
    if key.isascii() and key.isprintable() and " " not in key:
        return ""
    return f"The {KEY_NAME} value has spaces or stray characters. Paste it again."


def load_key(env_file: pathlib.Path = ENV_FILE, environ=os.environ) -> str:
    """Return the key from the environment, or else from .env, or an empty string."""
    from_environment = environ.get(KEY_NAME, "").strip()
    if from_environment:
        return from_environment
    if not env_file.exists():
        return ""
    for line in env_file.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.partition("=")
        if separator and name.strip() == KEY_NAME:
            return value.strip().strip("\"'")
    return ""
