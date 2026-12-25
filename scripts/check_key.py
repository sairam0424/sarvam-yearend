#!/usr/bin/env python3
"""Check that the Sarvam API key works, without ever printing it."""

import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

ENV_FILE = pathlib.Path(__file__).resolve().parent.parent / ".env"
KEY_NAME = "SARVAM_API_KEY"
URL = "https://api.sarvam.ai/translate"
PAYLOAD = {
    "input": "Hello, how are you?",
    "source_language_code": "en-IN",
    "target_language_code": "hi-IN",
}
TIMEOUT_SECONDS = 30


def load_key() -> str:
    """Return the key from the environment, or else from .env, or an empty string."""
    from_environment = os.environ.get(KEY_NAME, "").strip()
    if from_environment:
        return from_environment
    if not ENV_FILE.exists():
        return ""
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.partition("=")
        if separator and name.strip() == KEY_NAME:
            return value.strip().strip("\"'")
    return ""


def main() -> int:
    key = load_key()
    if not key:
        print(f"No key found. Add your key after {KEY_NAME}= in {ENV_FILE}")
        return 2
    request = urllib.request.Request(
        URL,
        data=json.dumps(PAYLOAD).encode(),
        headers={"api-subscription-key": key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = json.load(response)
    except urllib.error.HTTPError as error:
        print(f"HTTP {error.code}: {error.read().decode(errors='replace')[:300]}")
        return 1
    except urllib.error.URLError as error:
        print(f"Could not reach Sarvam: {error.reason}")
        return 1
    print(f"Key works. Hindi: {body['translated_text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
