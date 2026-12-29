"use strict";

// Around the core loop: the drawing of the person's voice, the ring that fills while they
// talk, rewriting a line, questions to start from, the count of days practised, the post
// kit, the sample reel and its player, and copying the lines.
// Uses byId, element, tell, errorFrom, webLanguage, languageSelect, lines, recorder,
// recordButton, startRecording, stopPlayback, unlockPlayer, player, replaceLine and
// NO_ANSWER from app.js.

const LEVEL_BARS = 40;
const LEVEL_EVERY_MS = 60;
const LOUDNESS_GAIN = 4; // speech at arm's length is quiet: make it visible
const RING_LENGTH = 2 * Math.PI * 92; // the ring's radius in index.html
const BEAK_DEGREES = 24; // how far Mithu's lower beak drops for the loudest sound
const BEAK_HINGE = "137 76";
const DAYS_KEY = "sam.days";
const DAYS_KEPT = 60;

let soundContext = null;
let meter = null;

// Call from inside a tap, before anything is awaited: iOS starts sound only then.
function wakeMeter() {
  const Context = window.AudioContext || window.webkitAudioContext;
  if (!Context) return;
  soundContext = soundContext || new Context();
  if (soundContext.state === "suspended") soundContext.resume().catch(() => {});
}

function loudness(samples) {
  const power = samples.reduce(
    (sum, value) => sum + ((value - 128) / 128) ** 2,
    0,
  );
  return Math.min(1, Math.sqrt(power / samples.length) * LOUDNESS_GAIN);
}

// Rounded bars, newest on the right, in the canvas's own CSS colour.
function drawLevels(canvas, levels) {
  const ratio = window.devicePixelRatio || 1;
  const width = Math.round(canvas.clientWidth * ratio);
  const height = Math.round(canvas.clientHeight * ratio);
  if (!width || !height) return;
  if (canvas.width !== width) canvas.width = width;
  if (canvas.height !== height) canvas.height = height;
  const pen = canvas.getContext("2d");
  pen.clearRect(0, 0, width, height);
  pen.fillStyle = getComputedStyle(canvas).color;
  const step = width / levels.length;
  const thick = step * 0.55;
  levels.forEach((level, index) => {
    const tall = Math.max(thick, level * height);
    pen.beginPath();
    if (pen.roundRect)
      pen.roundRect(index * step, (height - tall) / 2, thick, tall, thick / 2);
    else pen.rect(index * step, (height - tall) / 2, thick, tall);
    pen.fill();
  });
}

// Draws what the microphone hears. The sound is not sent anywhere or played back.
function startMeter(stream, canvas) {
  stopMeter();
  if (!soundContext) return;
  let source;
  try {
    source = soundContext.createMediaStreamSource(stream);
  } catch {
    return; // no drawing is better than no recording
  }
  const analyser = soundContext.createAnalyser();
  analyser.fftSize = 512;
  source.connect(analyser);
  const samples = new Uint8Array(analyser.fftSize);
  let levels = new Array(LEVEL_BARS).fill(0);
  canvas.hidden = false;
  const tick = () => {
    analyser.getByteTimeDomainData(samples);
    levels = [...levels.slice(1), loudness(samples)];
    drawLevels(canvas, levels);
    moveMouth(levels[levels.length - 1]);
  };
  tick();
  meter = { stream, canvas, source, timer: setInterval(tick, LEVEL_EVERY_MS) };
}

// Only the meter of this stream: a turn that ends late must not stop the next one's.
function stopMeter(stream) {
  if (!meter || (stream && meter.stream !== stream)) return;
  clearInterval(meter.timer);
  meter.source.disconnect();
  meter.canvas.hidden = true;
  meter = null;
}

// Mithu, on the record button, talks along: the lower beak drops with the voice.
function moveMouth(level) {
  const degrees = Math.round(level * BEAK_DEGREES);
  recordButton
    .querySelector(".talk")
    .setAttribute("transform", `rotate(${degrees} ${BEAK_HINGE})`);
}

// How much of the time to talk is used, round the record button. null takes it away.
function drawRing(used) {
  const ring = recordButton.querySelector(".ring");
  if (used === null) {
    ring.removeAttribute("stroke-dasharray");
    ring.removeAttribute("stroke-dashoffset");
    return;
  }
  ring.setAttribute("stroke-dasharray", String(RING_LENGTH));
  ring.setAttribute("stroke-dashoffset", String(RING_LENGTH * (1 - used)));
}

/* ---- days practised, kept in this browser only ---- */

const dayName = (date) =>
  `${date.getFullYear()}-${date.getMonth() + 1}-${date.getDate()}`;

function practisedDays() {
  try {
    const saved = JSON.parse(localStorage.getItem(DAYS_KEY));
    return Array.isArray(saved) ? saved : [];
  } catch {
    return []; // storage is off, or holds something else
  }
}

// Days in a row up to today, or up to yesterday while today is still open.
function daysInARow(days) {
  const day = new Date();
  if (!days.includes(dayName(day))) day.setDate(day.getDate() - 1);
  let count = 0;
  while (days.includes(dayName(day))) {
    count += 1;
    day.setDate(day.getDate() - 1);
  }
  return count;
}

function showStreak() {
  const count = daysInARow(practisedDays());
  const chip = byId("streak");
  chip.hidden = count === 0;
  chip.textContent = count === 1 ? "1 day practised" : `${count} days in a row`;
}

function notePractice() {
  const today = dayName(new Date());
  const days = practisedDays();
  if (!days.includes(today)) {
    try {
      const kept = [...days, today].slice(-DAYS_KEPT);
      localStorage.setItem(DAYS_KEY, JSON.stringify(kept));
    } catch {
      return; // private windows may refuse: the practice still happened
    }
  }
  showStreak();
}

/* ---- rewriting a line ---- */

const CHANGES = [
  ["punchier", "Punchier"],
  ["shorter", "Shorter"],
  ["easier", "Easier to say"],
];

function changeButton(label, className, press) {
  const button = element("button", className, label);
  button.type = "button";
  button.addEventListener("click", press);
  return button;
}

// "Rewrite" beside "Hear it", with the kinds of change under the line.
function offerRewrite(line, plays) {
  const changes = element("div", "changes");
  changes.id = `changes-${line.number}`;
  changes.hidden = true;
  changes.append(
    ...CHANGES.map(([style, label]) =>
      changeButton(label, "change", () => rewriteLine(line, style)),
    ),
  );
  const redo = changeButton("Rewrite", "redo", () => {
    changes.hidden = !changes.hidden;
    redo.setAttribute("aria-expanded", String(!changes.hidden));
  });
  redo.setAttribute("aria-label", `Rewrite line ${line.number}`);
  redo.setAttribute("aria-controls", changes.id);
  redo.setAttribute("aria-expanded", "false");
  plays.append(redo);
  plays.after(changes);
}

// The old words stay one tap away.
function offerUndo(line, old) {
  const changes = line.item.querySelector(".changes");
  changes.append(
    changeButton("Undo", "undo", () => {
      const focused = line.item.contains(document.activeElement);
      stopPlayback();
      replaceLine(line, old.text, old.token, focused);
      tell(`Line ${line.number} is back as it was.`);
    }),
  );
  changes.hidden = false;
  line.item.querySelector(".redo").setAttribute("aria-expanded", "true");
}

async function rewriteLine(line, style) {
  stopPlayback();
  const pressed = document.activeElement;
  const focused = line.item.contains(pressed);
  // Disabling the pressed button drops focus to the page: it is still "here" for us.
  const stillHere = () =>
    focused &&
    (document.activeElement === document.body ||
      line.item.contains(document.activeElement));
  const buttons = [...line.item.querySelectorAll(".changes button")];
  buttons.forEach((button) => (button.disabled = true));
  tell(`Rewriting line ${line.number}…`, "busy");
  try {
    const response = await fetch("/api/rewrite", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        style,
        text: line.text,
        language: line.language,
        token: line.token,
      }),
    });
    if (!response.ok) throw new Error(await errorFrom(response));
    const { text, token } = await response.json();
    // New lines, or a new take being made: the answer is about words that are gone.
    if (!lines.includes(line) || recorder || recordButton.disabled) return;
    if (text === line.text) {
      tell("That line came back the same. Try another change.");
      return;
    }
    // Practice may have begun while it was written. The stage shows only the line being
    // said, so end it before that line is replaced. A turn on another line carries on.
    if (practising || line.item.dataset.state) stopPlayback();
    offerUndo(replaceLine(line, text, token, stillHere()), line);
    tell(`Line ${line.number} changed. Press “Hear it”.`);
  } catch (error) {
    if (!lines.includes(line) || recorder || recordButton.disabled) return;
    tell(error.name === "TypeError" ? NO_ANSWER : error.message, "error");
  } finally {
    buttons.forEach((button) => (button.disabled = false));
    if (pressed.isConnected && stillHere()) pressed.focus();
  }
}

/* ---- questions and copying ---- */

document.querySelectorAll(".prompt").forEach((button) =>
  button.addEventListener("click", () => {
    if (recorder || recordButton.disabled) return;
    startRecording(button.dataset.question);
  }),
);

/* ---- the post kit: a caption and hashtags to put up with the reel ---- */

const kitButton = byId("postkit");
const kitLabel = kitButton.textContent;
let kitText = ""; // what "Copy caption" copies

// Lines that change take their caption with them.
function forgetKit() {
  kitText = "";
  byId("kit").hidden = true;
  byId("kit-note").textContent = "";
  kitButton.textContent = kitLabel;
}

function showKit({ caption, hashtags }, language) {
  const words = byId("kit-caption");
  words.lang = webLanguage(language);
  words.textContent = caption;
  byId("kit-tags").textContent = hashtags.join(" ");
  byId("kit").hidden = false;
  kitButton.textContent = "Write another caption";
  kitText = `${caption}\n\n${hashtags.join(" ")}`;
}

async function writeKit() {
  const asked = lines;
  if (!asked.length) return;
  const { language } = asked[0];
  // A rewrite, an undo or a new take replaces a line: the answer would be about old words.
  const stale = () =>
    asked.length !== lines.length ||
    asked.some((line, index) => line !== lines[index]);
  const note = byId("kit-note");
  kitButton.disabled = true;
  note.textContent = "Writing your caption…";
  try {
    const response = await fetch("/api/postkit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        language,
        lines: asked.map(({ text, token }) => ({ text, token })),
      }),
    });
    if (!response.ok) throw new Error(await errorFrom(response));
    const kit = await response.json();
    if (stale()) return;
    showKit(kit, language);
    note.textContent = "Caption ready. Read it before you post.";
  } catch (error) {
    if (stale()) return;
    note.textContent = error.name === "TypeError" ? NO_ANSWER : error.message;
    if (byId("kit").hidden) kitButton.textContent = "Try the caption again";
  } finally {
    kitButton.disabled = false;
  }
}

kitButton.addEventListener("click", writeKit);
byId("kit-copy").addEventListener("click", async () => {
  const note = byId("kit-note");
  try {
    await navigator.clipboard.writeText(kitText);
    note.textContent = "Copied. Paste it under your video.";
  } catch {
    note.textContent = "Could not copy. Press and hold the caption to copy it.";
  }
});
new MutationObserver(forgetKit).observe(byId("lines"), { childList: true });

/* ---- the sample: a drawn reel that shows what comes out, before anyone talks ---- */

const SAMPLE_URL = "/sample/sample.json";
const SAMPLE_PAUSE_S = 1; // on the home screen, the rest after a line's last word
const HOME_TICK_MS = 100;
const BEAK_REST = 6; // degrees the beak stays open within a word
const BEAK_SWING = 14;

const stillness = window.matchMedia("(prefers-reduced-motion: reduce)");
let sampleData = null; // the promise of sample.json
const sampleVoices = new Map(); // file name to the promise of a blob: URL

function loadSample() {
  sampleData =
    sampleData ||
    fetch(SAMPLE_URL)
      .then((response) => {
        if (!response.ok) throw new Error("no sample");
        return response.json();
      })
      .catch((error) => {
        sampleData = null; // try again next time
        throw error;
      });
  return sampleData;
}

function sampleVoice(name) {
  if (!sampleVoices.has(name)) {
    const voice = fetch(`/sample/${name}`)
      .then((response) => {
        if (!response.ok) throw new Error("no voice");
        return response.blob();
      })
      .then((blob) => URL.createObjectURL(blob));
    voice.catch(() => sampleVoices.delete(name));
    sampleVoices.set(name, voice);
  }
  return sampleVoices.get(name);
}

// What each line means, as written under the Hindi ones in index.html. Read before the
// reel is rewritten in another language.
const SAMPLE_MEANINGS = [...document.querySelectorAll("#reel .demo-meaning")].map(
  (node) => node.textContent,
);

// The caption in spans, one to a word; under it what it means, unless it is English.
function writeCaption(words, meaning, data, language, index) {
  const parts = data[language][index].text.split(/\s+/);
  words.lang = language.slice(0, 2);
  words.replaceChildren(
    ...parts.flatMap((part, at) => [
      ...(at ? [" "] : []),
      element("span", "w", part),
    ]),
  );
  meaning.lang = "en";
  meaning.textContent = language === "en-IN" ? "" : SAMPLE_MEANINGS[index];
}

// The heard words can be more or fewer than the written ones: go by proportion.
function markHeard(words, times, at) {
  const spans = words.querySelectorAll(".w");
  const heard = times.filter(([start]) => at >= start).length - 1;
  const current =
    heard < 0 ? -1 : Math.floor((heard * spans.length) / times.length);
  spans.forEach((span, index) =>
    span.classList.toggle("now", index === current),
  );
}

const fillBars = (bars, index, share) =>
  bars.forEach((bar, each) => {
    const done = each < index ? 1 : each === index ? share : 0;
    bar.style.width = `${Math.round(done * 100)}%`;
  });

/* The home reel: the same sample, silent, in the picked language where there is one. */

const reel = byId("reel");
const reelItems = [...reel.querySelectorAll(".demo-lines li")];
const reelBars = [...reel.querySelectorAll(".reel-seg b")];
let home = null; // { data, language, index, at }

// A language without a sample gets the English one, never another language's words.
function sampleLanguage(data) {
  const picked = languageSelect.value;
  if (picked === "auto") return "hi-IN";
  return data[picked] ? picked : "en-IN";
}

function showReelLine(index) {
  reelItems.forEach((item, each) =>
    item.classList.toggle("on", each === index),
  );
  home = { ...home, index, at: 0 };
}

function writeReel(data) {
  const language = sampleLanguage(data);
  reelItems.forEach((item, index) =>
    writeCaption(
      item.querySelector(".demo-words"),
      item.querySelector(".demo-meaning"),
      data,
      language,
      index,
    ),
  );
  home = { data, language };
  reel.dataset.playing = "";
  showReelLine(0);
  // Without motion this frame stays: the first line, part way through.
  const first = data[language][0].times;
  markHeard(reelItems[0].querySelector(".demo-words"), first, first[1][0]);
  fillBars(reelBars, 0, 1);
}

function tickReel() {
  const unseen =
    document.hidden || !reel.offsetParent || !byId("sample").hidden;
  if (!home || stillness.matches || unseen) return;
  const { times } = home.data[home.language][home.index];
  const length = times[times.length - 1][1] + SAMPLE_PAUSE_S;
  const at = home.at + HOME_TICK_MS / 1000;
  if (at >= length) return showReelLine((home.index + 1) % reelItems.length);
  home = { ...home, at };
  markHeard(reelItems[home.index].querySelector(".demo-words"), times, at);
  fillBars(reelBars, home.index, at / length);
}

/* The player: the sample with its voice. No microphone, and nothing is sent to be made. */

const sampleBox = byId("sample");
const sampleWords = byId("sample-words");
const sampleNote = byId("sample-note");
const samplePlay = byId("sample-play");
const sampleBars = [...sampleBox.querySelectorAll(".sample-seg b")];
const sampleLangs = [...sampleBox.querySelectorAll("[data-language]")];
let watching = null; // { language, index, state, run, data }

function setWatching(change) {
  watching = { ...watching, ...change };
  samplePlay.textContent = {
    playing: "Pause",
    paused: "Play",
    done: "Play again",
    failed: "Try again",
  }[watching.state];
}

async function playSample(index) {
  watching.run?.abort();
  player.pause();
  const run = new AbortController();
  setWatching({ index, run, ready: false });
  sampleNote.textContent = "";
  sampleWords.replaceChildren();
  byId("sample-meaning").textContent = "";
  try {
    const data = await loadSample();
    if (run.signal.aborted) return;
    const { language } = watching;
    setWatching({ data });
    writeCaption(sampleWords, byId("sample-meaning"), data, language, index);
    const url = await sampleVoice(data[language][index].audio);
    if (run.signal.aborted) return;
    player.src = url;
    player.defaultPlaybackRate = 1;
    player.playbackRate = 1;
    player.addEventListener("ended", nextSample, {
      once: true,
      signal: run.signal,
    });
    setWatching({ ready: true });
    if (watching.state === "playing") await player.play();
  } catch (error) {
    // AbortError: Pause came while the clip was still starting.
    if (run.signal.aborted || error.name === "AbortError") return;
    if (error.name === "NotAllowedError")
      return setWatching({ state: "paused" });
    setWatching({ state: "failed", ready: false });
    sampleNote.textContent =
      "Could not play the sample. Check your connection.";
  }
}

function nextSample() {
  if (watching.index + 1 < sampleBars.length)
    return playSample(watching.index + 1);
  setWatching({ state: "done" });
}

function pressPlay() {
  const { state, index, ready } = watching;
  if (state === "playing") {
    setWatching({ state: "paused" });
    player.pause();
    return;
  }
  setWatching({ state: "playing" });
  if (state === "done") return playSample(0);
  if (state === "failed" || !ready) return playSample(index);
  player.play().catch(() => setWatching({ state: "paused" }));
}

// Follows the voice: the word being said, the segments and Mithu's beak.
function drawSample() {
  if (sampleBox.hidden) return;
  const { data, language, index, ready, state } = watching;
  let degrees = 0;
  if (ready && data) {
    const { times } = data[language][index];
    const at = player.currentTime;
    markHeard(sampleWords, times, at);
    const share = state === "done" ? 1 : at / player.duration || 0;
    fillBars(sampleBars, index, Math.min(1, share));
    const speaking =
      !player.paused && times.some(([start, end]) => at >= start && at < end);
    if (speaking && !stillness.matches)
      degrees = Math.round(
        BEAK_REST + BEAK_SWING * Math.abs(Math.sin(at * 16)),
      );
  } else fillBars(sampleBars, index, 0);
  sampleBox
    .querySelector(".talk")
    .setAttribute("transform", `rotate(${degrees} ${BEAK_HINGE})`);
  requestAnimationFrame(drawSample);
}

function pickSampleLanguage(language) {
  sampleLangs.forEach((button) =>
    button.setAttribute(
      "aria-pressed",
      String(button.dataset.language === language),
    ),
  );
  setWatching({ language, state: "playing" });
  playSample(0);
}

function openSample() {
  // Not while an example is on its way: its lines would pause the sample unnoticed.
  if (recorder || recordButton.disabled || exampleButton.disabled) return;
  stopPlayback();
  unlockPlayer(); // inside the tap, before anything is awaited
  // The drawings are already on the page: copy them the first time.
  if (!byId("sample-mithu").firstChild) {
    byId("sample-screen").prepend(
      reel.querySelector(".reel-scene").cloneNode(true),
    );
    byId("sample-mithu").append(
      document.querySelector("#delivery .buddy").cloneNode(true),
    );
  }
  sampleBox.hidden = false;
  document.documentElement.classList.add("sampling");
  document.querySelector("main").inert = true;
  const picked = languageSelect.value;
  const known = sampleLangs.some(
    (button) => button.dataset.language === picked,
  );
  watching = null;
  pickSampleLanguage(known ? picked : picked === "auto" ? "hi-IN" : "en-IN");
  samplePlay.focus();
  requestAnimationFrame(drawSample);
}

function closeSample(focus = byId("watch-sample")) {
  if (sampleBox.hidden) return;
  watching.run?.abort();
  player.pause();
  sampleBox.hidden = true;
  document.documentElement.classList.remove("sampling");
  document.querySelector("main").inert = false;
  focus.focus();
}

// Tab stays among the player's buttons; Escape leaves.
function sampleKeys(event) {
  if (sampleBox.hidden) return;
  if (event.key === "Escape") return closeSample();
  if (event.key !== "Tab") return;
  const buttons = [...sampleBox.querySelectorAll("button")];
  const edge = event.shiftKey ? buttons[0] : buttons[buttons.length - 1];
  if (
    document.activeElement !== edge &&
    sampleBox.contains(document.activeElement)
  )
    return;
  event.preventDefault();
  (event.shiftKey ? buttons[buttons.length - 1] : buttons[0]).focus();
}

byId("watch-sample").addEventListener("click", openSample);
byId("sample-close").addEventListener("click", () => closeSample());
byId("sample-mine").addEventListener("click", () => closeSample(recordButton));
samplePlay.addEventListener("click", pressPlay);
sampleLangs.forEach((button) =>
  button.addEventListener("click", () =>
    pickSampleLanguage(button.dataset.language),
  ),
);
document.addEventListener("keydown", sampleKeys);
document.addEventListener("visibilitychange", () => {
  if (document.hidden && !sampleBox.hidden && watching.state === "playing")
    pressPlay();
});
languageSelect.addEventListener("change", () => {
  if (home) writeReel(home.data);
});

// If the sample cannot be had, the reel in the page goes on as it is.
loadSample().then(
  (data) => {
    writeReel(data);
    setInterval(tickReel, HOME_TICK_MS);
  },
  () => {},
);

byId("copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(
      lines.map((line) => line.text).join("\n"),
    );
    tell("Copied. Paste the lines as your caption.");
  } catch {
    tell("Could not copy. Press and hold a line to copy it.", "error");
  }
});

showStreak();
