# sarvam-yearend

Solo build for the Sarvam AI Year-End Hackathon, 25 to 30 December 2026: a voice-first app for Indian languages.

Work in progress.

## Setup

1. Create an API key at https://indus.sarvam.ai/key-management. The value is shown only once.
2. Create a file named `.env` in this folder with one line: `SARVAM_API_KEY=` followed by your key.
3. Check it with `python3 scripts/check_key.py` (Python 3.8 or later, no packages).

`.env` is git-ignored. Never commit a key.
