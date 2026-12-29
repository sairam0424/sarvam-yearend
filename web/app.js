"use strict";

const MAX_SECONDS = 29; // Sarvam's speech-to-text takes at most 30 seconds.
const RECORDING_TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
const PRACTISE_LABEL = "Practise all four";
const FALLBACK_ERROR = "Something went wrong. Try again.";
const NO_ANSWER =
  location.hostname === "127.0.0.1"
    ? "The app on this computer did not answer. Is it still running?"
    : "The app did not answer. Wait a moment and try again.";
// Covers a blocked microphone and a question the person closed: a browser reports both alike.
const MIC_ERRORS = {
  NotAllowedError:
    "The microphone was not allowed. Tap the button again and choose Allow. If no question appears, turn it on for this site in your browser’s settings.",
  NotFoundError: "No microphone was found. Connect one and try again.",
  NotReadableError:
    "Another app is using the microphone. Close it and try again.",
};

const SMALLEST_LINE_PX = 17;
const SMALLEST_STAGE_PX = 22;
// What the foot of the practice stage takes: Stop, the time left, the voice and the switch.
const STAGE_FOOT_PX = 200;
// A word's share of the voice's time goes by its letters and numbers.
const SPOKEN_LETTER = /[\p{L}\p{N}]/gu;
const SLOW_RATE = 0.75;
// Said to a screen reader, since the text lands under lines it may have passed.
const AID_ARRIVED = {
  roman: "English letters are under each line.",
  meaning: "The meaning is under each line.",
};
// Browsers built into other apps often refuse the microphone without asking.
const IN_APP = /; wv\)|FBAN|FBAV|Instagram|Line\//.test(navigator.userAgent);
const ASK_HINT_MS = 4000;
// A free server that was asleep can take most of a minute: say so instead of going quiet.
const WAIT_NOTES = [
  [12_000, "Still writing your four lines…"],
  [
    30_000,
    "Still working. If the app was asleep, waking it can take a minute.",
  ],
];

const byId = (id) => document.getElementById(id);
const aiNote = document.querySelector(".ai-note");
const recordButton = byId("record");
const recordLabel = recordButton.querySelector(".label"); // the icon beside it stays
const ghost = byId("ghost");
const clock = byId("clock");
const languageSelect = byId("language");
const statusLine = byId("status");
const result = byId("result");
const resultTitle = byId("result-title");
const said = byId("said");
const list = byId("lines");
const practiseButton = byId("practise");
const steps = byId("steps");
const resendButton = byId("resend");
const slowButton = byId("slow");
const missedButton = byId("missed");
const exampleButton = byId("example");
const aidButtons = { roman: byId("roman"), meaning: byId("meaning") };
let aidsOn = { roman: false, meaning: false };

let recorder = null;
let ticker = 0;
let lines = [];
let isExample = false; // the lines on screen are the ready-made ones
let practising = false;
let unsent = null; // the last take, while it is still worth sending again
let screenLock = Promise.resolve(null);
let slow = false; // stays on from one take to the next
// Voices and reading aids bought for this take's lines, so that "Undo" is never paid for
// twice. New lines empty it.
let bought = {};
let turns = new AbortController(); // Aborting it stops whatever is playing or counting down.

// One audio element for every line: Safari only lets a page play sound later through an
// element that was first started by a tap.
const player = new Audio();
let playerUnlocked = false;

function tell(message, kind = "") {
  statusLine.textContent = message;
  statusLine.className = `status ${kind}`.trim();
}

async function errorFrom(response) {
  try {
    return (await response.json()).error || FALLBACK_ERROR;
  } catch {
    return FALLBACK_ERROR;
  }
}

/* ---- recording ---- */

// The old lines leave the screen while a new take is made, so nothing can play into it.
function hideResult(hide) {
  result.hidden = hide || lines.length === 0;
  // Stays on during a new take, so that the button does not move under the finger.
  document.body.classList.toggle("has-lines", lines.length > 0);
  placeLanguage();
}

// Once there are lines the language sits beside "Talk again"; before, under the questions.
function placeLanguage() {
  const label = languageSelect.closest("label");
  if (lines.length) clock.before(label);
  else document.querySelector(".choices").append(label);
}

function showRecordButton() {
  recordButton.classList.remove("recording");
  recordButton.classList.toggle("again", lines.length > 0);
  recordLabel.textContent =
    lines.length && !isExample ? "Talk again" : "Start talking";
}

// `prompt` is the question the person picked to talk about, if they picked one.
async function startRecording(prompt = "") {
  stopPlayback();
  wakeMeter();
  if (!navigator.mediaDevices || !window.MediaRecorder) {
    tell("This browser cannot record. Try a recent Chrome or Safari.", "error");
    return;
  }
  recordButton.disabled = true;
  offerExample(false);
  hideResult(true);
  let stream = null;
  const hint = setTimeout(
    () => tell("To start, choose Allow in your browser’s question."),
    ASK_HINT_MS,
  );
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    clearTimeout(hint);
    beginRecording(stream, prompt);
  } catch (error) {
    if (stream) stream.getTracks().forEach((track) => track.stop());
    hideResult(false);
    offerExample(true);
    tell(micProblem(error), "error");
  } finally {
    clearTimeout(hint);
    recordButton.disabled = false;
  }
}

// Not offered while a take is being made: its answer would be talked over.
function offerExample(offered) {
  exampleButton.hidden = !offered;
}

function micProblem(error) {
  const message =
    MIC_ERRORS[error.name] || "Could not start recording. Try again.";
  return IN_APP && error.name === "NotAllowedError"
    ? `${message} Or open this page in Chrome or Safari.`
    : message;
}

function beginRecording(stream, prompt) {
  const mimeType = RECORDING_TYPES.find((type) =>
    MediaRecorder.isTypeSupported(type),
  );
  const active = new MediaRecorder(stream, mimeType ? { mimeType } : {});
  let chunks = [];
  active.addEventListener("dataavailable", (event) => {
    chunks = [...chunks, event.data];
  });
  active.addEventListener("stop", () => {
    clearInterval(ticker);
    stopMeter(stream);
    drawRing(null);
    document.body.classList.remove("recording");
    stream.getTracks().forEach((track) => track.stop());
    recorder = null;
    clock.hidden = true;
    showRecordButton();
    requestLines(new Blob(chunks, { type: active.mimeType }));
  });

  active.start();
  recorder = active;
  keepUnsent(null);
  wakeServer();
  recordButton.classList.remove("again");
  recordButton.classList.add("recording");
  recordLabel.textContent = "Stop";
  document.body.classList.add("recording");
  tell(
    prompt
      ? `${prompt} Answer in three or four sentences, then press Stop.`
      : "Listening. Speak in your own language: three or four sentences.",
  );
  startMeter(stream, byId("wave"));
  startClock();
}

function startClock() {
  const startedAt = Date.now();
  const show = () => {
    const seconds = Math.floor((Date.now() - startedAt) / 1000);
    clock.textContent = `0:${String(seconds).padStart(2, "0")} of 0:${MAX_SECONDS}`;
    drawRing(Math.min((Date.now() - startedAt) / (MAX_SECONDS * 1000), 1));
    if (seconds >= MAX_SECONDS) stopRecording();
  };
  clock.hidden = false;
  show();
  ticker = setInterval(show, 250);
}

function stopRecording() {
  if (recorder && recorder.state === "recording") recorder.stop();
}

function keepUnsent(recording) {
  unsent = recording;
  resendButton.hidden = !recording;
}

// A 429 or a 5xx is about the wait or about us, not about what was recorded.
const worthResending = (status) => status === 429 || status >= 500;

// Wakes a sleeping server while the person talks, so that they wait less afterwards.
const wakeServer = () => fetch("/", { method: "HEAD" }).catch(() => {});

// Returns what takes the notes away again.
function noteTheWait() {
  const timers = WAIT_NOTES.map(([after, note]) =>
    setTimeout(tell, after, note, "busy"),
  );
  return () => timers.forEach(clearTimeout);
}

// The picked tone. "Natural" has no value and sends nothing.
function toneQuery() {
  const tone = document.querySelector('input[name="tone"]:checked')?.value;
  return tone ? `&tone=${encodeURIComponent(tone)}` : "";
}

async function requestLines(recording) {
  if (!recording.size) {
    hideResult(false);
    offerExample(true);
    tell("Nothing was recorded. Try again.", "error");
    return;
  }
  recordButton.disabled = true;
  recordLabel.textContent = "Writing…";
  offerExample(false);
  keepUnsent(null);
  tell("Writing your four lines…", "busy");
  ghost.hidden = false;
  document.body.classList.add("busy");
  const stopWaitNotes = noteTheWait();
  let arrived = false;
  // The dropdown can change while we wait, so remember what was asked for.
  const wanted = languageSelect.value;
  try {
    const response = await fetch(
      `/api/lines?language=${encodeURIComponent(wanted)}${toneQuery()}`,
      {
        method: "POST",
        headers: { "Content-Type": recording.type || "audio/webm" },
        body: recording,
      },
    );
    if (!response.ok) {
      const refusal = await response.json().catch(() => ({}));
      if (worthResending(response.status) && !refusal.final)
        keepUnsent(recording);
      tell(refusal.error || FALLBACK_ERROR, "error");
      return;
    }
    showLines(await response.json(), wanted);
    arrived = true;
  } catch {
    keepUnsent(recording);
    tell(NO_ANSWER, "error");
  } finally {
    stopWaitNotes();
    ghost.hidden = true;
    document.body.classList.remove("busy");
    recordButton.disabled = false;
    offerExample(true);
    hideResult(false);
    showRecordButton();
    fitAll();
    // Measuring above started the script's font download; fit again once it is here.
    document.fonts.ready.then(fitAll);
    if (arrived) {
      practiseButton.focus({ preventScroll: true });
      // On a phone the lines land below the first screen: bring them up under the message.
      if (list.getBoundingClientRect().bottom > window.innerHeight) {
        const below = statusLine.offsetHeight + 8;
        window.scrollBy(0, result.getBoundingClientRect().top - below);
      }
    }
  }
}

/* ---- the four lines ---- */

// "od-IN" is what Sarvam calls Odia; the web's own tag for it is "or-IN".
const webLanguage = (code) => (code === "od-IN" ? "or-IN" : code);

function languageName(code) {
  const option = [...languageSelect.options].find(
    (each) => each.value === code,
  );
  return (option && option.dataset.name) || "";
}

// A public copy sends a token with each line and reads aloud only lines that carry one.
async function fetchSpeech(text, language, token) {
  const response = await fetch("/api/speak", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, language, token }),
  });
  if (!response.ok) throw new Error(await errorFrom(response));
  return URL.createObjectURL(await response.blob());
}

// "roman": the line in English letters. "meaning": what it says, in `target`.
async function fetchReading(aid, line, target) {
  const response = await fetch("/api/reading", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      aid,
      target,
      text: line.text,
      language: line.language,
      token: line.token,
    }),
  });
  if (!response.ok) throw new Error(await errorFrom(response));
  return (await response.json()).text;
}

function element(tag, className, text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function makeLine(text, language, number, token, meaningIn) {
  const item = element("li", "line");
  const words = element("p", "words", text);
  words.lang = webLanguage(language);
  const roman = element("p", "aid roman");
  roman.lang = `${webLanguage(language).split("-")[0]}-Latn`;
  const meaning = element("p", "aid meaning");
  meaning.lang = webLanguage(meaningIn);
  roman.hidden = true;
  meaning.hidden = true;
  const hear = element("button", "hear", "Hear it");
  hear.type = "button";
  hear.setAttribute("aria-label", `Hear it, line ${number}`);
  const mine = element("button", "mine", "Hear mine");
  mine.type = "button";
  mine.setAttribute("aria-label", `Hear mine, line ${number}`);
  mine.hidden = true;
  const plays = element("div", "plays");
  plays.append(hear, mine);
  const cue = element("div", "cue");
  const turn = element("span", "turn");
  const bar = element("progress", "bar");
  bar.max = 1;
  bar.value = 0;
  bar.setAttribute("aria-hidden", "true");
  cue.append(turn, bar);
  const results = element("div", "report"); // not "report": that is check.js's function
  results.setAttribute("aria-live", "polite");
  item.append(words, roman, meaning, plays, cue, results);

  let take = null; // The person's last checked turn. It never leaves the page to be replayed.
  const line = {
    number,
    text,
    language,
    token,
    meaningIn,
    item,
    words,
    roman,
    meaning,
    turn,
    bar,
    report: results,
    attempt: 0, // counts turns, so that a late answer cannot mark a newer one
    voiceSeconds: 0, // how long the voice took over it: the measure for the person's pace
    spoke: null, // how the person said it last, once checked
    pace: "", // "faster", "same" or "slower" than the voice
    audio() {
      return buyOnce(["voice", language, text], () =>
        fetchSpeech(text, language, token),
      );
    },
    read(aid) {
      return buyOnce([aid, meaningIn, language, text], () =>
        fetchReading(aid, this, meaningIn),
      );
    },
    keepTake(recording) {
      this.forgetTake();
      take = URL.createObjectURL(recording);
      mine.hidden = false;
    },
    forgetTake() {
      if (take) URL.revokeObjectURL(take);
      take = null;
      mine.hidden = true;
    },
    release() {
      this.attempt += 1; // a late answer for a line that is gone says nothing
      this.forgetTake();
    },
  };
  mine.addEventListener("click", () => {
    stopPlayback();
    tell("");
    player.defaultPlaybackRate = 1; // their own voice at its own speed
    player.src = take;
    player.play().catch((error) => {
      // Tapping something else before it starts is not a fault.
      if (error.name !== "AbortError") report(line, [playbackMessage(error)]);
    });
  });
  hear.addEventListener("click", async () => {
    stopPlayback();
    unlockPlayer();
    wakeMeter();
    tell("");
    const { signal } = turns;
    const listening = await mayListen();
    if (signal.aborted) return;
    if (await takeTurn(line, signal, listening)) tell("");
  });
  offerRewrite(line, plays);
  return line;
}

// A rewritten line is a new line in the old one's place, with its own voice and marks.
// `focus`: the keyboard was on the old line, so it goes to the new one.
function replaceLine(old, text, token, focus) {
  const line = makeLine(
    text,
    old.language,
    old.number,
    token,
    old.meaningIn,
  );
  old.item.replaceWith(line.item);
  lines = lines.map((each) => (each === old ? line : each));
  old.release();
  Object.keys(aidsOn).forEach((aid) => showAid(line, aid));
  fitWords(line.words);
  line.audio().catch(() => {});
  offerMissed();
  showDelivery();
  aiNote.hidden = false; // a rewrite of an example line is the model's own
  if (focus) line.item.querySelector(".hear").focus({ preventScroll: true });
  return line;
}

// What `ask` answers, asked once per `key`. A failure is forgotten, so it can be retried.
function buyOnce(key, ask) {
  const name = key.join("\n");
  if (!bought[name]) {
    const asked = ask().catch((error) => {
      const { [name]: failed, ...rest } = bought;
      if (failed === asked) bought = rest;
      throw error;
    });
    bought = { ...bought, [name]: asked };
  }
  return bought[name];
}

function forgetBought() {
  Object.entries(bought)
    .filter(([name]) => name.startsWith("voice\n"))
    .forEach(([, speech]) => speech.then(URL.revokeObjectURL, () => {}));
  bought = {};
}

function showLines(data, wanted) {
  stopPlayback();
  lines.forEach((line) => line.release());
  forgetBought();
  // A meaning is worth showing only when the lines are not in the language spoken.
  const meaningIn =
    data.spoken_language !== data.language && languageName(data.spoken_language)
      ? data.spoken_language
      : "";
  lines = data.lines.map((text, index) =>
    makeLine(text, data.language, index + 1, data.tokens?.[index], meaningIn),
  );
  byId("announce").textContent = "";
  // New lines start with the aids off: each one costs a call.
  aidsOn = { roman: false, meaning: false };
  Object.values(aidButtons).forEach((button) =>
    button.setAttribute("aria-pressed", "false"),
  );
  aidButtons.roman.hidden = data.language === "en-IN";
  aidButtons.meaning.hidden = !meaningIn;

  isExample = Boolean(data.example);
  aiNote.hidden = isExample;
  const written = languageName(data.language);
  resultTitle.textContent = isExample
    ? `An example in ${written}`
    : `Your four lines in ${written}`;
  said.replaceChildren(...heardNodes(data));
  list.replaceChildren(...lines.map((line) => line.item));
  offerMissed(); // the new lines have none
  showDelivery(); // and nothing to say about how they were said
  // Fetch the voices now so that each line plays the moment it is asked for.
  lines.forEach((line) => line.audio().catch(() => {}));

  const fellBack = wanted === "auto" && data.spoken_language !== data.language;
  let next = "Press “Practise all four”, then say each line after you hear it.";
  if (fellBack)
    next =
      "I can’t write lines in that language yet, so these are in English. Change “Lines in” at the top.";
  if (isExample)
    next = "An example. Press “Practise all four”, or talk to make your own.";
  tell(next);
}

// What was said, under the lines.
function heardNodes(data) {
  if (data.example)
    return ["This is an example, not made from anything you said."];
  const heardName = languageName(data.spoken_language);
  const words = element("span", "", data.transcript);
  if (heardName) words.lang = webLanguage(data.spoken_language);
  return [heardName ? `Heard in ${heardName}: ` : "You said: ", words];
}

// Four ready-made lines, so the app can be tried before anyone talks.
async function showExample() {
  const language = languageSelect.value === "en-IN" ? "en-IN" : "hi-IN";
  exampleButton.disabled = true;
  tell("Getting the example…", "busy");
  try {
    const response = await fetch("/api/example", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language }),
    });
    if (!response.ok) {
      tell(await errorFrom(response), "error");
      return;
    }
    const data = await response.json();
    // They may have started talking while it was on its way: theirs comes first.
    if (recorder || recordButton.disabled) return;
    showLines(data, language);
    hideResult(false);
    showRecordButton();
    fitAll();
    document.fonts.ready.then(fitAll);
    practiseButton.focus({ preventScroll: true });
  } catch {
    tell(NO_ANSWER, "error");
  } finally {
    exampleButton.disabled = false;
  }
}

// Shows or hides one reading aid under a line, asking for it the first time.
async function showAid(line, aid) {
  const node = line[aid];
  node.hidden = !aidsOn[aid];
  if (node.hidden) return;
  if (!node.textContent || node.classList.contains("failed"))
    node.textContent = "…";
  node.classList.remove("failed");
  try {
    node.textContent = await line.read(aid);
  } catch (error) {
    node.classList.add("failed");
    node.textContent = error.name === "TypeError" ? NO_ANSWER : error.message;
  }
}

async function toggleAid(aid) {
  aidsOn = { ...aidsOn, [aid]: !aidsOn[aid] };
  aidButtons[aid].setAttribute("aria-pressed", String(aidsOn[aid]));
  const asked = lines;
  await Promise.all(asked.map((line) => showAid(line, aid)));
  if (asked !== lines || !asked.length) return;
  if (!aidsOn[aid]) {
    byId("announce").textContent = "";
    return;
  }
  const failed = asked.find((line) => line[aid].classList.contains("failed"));
  byId("announce").textContent = failed
    ? failed[aid].textContent
    : AID_ARRIVED[aid];
}

// The very large type of the practice stage must also end above its foot.
function tooTall(words) {
  if (!document.body.dataset.stage || !words.clientWidth) return false;
  const bottom = words.closest(".line").getBoundingClientRect().bottom;
  return bottom + window.scrollY > window.innerHeight - STAGE_FOOT_PX;
}

// A long word in an Indian script can be wider than a phone: make the line a little
// smaller before the browser splits the word.
function fitWords(words) {
  words.style.fontSize = "";
  words.style.overflowWrap = "normal";
  let size = parseFloat(getComputedStyle(words).fontSize);
  const smallest = document.body.dataset.stage
    ? SMALLEST_STAGE_PX
    : SMALLEST_LINE_PX;
  while (
    size > smallest &&
    (words.scrollWidth > words.clientWidth || tooTall(words))
  ) {
    size -= 1;
    words.style.fontSize = `${size}px`;
  }
  words.style.overflowWrap = "";
}

const fitAll = () => lines.forEach((line) => fitWords(line.words));

/* ---- following the voice word by word ---- */

// The line in spans, one to a word, each with the share of the audio at which it ends.
function startReading(line) {
  const parts = line.text.split(/(\s+)/).filter(Boolean);
  const weights = parts.map((part) =>
    /\S/.test(part) ? Math.max(1, (part.match(SPOKEN_LETTER) || []).length) : 0,
  );
  const total = weights.reduce((sum, weight) => sum + weight, 0);
  const nodes = parts.map((part, index) =>
    weights[index] ? element("span", "w", part) : part,
  );
  let done = 0;
  line.reading = nodes.flatMap((node, index) => {
    if (!weights[index]) return [];
    done += weights[index];
    return [{ node, end: done / total }];
  });
  line.words.replaceChildren(...nodes);
}

function markWord(line, share) {
  if (!line.reading) return;
  const current =
    line.reading.find((word) => share < word.end) || line.reading.at(-1);
  line.reading.forEach((word) =>
    word.node.classList.toggle("now", word === current),
  );
}

// Back to plain text. A line that was not being read keeps whatever marks it has.
function endReading(line) {
  if (!line.reading) return;
  line.reading = null;
  line.words.textContent = line.text;
}

/* ---- listen, then your turn ---- */

// Mithu is the face of the voice on the listening screen: the same drawing as on the
// delivery card, so that it is in the page only once.
byId("mithu").append(
  document.querySelector("#delivery .buddy").cloneNode(true),
);

function silentWav() {
  // A 44-byte WAV header and a tenth of a second of silence (8 kHz, 8-bit, mono).
  const samples = 800;
  const bytes = new Uint8Array(44 + samples).fill(128);
  const view = new DataView(bytes.buffer);
  const write = (at, word) =>
    [...word].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  write(0, "RIFF");
  view.setUint32(4, 36 + samples, true);
  write(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, 8000, true);
  view.setUint32(28, 8000, true);
  view.setUint16(32, 1, true);
  view.setUint16(34, 8, true);
  write(36, "data");
  view.setUint32(40, samples, true);
  return new Blob([bytes], { type: "audio/wav" });
}

// Call from inside a tap, before anything is awaited.
function unlockPlayer() {
  if (playerUnlocked) return;
  playerUnlocked = true;
  player.src = URL.createObjectURL(silentWav());
  player.play().catch(() => {});
}

function setCue(line, state) {
  if (state !== "listen") endReading(line);
  line.item.dataset.state = state;
  line.turn.textContent =
    { wait: "Getting the voice", listen: "Listen", say: "Your turn" }[state] ||
    "";
  line.bar.value = 0;
  if (practising && state) showStage(line, state);
}

// The stage: only the line being said stays, on a colour that says whose turn it is.
function showStage(line, state) {
  if (!document.body.dataset.stage) window.scrollTo(0, 0);
  document.body.dataset.stage = state === "say" ? "say" : "listen";
  steps.replaceChildren(
    element("span", "", `Line ${line.number} of ${lines.length}`),
    ...lines.map((other) =>
      element("i", other.number > line.number ? "" : "reached"),
    ),
  );
  fitWords(line.words); // the stage has its own size, and the line only now has a width
}

function leaveStage() {
  delete document.body.dataset.stage;
  fitAll();
}

function endOfPlayback(signal) {
  return new Promise((resolve, reject) => {
    player.addEventListener("ended", resolve, { once: true, signal });
    player.addEventListener(
      "error",
      () => reject(new Error("Could not play that line.")),
      { once: true, signal },
    );
    signal.addEventListener("abort", resolve, { once: true });
  });
}

function wait(milliseconds, signal) {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, milliseconds);
    signal.addEventListener(
      "abort",
      () => {
        clearTimeout(timer);
        resolve();
      },
      { once: true },
    );
  });
}

// Draws the bar while a phase runs. The phase itself ends on the audio or on a timer, so
// practice carries on when the page is hidden and drawing pauses.
async function showPhase(line, signal, progress, phaseEnd) {
  let running = true;
  const draw = () => {
    if (!running || signal.aborted) return;
    line.bar.value = progress();
    requestAnimationFrame(draw);
  };
  requestAnimationFrame(draw);
  try {
    await phaseEnd;
  } finally {
    running = false;
  }
  return !signal.aborted;
}

function playbackMessage(error) {
  if (error.name === "NotAllowedError")
    return "The browser blocked the sound. Press “Hear it” on that line.";
  if (error.name === "TypeError") return NO_ANSWER;
  return error.message || "Could not play that line.";
}

// Plays one line, then leaves time to say it, recording the turn if `listening`.
// Resolves false if stopped or failed.
async function takeTurn(line, signal, listening) {
  try {
    clearMarks(line);
    setCue(line, "wait");
    line.item.scrollIntoView({ block: "nearest" });
    const url = await line.audio();
    if (signal.aborted) return false;

    player.src = url;
    player.defaultPlaybackRate = slow ? SLOW_RATE : 1;
    player.playbackRate = player.defaultPlaybackRate;
    const ended = endOfPlayback(signal);
    ended.catch(() => {}); // Handled where it is awaited; this covers play() failing first.
    await player.play();
    if (signal.aborted) return false;
    setCue(line, "listen");
    startReading(line);
    const heard = () => {
      const share = player.currentTime / player.duration || 0;
      markWord(line, share);
      return share;
    };
    if (!(await showPhase(line, signal, heard, ended))) return false;
    // As it was heard: "Slower voice" stretches it.
    line.voiceSeconds = Number.isFinite(player.duration)
      ? player.duration / player.playbackRate
      : 0;

    // Give a little longer than the voice took, and longer still when it is recorded, so
    // that the last words are not cut off.
    const seconds =
      (Number.isFinite(player.duration) ? player.duration : 3) /
      player.playbackRate;
    const recording = listening ? await startListening(signal) : null;
    if (signal.aborted) return false;
    const length = recording
      ? Math.min(seconds * 1.5 + 1.5, MAX_SECONDS) * 1000
      : (seconds * 1.3 + 1.2) * 1000;
    const startedAt = performance.now();
    setCue(line, "say");
    const mic = recording ? " The microphone is on." : "";
    tell(`Line ${line.number} of ${lines.length}: your turn.${mic}`);
    const spent = () => (performance.now() - startedAt) / length;
    if (!(await showPhase(line, signal, spent, wait(length, signal))))
      return false;
    setCue(line, "");
    tell("Listen, then say it back."); // the microphone is closed again
    if (recording) checkTurn(line, recording);
    else if (checkBox.checked) report(line, [NOT_RECORDED]);
    return true;
  } catch (error) {
    if (!signal.aborted) {
      stopPlayback();
      const why = playbackMessage(error);
      tell(why, "error");
      // Under the line too: on a phone the status line is off screen.
      report(line, [why]);
      line.report.scrollIntoView({ block: "nearest" });
    }
    return false;
  }
}

// Nobody touches a phone while saying a line back, so ask it not to lock. A browser that
// cannot, or will not, just carries on.
function keepScreenOn() {
  screenLock =
    navigator.wakeLock?.request("screen").catch(() => null) ??
    Promise.resolve(null);
}

function letScreenSleep() {
  screenLock.then((lock) => lock?.release()).catch(() => {});
  screenLock = Promise.resolve(null);
}

function stopPlayback() {
  turns.abort();
  turns = new AbortController();
  player.pause();
  practising = false;
  letScreenSleep();
  practiseButton.textContent = PRACTISE_LABEL;
  lines.forEach((line) => setCue(line, ""));
  leaveStage();
  offerMissed();
}

const missedLines = () => lines.filter((line) => line.missed);

// Offered once a line was not picked up. It gives no score: it only goes back to them.
function offerMissed() {
  const count = missedLines().length;
  missedButton.hidden = practising || count === 0;
  missedButton.textContent = `Practise the missed lines (${count})`;
}

async function practiseAll(chosen) {
  if (practising) {
    stopPlayback();
    tell("Stopped.");
    // The button has just gone back to its place above the lines, which may be off screen.
    practiseButton.scrollIntoView({ block: "nearest" });
    return;
  }
  if (!chosen.length) return;
  stopPlayback();
  unlockPlayer();
  wakeMeter();
  practising = true;
  keepScreenOn();
  practiseButton.textContent = "Stop";
  const { signal } = turns;
  const wanted = checkBox.checked; // only then was the microphone asked for
  const listening = await mayListen();
  if (signal.aborted) return;
  tell("Listen, then say it back.");
  for (const line of chosen) {
    if (!(await takeTurn(line, signal, listening))) return;
  }
  stopPlayback();
  notePractice();
  offerMissed();
  // Show the summary, or else the next step, while the last result is still on its way.
  const next = nextStep();
  next.scrollIntoView({ block: next.id === "film" ? "nearest" : "start" });
  const unchecked =
    wanted && checkBox.checked && !listening
      ? " Your turns were not checked, because the microphone is not available."
      : "";
  const done =
    chosen.length === lines.length
      ? "That was all four."
      : "That was every missed line.";
  tell(`${done}${unchecked} Now say them to your camera.`);
}

recordButton.addEventListener(
  "click",
  () => (recorder ? stopRecording() : startRecording()), // a click event is not a prompt
);
practiseButton.addEventListener("click", () => practiseAll(lines));
missedButton.addEventListener("click", () => practiseAll(missedLines()));
exampleButton.addEventListener("click", showExample);
slowButton.addEventListener("click", () => {
  slow = !slow;
  slowButton.setAttribute("aria-pressed", String(slow));
});
resendButton.addEventListener("click", async () => {
  if (recorder || recordButton.disabled || !unsent) return;
  stopPlayback();
  hideResult(true);
  await requestLines(unsent);
  if (!resendButton.hidden) resendButton.focus();
});
// The browser drops the screen lock when the page is hidden.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && practising) keepScreenOn();
});
Object.entries(aidButtons).forEach(([aid, button]) =>
  button.addEventListener("click", () => toggleAid(aid)),
);
// A script's font can arrive after its lines are drawn, and turning the phone changes widths.
document.fonts.addEventListener("loadingdone", fitAll);
window.addEventListener("resize", fitAll);
