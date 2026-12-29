# Say after me

Talk once, shoot a reel. Tell Mithu, the parrot, about your day, get four short lines in your
language (or one you are learning), hear each one, say it back, then record yourself saying them,
with the lines burned into the video as captions.

**[Try it live](https://say-after-me.onrender.com)** · **[Watch the demo video](https://drive.google.com/file/d/1YzGUDUG1PILIFQEnIt5IMV_2RE4yYnZi/view?usp=sharing)** (made before the say-back check, the camera step and the current design were added)

The live copy runs on a free host. It asks for its own front page every 10 minutes so the host
does not put it to sleep. If you still see a 502 page, reload every minute or so:
waking has taken up to about four minutes.

Posting a video is hard when you don't know what to say. This is a practice tool for that
moment: it turns what you already told it into lines short enough to say in one breath,
then reads each one to you and leaves you time to say it. "Check what I say" is ticked when the
page opens; it shows which words of the line were picked up from you. The last line is a
question to your viewers. If you say very little, a few words about one thing or two, the other
lines are questions to your viewers rather than made-up details.

Solo build for the Sarvam AI Year-End Hackathon, 25 to 30 December 2026.

## Try it

1. Open the [live copy](https://say-after-me.onrender.com). There is no sign-in. To look before
   you talk, press **Watch a sample** (a ready-made captioned reel in Hindi, Tamil, Bengali or
   English, with voice and no microphone) or **Try an example first** (four ready-made lines).
2. To get lines in a language other than the one you speak, pick it under **Lines in** first.
   **Tone** (Natural, Fun, Calm or Hype) changes how the lines sound: Hype ends every statement
   with “!”, Calm never uses one, and Fun usually opens with a small exclamation.
3. Press **Start talking**, allow the microphone, say three or four sentences about your day,
   then press **Stop**. Recording stops by itself at 29 seconds. Or pick a topic (**My day**,
   **Behind the scenes**, **A tip I learned**) to start with a question on screen.
4. Press **Practise all four**. One line at a time fills the screen: it is read aloud while
   each word lights up, then it is your turn to say it back. **Hear it** does the same for one
   line without leaving the list.
5. With **Check what I say** ticked, words that were picked up get a solid underline, words
   that were not get a dotted one, and **Sarvam heard** shows what was written down. Some words
   are left unmarked, and if very little matches, nothing is marked.
6. **English letters** shows each line in Latin letters (not offered for English lines). If
   the lines are in a different language from the one you spoke, **What it means** shows each one
   in the language you spoke. **Slower voice** reads at three quarters of the speed and leaves longer to answer.
   **Hear mine** plays your last checked turn back to you. **Rewrite** makes one line
   **Punchier**, **Shorter** or **Easier to say** (the model is told to add nothing new), and **Undo**
   brings the old words back. After a checked turn the line says whether you were faster or
   slower than the voice, whether you paused for long, and any "um"s; **How you spoke** sums
   that up for all four. There is no score.
7. After practising, **Practise the missed lines** goes back to the lines with words that were
   not picked up.
8. **Record your reel** shows your lines over the front camera while you film, one at a time
   (tap **Next line**), and draws each one into the video as a caption, in one of three styles
   (**Label**, **Bold**, **Poster**) or **Off**. A preview shows where it will sit. Keep up to
   three takes, watch them, delete the ones you do not want, then save or share. The video stays
   on your device unless you share it.
9. **Caption and hashtags** writes the text to post with your reel, from your four lines.
   **Copy lines** copies the lines themselves.
10. If the app does not answer, **Send it again** resends the same recording: you do not have
    to say it twice.

The page remembers, in your browser only, the days on which you practised all four lines.

## How it works

The browser records up to 29 seconds and sends it to a small server, which holds the API
key. You run that server on your own computer, or as a public copy (below). The server calls
these Sarvam models:

| Step | Model |
|---|---|
| Your speech to text, in the language you spoke | `saaras:v4` |
| Text to four short lines | `sarvam-105b-conversations` |
| Each line read aloud | `bulbul:v4-flash` |
| Your turn turned into text and compared with the line | `saaras:v4` |
| **English letters**, only when you ask | `sarvam-105b-conversations` |
| **What it means**, only when you ask | `mayura:v1` |
| **Rewrite**, only when you ask | `sarvam-105b-conversations` |
| **Caption and hashtags**, only when you ask | `sarvam-105b-conversations` |

You can ask for lines in Hindi, Bengali, Tamil, Telugu, Gujarati, Kannada, Malayalam, Marathi,
Punjabi, Odia or English: the language you spoke, or another one you pick. If you pick none and
speak a language outside this list, the lines come in English.

- Speech to text works out which language you spoke.
- Each of the 11 languages has its own Bulbul voice.
- If the chat model's reply is not four usable lines, it is asked once more with a JSON schema.
- The chat model is told to add no name, number, place, event, plan, feeling or opinion that you
  did not say, and it runs at temperature 0.2.
- The example lines are written by hand, so showing them calls no model. Their voices, English
  letters and meanings are bought once and then kept until the server restarts.
- **English letters** come from the chat model. Sarvam's Transliterate endpoint, tried with
  real calls, swapped in words from other languages on lines that were not Hindi or Marathi.
- **How you spoke** uses the time speech to text gives each word of your turn. Pace is compared
  with the AI voice reading the same line, because no single speed fits every language. A filler that
  the line itself has counts only for the extra times you say it.
- A rewritten line is checked before you see it: it still uses your line's script, it has no new
  number written in digits, a statement is still a statement and a question still a question, and
  it is at most 200 characters. The model is also told to keep it to at most 12 words and to add
  nothing new.
- The camera step uses only the browser: it draws the captions, records, plays back, saves and
  shares without any request to the server.
- **Watch a sample** plays voice clips made once from hand-written lines (`web/sample/`), so it
  calls no model. Its word-by-word highlight uses the word times speech to text gave for those
  clips; on your own lines the highlight is estimated from the letters in each word.
- A caption is checked before you see it: your lines' script, no new numbers written in digits,
  no @ names or links written with `://` or `www.`, and three to six hashtags.
- The page uses Anek (Ek Type) in Latin and nine Indian scripts and Shrikhand for the Latin
  headlines, served by the app itself, under the SIL Open Font License (`web/fonts/OFL.txt`).

### What the check does and does not tell you

The words speech to text picked up have a solid underline, the ones it did not have a dotted
one, and there is no score. It is not a judge of pronunciation: speech to text often writes
the right word for one that was said badly. When something else was heard in a word's place
and the difference may only be in the writing, the word is left unmarked rather than called
a miss: a number, a short form such as "I'm", a word in another script, or a longer Indian
word spelled almost the same way. So a wrong number can go unmarked. If fewer than a third
of the words it can check match, nothing is marked. The microphone records only during your
turn. It is also opened for a moment when you press Practise or Hear it, so that the browser
can ask your permission before the line plays. Untick the box to turn the check off, even
during a turn.

A line without digits is written down in Sarvam's `verbatim` mode, so that "two" comes back
as "two" and not "2". A line with digits uses `transcribe` mode.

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

## Put a public copy online

The app has a public mode for a Render web service. It needs a free Upstash Redis database to
count what has been spent, because Render's free service forgets everything when it sleeps.

1. Create a second Sarvam API key for the server, so you can delete it without touching yours.
2. Create an Upstash Redis database and copy its REST address and token.
3. On Render, make a web service from this repository with the Python runtime.
   Build command: `pip install -r requirements.txt`. Start command: `python3 app.py`.
   Leave the health check path empty.
4. Add these environment variables:

| Name | Value |
|---|---|
| `SARVAM_API_KEY` | the server's own key |
| `UPSTASH_REDIS_REST_URL` | from Upstash |
| `UPSTASH_REDIS_REST_TOKEN` | from Upstash |
| `DAILY_CAP_CREDITS` | optional, 100 if not set |
| `TOTAL_CAP_CREDITS` | optional, 400 if not set |
| `KEEP_AWAKE_UNTIL` | optional, `2027-01-15` if not set; a past date lets the service sleep |

Public mode switches on when `RENDER_EXTERNAL_HOSTNAME` is set, which Render does itself. It
will not start without the two Upstash values. A free service sleeps after 15 idle minutes. In
our tries the first request after that got a 502 page at once, and reloading brought the page up
after anything from about 15 seconds to about 4 minutes. Lines left on an open page expire. So
the public copy asks for its own front page every 10 minutes until `KEEP_AWAKE_UNTIL`. That
cannot wake a service that is already asleep, so a scheduled GET from outside (for example with
Upstash QStash) is a second guard. Render gives each workspace 750 free hours a month in total,
and one service awake all month uses up to 744, so pause both once nobody needs the demo.

Once it is up, make one recording. A wrong token does not stop the app from starting; it shows
then, as a message that the demo is paused. Paste the values without quotes, and use the token
that can write, not the read-only one. Share the `onrender.com` address: a custom domain is
refused.

Upstash deletes a free database that gets no requests for about 30 days, and emails first.

### Limits on a public copy

- Each call is charged to the counter before it is made: 0.40 credits for a recording, 0.0025
  for each character read aloud, 0.30 for each turn checked, 0.0025 for each character shown in
  English letters, translated or rewritten, and the same for a caption's four lines with a floor
  of 0.06. These are set above Sarvam's list
  prices. A call that reaches Sarvam is never refunded; a call a cap refuses is not charged.
- If the counter cannot be reached, nothing is spent.
- The daily cap resets at 00:00 UTC, which is 5:30 in India.
- One visitor: 3 recordings a minute and 10 a day; 12 voice lines and 12 checked turns a
  minute, and 40 of each a day; 16 lines in English letters, translated or rewritten a minute,
  and 48 a day.
- Everyone together: 10 recordings, 40 voice lines, 40 checked turns and 40 readings a minute,
  8 calls at once.
- Only lines the server wrote can be read aloud, checked, rewritten or captioned. A recording can be 2 MB at most,
  and a turn 1 MB.

The daily and total caps are the firm limit. The per-visitor limits depend on the visitor
address the host passes on. They count tries, failed ones included, and are kept in memory, so
they start again whenever the service sleeps, restarts or is redeployed.

The total cap never resets. A full practice with the check on counts as about 2 credits, and
English letters and meanings add less than 1 more, so 400 is around 150 to 200 practices; raise `TOTAL_CAP_CREDITS` if you need more.

## Privacy and safety

- Your recording, and each turn while "Check what I say" is ticked (it is ticked when the page
  opens), goes to the server and on to Sarvam to be turned into text. The words from your
  recording then go to Sarvam's chat model to write the lines, and all four lines go to Sarvam's
  voice model as soon as they appear, so they are ready to be read aloud. A line goes back to the
  chat model when you ask for English letters or a rewrite (all four for a caption), and to
  Sarvam's translation service when you ask for its meaning.
  The app writes no audio to disk, and **Hear mine** plays your turn from the page's own memory.
- The camera step records video and sound in the browser only. Nothing from it is sent to the
  server or to Sarvam, and every take is deleted when you close that screen unless you saved it.
- The days you practised are kept in your browser's storage; clearing site data removes them.
- The voice that reads the lines is AI-generated.
- On your computer the server listens to that computer only and refuses requests that other
  web pages send it. It has no rate limit or spending cap there: other programs on your
  computer can call it. Stop it when you are not using it.
- A public copy has the limits above and no sign-in: anyone with the link can use it until a
  limit is reached. Its log holds the path, the result, the charge, a short visitor
  fingerprint and whether the address came from the host's header, and no address, recording
  or words.

## Change how it behaves

- `sayafterme/line_style.py` holds the sentences that tell the chat model how lines should
  sound; the extra sentences for the Fun, Calm and Hype tones are `TONES` in
  `sayafterme/lines.py`.
- `sayafterme/word_match.py` decides when a word speech to text heard counts as the word in the
  line. Today a word counts when it is the same once case, punctuation and a few ways of writing
  one sound have been evened out. A word heard as two, or two heard as one, also counts (that
  rule is in `sayafterme/heard.py`).

Change either, run the tests, stop the app (Ctrl+C) and run `python3 app.py` again.
