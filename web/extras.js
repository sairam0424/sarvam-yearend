"use strict";

// Around the core loop: the drawing of the person's voice, the ring that fills while they
// talk, questions to start from, the count of days practised, and copying the lines.
// Uses byId, tell, lines, recorder, recordButton and startRecording from app.js.

const LEVEL_BARS = 40;
const LEVEL_EVERY_MS = 60;
const LOUDNESS_GAIN = 4; // speech at arm's length is quiet: make it visible
const RING_LENGTH = 2 * Math.PI * 52; // the ring's radius in index.html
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

/* ---- questions and copying ---- */

document.querySelectorAll(".prompt").forEach((button) =>
  button.addEventListener("click", () => {
    if (recorder || recordButton.disabled) return;
    startRecording(button.dataset.question);
  }),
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
