#!/usr/bin/env python3
"""Check that the Sarvam API key works, without ever printing it."""

import json
import pathlib
import sys
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from sayafterme.config import ENV_FILE, KEY_NAME, key_problem, load_key  # noqa: E402

URL = "https://api.sarvam.ai/translate"
PAYLOAD = {
    "input": "Hello, how are you?",
    "source_language_code": "en-IN",
    "target_language_code": "hi-IN",
}
TIMEOUT_SECONDS = 30


def main() -> int:
    key = load_key()
    if not key:
        print(f"No key found. Add your key after {KEY_NAME}= in {ENV_FILE}")
        return 2
    problem = key_problem(key)
    if problem:
        print(problem)
        return 2
    request = urllib.request.Request(URL, data=json.dumps(PAYLOAD).encode())
    # Unredirected: the key must never follow a redirect to another address.
    request.add_unredirected_header("api-subscription-key", key)
    request.add_unredirected_header("Content-Type", "application/json")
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
