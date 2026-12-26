#!/usr/bin/env python3
"""One real round trip through all three Sarvam APIs, about one credit.

Speaks a Hindi sentence, listens to it, writes four lines from what was heard,
then speaks the first line. Never prints the key.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from sayafterme import config, sarvam, server  # noqa: E402

SAMPLE = "आज मैंने पहली बार घर पर पनीर बनाया। वह थोड़ा टूट गया, लेकिन सबको स्वाद बहुत पसंद आया।"


def main() -> int:
    key = config.load_key()
    if not key:
        print(
            f"No key found. Add your key after {config.KEY_NAME}= in {config.ENV_FILE}"
        )
        return 2
    problem = config.key_problem(key)
    if problem:
        print(problem)
        return 2
    client = sarvam.SarvamClient(key)
    try:
        recording = client.speak(SAMPLE, "hi-IN")
        print(f"Text to speech: {len(recording)} bytes")
        result = server.write_lines(
            client, recording, "audio/mpeg", config.AUTO_LANGUAGE
        )
        print(f"Heard ({result['spoken_language']}): {result['transcript']}")
        for number, line in enumerate(result["lines"], 1):
            print(f"  {number}. {line}")
        voice = client.speak(result["lines"][0], result["language"])
        print(f"Line 1 spoken: {len(voice)} bytes")
    except sarvam.SarvamError as error:
        print(f"Failed: {error.message}\n{error.detail}")
        return 1
    except server.Refused as error:
        print(f"Failed: {error.message}")
        return 1
    print("All three APIs work together.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
