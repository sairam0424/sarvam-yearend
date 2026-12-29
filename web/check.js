"use strict";

// "Check what I say": records each of the person's turns and marks the words of the line
// that speech to text picked up. It records only during a turn, so it never hears the
// app's own voice and the voice never plays while it is on.
// Uses byId, element, wait, errorFrom, tell and stopPlayback from app.js when called.

const ECHO_TAIL_MS = 250; // let the last of the voice die away before listening
const START_WAIT_MS = 1000; // a browser that never reports the start still gets its turn
const TURN_AUDIO = { echoCancellation: true, noiseSuppression: true };
const NOT_RECORDED = "This turn was not recorded, so it was not checked.";
const CHECKING = "Checking what you said…";
const MARK_CLASSES = new Map([
  [true, "got"],
  [false, "missed"],
]);
const checkBox = document.getElementById("check");
let openTurn = null; // the turn that holds the microphone, if one does

// The voice read the same line, so it is the measure of pace: no one speed fits every
// language. Past these shares of the voice's time, a turn is called faster or slower.
const FASTER_THAN_VOICE = 0.7;
const SLOWER_THAN_VOICE = 1.4;
const PICKED_UP_WELL = 0.85; // this share of the words makes the chip a tick
const PACE_WORDS = {
  faster: "Faster than the voice",
  same: "About the voice’s pace",
  slower: "Slower than the voice",
};

function release(stream) {
  stream.getTracks().forEach((track) => track.stop());
}

// Asks for the microphone before the first line, so that no permission prompt lands in the
// middle of a turn. Resolves false if the check is off or cannot run.
async function mayListen() {
  if (!checkBox.checked || !navigator.mediaDevices || !window.MediaRecorder)
    return false;
  try {
    release(await navigator.mediaDevices.getUserMedia({ audio: TURN_AUDIO }));
    return true;
  } catch {
    return false;
  }
}

const mayRecord = (signal) =>
  !signal.aborted && !document.hidden && checkBox.checked;

// Opens the microphone for one turn. Resolves once it is recording, with a `finish` that
// closes it and gives back the recording, or null if the turn was dropped; or resolves
// with null at once, and the turn goes unchecked. Stopping practice or unticking the box
// closes the microphone and drops what it recorded.
async function startListening(signal) {
  await wait(ECHO_TAIL_MS, signal);
  if (!mayRecord(signal)) return null;
  let stream = null;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: TURN_AUDIO });
    // Stop, the box and the page can all change while the microphone is opening.
    if (!mayRecord(signal)) {
      release(stream);
      return null;
    }
    const mimeType = RECORDING_TYPES.find((type) =>
      MediaRecorder.isTypeSupported(type),
    );
    const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : {});
    let chunks = [];
    recorder.addEventListener("dataavailable", (event) => {
      chunks = [...chunks, event.data];
    });
    const once = (name) =>
      new Promise((resolve) =>
        recorder.addEventListener(name, resolve, { once: true }),
      );
    const started = once("start");
    const stopped = once("stop");
    let dropped = false;
    const turn = {
      close() {
        if (recorder.state !== "inactive") recorder.stop();
        stopMeter(stream);
        release(stream);
        if (openTurn === turn) openTurn = null;
      },
      drop() {
        dropped = true;
        turn.close();
      },
      async finish() {
        if (recorder.state !== "inactive") recorder.stop();
        await stopped;
        turn.close();
        return dropped ? null : new Blob(chunks, { type: recorder.mimeType });
      },
    };
    recorder.start();
    openTurn = turn;
    startMeter(stream, byId("turn-wave"));
    signal.addEventListener("abort", turn.close, { once: true });
    await Promise.race([started, wait(START_WAIT_MS, signal)]);
    return dropped ? null : turn; // unticked before recording had even begun
  } catch {
    if (stream) release(stream);
    return null;
  }
}

// Each sentence is text, or a list of text and elements.
function report(line, sentences) {
  // A result for an earlier line pushes the line being said down the page, and the last
  // line's result can land below the screen. Follow whichever line matters, but only if it
  // was on screen: someone reading higher up is left where they are.
  const current = lines.find((other) => other.item.dataset.state);
  const box = (current || line).item.getBoundingClientRect();
  const following = box.top >= 0 && box.bottom <= window.innerHeight;
  line.report.replaceChildren(
    ...sentences.map((sentence) => {
      const paragraph = element("p", "");
      paragraph.append(...[sentence].flat());
      return paragraph;
    }),
  );
  if (following && sentences.length)
    (current ? current.item : line.report).scrollIntoView({ block: "nearest" });
  // The practice stage hides the other lines, so what lands on one of them is read out here.
  if (
    sentences.length &&
    sentences[0] !== CHECKING &&
    !line.item.getClientRects().length
  )
    // Copied, not flattened to text, so that the words stay marked with their language.
    byId("announce").replaceChildren(
      `Line ${line.number}:`,
      ...[...line.report.children].flatMap((part) => [
        " ",
        ...part.cloneNode(true).childNodes,
      ]),
    );
}

// Text in the line's own language, tagged so that a screen reader says it in it.
function inItsLanguage(line, text) {
  const span = element("span", "", text);
  span.lang = line.words.lang;
  return span;
}

// Back to the plain line; an answer still on its way for an earlier turn is dropped.
function clearMarks(line) {
  line.attempt += 1;
  line.forgetTake();
  line.words.textContent = line.text;
  line.spoke = null;
  line.pace = "";
  line.tally = null;
  report(line, []);
  offerMissed();
  showDelivery();
}

function showMarks(line, result) {
  // A result that lands after practice must not push the summary or the next step away.
  const { top } = nextStep().getBoundingClientRect();
  const anchored = !practising && top >= 0 && top < window.innerHeight;
  const spans = result.words.map(([word, mark]) =>
    element("span", MARK_CLASSES.get(mark) || "", word),
  );
  line.words.replaceChildren(
    ...spans.flatMap((span, index) => (index ? [" ", span] : [span])),
  );
  const missed = result.words
    .filter(([, mark]) => mark === false)
    .map(([word]) => word);
  let summary = "I did not catch your line. Press “Hear it” to try again.";
  if (result.caught)
    summary = missed.length
      ? ["Not picked up: ", inItsLanguage(line, missed.join(" "))]
      : "Every word I could check was picked up.";
  const heard = ["Sarvam heard: ", inItsLanguage(line, result.transcript)];
  line.spoke = (result.caught && result.delivery) || null;
  // Words that could not be compared fairly are marked neither way, and are not counted.
  line.tally = {
    got: result.words.filter(([, mark]) => mark === true).length,
    judged: result.words.filter(([, mark]) => typeof mark === "boolean").length,
  };
  // Said in part, a line takes less time than the voice took: judge only a whole one.
  line.pace = missed.length > 1 ? "" : paceOf(line.spoke, line.voiceSeconds);
  const note = line.spoke ? spokenNote(line) : "";
  report(
    line,
    [
      note && element("span", "spoke", note),
      summary,
      result.transcript && heard,
    ].filter(Boolean),
  );
  line.missed = !result.caught || missed.length > 0;
  offerMissed();
  showDelivery();
  if (anchored) nextStep().scrollIntoView({ block: "nearest" });
}

function paceOf(spoke, voiceSeconds) {
  // 0 seconds: Sarvam could not time the first or the last word.
  if (!spoke || !spoke.seconds || !voiceSeconds) return "";
  const share = spoke.seconds / voiceSeconds;
  if (share < FASTER_THAN_VOICE) return "faster";
  return share > SLOWER_THAN_VOICE ? "slower" : "same";
}

const counted = (number, word) => `${number} ${word}${number === 1 ? "" : "s"}`;

const fillerList = (fillers) =>
  Object.entries(fillers)
    .map(([word, times]) => (times > 1 ? `“${word}” ×${times}` : `“${word}”`))
    .join(", ");

// One line's turn in a few words, with no score.
function spokenNote(line) {
  const { pauses, longest_pause: longest, fillers } = line.spoke;
  const added = fillerList(fillers);
  return [
    line.pace && `${PACE_WORDS[line.pace]}.`,
    pauses && `${counted(pauses, "long pause")} (${longest} s).`,
    added && `Added: ${added}.`,
  ]
    .filter(Boolean)
    .join(" ");
}

const numbersOf = (chosen) => {
  const numbers = chosen.map((line) => line.number);
  const last = numbers.pop();
  return numbers.length
    ? `Lines ${numbers.join(", ")} and ${last}`
    : `Line ${last}`;
};

function deliveryTitle(fast, slow, same) {
  if (fast && !slow) return "Take a breath";
  if (slow && !fast) return "Keep it moving";
  return same && !fast && !slow ? "Nice pace!" : "How you spoke";
}

const addedUp = (chosen) =>
  chosen.reduce(
    (all, line) =>
      Object.entries(line.spoke.fillers).reduce(
        (sum, [word, times]) => ({
          ...sum,
          [word]: (sum[word] || 0) + times,
        }),
        all,
      ),
    {},
  );

// What the checked turns had in common, as far as it was heard.
function gather(checked) {
  const paced = (pace) => checked.filter((line) => line.pace === pace);
  const total = (count) => checked.reduce((sum, line) => sum + count(line), 0);
  return {
    fast: paced("faster"),
    slow: paced("slower"),
    same: paced("same"),
    paused: checked.filter((line) => line.spoke.pauses),
    pauses: total((line) => line.spoke.pauses),
    added: fillerList(addedUp(checked)),
    got: total((line) => line.tally.got),
    judged: total((line) => line.tally.judged),
    missed: lines.filter((line) => line.missed), // one not caught has nothing spoken
  };
}

function paceChip({ fast, slow, same }) {
  if (fast.length && slow.length) return ["try", "Pace: up and down"];
  if (fast.length) return ["try", "Faster than the voice"];
  if (slow.length) return ["try", "Slower than the voice"];
  return same.length && ["good", "About the voice’s pace"];
}

// Plain facts, each either fine or worth another try. No score.
function deliveryChips(heard, checked) {
  const { got, judged, paused, pauses, added } = heard;
  return [
    // Speech to text misses a word now and then: most of them picked up is a good turn.
    judged && [
      got >= judged * PICKED_UP_WELL ? "good" : "try",
      `Words picked up: ${got} of ${judged}`,
    ],
    paceChip(heard),
    pauses
      ? [
          "try",
          `${counted(pauses, "long pause")} in ${numbersOf(paused).toLowerCase()}`,
        ]
      : ["good", "No long pauses"],
    added ? ["try", `Fillers heard: ${added}`] : ["good", "No fillers"],
    checked < lines.length && ["", `From ${checked} of ${lines.length} lines`],
  ].filter(Boolean);
}

// The one thing worth trying next. Speed and pauses come first: listeners judge fluency by
// them far more than by "um"s.
function deliveryTip({ fast, slow, paused, added, missed }) {
  if (fast.length)
    return `${numbersOf(fast)} came out faster than the voice: give each word room.`;
  if (slow.length)
    return `${numbersOf(slow)} came out slower than the voice: try again in one breath.`;
  if (paused.length)
    return `Long pause in ${numbersOf(paused).toLowerCase()}: hear it once more, then say it straight through.`;
  if (missed.length)
    return `Say ${numbersOf(missed).toLowerCase()} once more: not every word was picked up.`;
  if (added)
    return `Fillers heard: ${added}. A short silence sounds better.`;
  return "Nothing to fix there. Say it to your camera just like that.";
}

// What to look at once practice is over: the summary of the turns, or else the camera.
const nextStep = () =>
  byId("delivery").hidden ? byId("film") : byId("delivery");

// The summary over all the lines checked so far.
function showDelivery() {
  const card = byId("delivery");
  const checked = lines.filter((line) => line.spoke);
  card.hidden = checked.length === 0;
  if (!checked.length) return;
  const heard = gather(checked);
  const chips = deliveryChips(heard, checked.length);
  // All four lines, and nothing to try again: worth a small celebration.
  const allGood =
    checked.length === lines.length &&
    !heard.missed.length &&
    chips.every(([kind]) => kind === "good");
  card.classList.toggle("celebrate", allGood);
  byId("delivery-title").textContent = allGood
    ? "All four, nicely said!"
    : deliveryTitle(heard.fast.length, heard.slow.length, heard.same.length);
  byId("chips").replaceChildren(
    ...chips.map(([kind, text]) => element("li", kind, text)),
  );
  byId("delivery-text").textContent = deliveryTip(heard);
}

// Sends one turn and marks its line. Not awaited: the next line plays meanwhile.
async function checkTurn(line, turn) {
  const attempt = line.attempt;
  report(line, [CHECKING]);
  try {
    const recording = await turn.finish();
    // Unticked since the turn began: nothing leaves the browser.
    if (!recording || !checkBox.checked) {
      if (attempt === line.attempt)
        report(line, checkBox.checked ? [NOT_RECORDED] : []);
      return;
    }
    if (attempt === line.attempt) line.keepTake(recording);
    const response = await fetch(
      `/api/heard?language=${encodeURIComponent(line.language)}`,
      {
        method: "POST",
        headers: {
          "Content-Type": recording.type || "audio/webm",
          "X-Line": encodeURIComponent(line.text),
          ...(line.token && { "X-Token": line.token }),
        },
        body: recording,
      },
    );
    if (!response.ok) throw new Error(await errorFrom(response));
    const result = await response.json();
    if (attempt === line.attempt) showMarks(line, result);
  } catch (error) {
    if (attempt !== line.attempt) return;
    const why = error.name === "TypeError" ? NO_ANSWER : error.message;
    report(line, [`Could not check this line. ${why}`]);
  }
}

checkBox.addEventListener("change", () => {
  if (checkBox.checked || !openTurn) return;
  openTurn.drop();
  tell("Checking is off and the microphone is closed.");
});

document.addEventListener("visibilitychange", () => {
  if (!document.hidden || !openTurn) return;
  stopPlayback();
  tell("Stopped, because the page was hidden while the microphone was on.");
});
