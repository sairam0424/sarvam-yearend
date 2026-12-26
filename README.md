# Say after me

Talk about your day in your own language. Get four short lines, hear each one, and say it back.

Posting a video is hard when you don't know what to say. This is a practice tool for that
moment: it turns what you already told it into lines short enough to say in one breath,
then reads each one to you and waits while you say it. The last line is a question to your
viewers.

Solo build for the Sarvam AI Year-End Hackathon, 25 to 30 December 2026. Work in progress.

## How it works

The browser records up to 29 seconds and sends it to a small server on your computer, which
holds the API key. The server calls three Sarvam APIs in turn:

| Step | Model |
|---|---|
| Your speech to text, in the language you spoke | `saaras:v4` |
| Text to four short lines | `sarvam-105b-conversations` |
| Each line read aloud | `bulbul:v4-flash` |

Lines can be in Hindi, Bengali, Tamil, Telugu, Gujarati, Kannada, Malayalam, Marathi,
Punjabi, Odia or English: the language you spoke, or another one you pick.

## Run it

You need Python 3.9 or later and nothing else.

1. Create an API key at https://indus.sarvam.ai/key-management. The value is shown only once.
2. Create a file named `.env` in this folder with one line: `SARVAM_API_KEY=` followed by your key.
3. Check it with `python3 scripts/check_key.py`.
4. Start the app with `python3 app.py`, then open http://127.0.0.1:8000.

`.env` is git-ignored. Never commit a key.

## Tests

```
python3 -m unittest discover -s tests -t .
python3 scripts/smoke_live.py
```

The first runs offline. The second makes one real round trip through all three APIs and
uses about one credit.

## Privacy and safety

- Your recording is sent to Sarvam to be turned into text. The app does not write it to disk.
- The voice that reads the lines is AI-generated.
- The server listens on this computer only and refuses requests that other web pages send it.
- It has no sign-in, rate limit or spending cap: other programs on your computer can call it.
  Stop it when you are not using it, and do not put it on a public address as it is.

## Make it yours

`sayafterme/line_style.py` holds the few sentences that decide how the lines sound. Change
them, stop the app (Ctrl+C), run `python3 app.py` again, then talk to it.
