"use strict";

// The camera step: film yourself with the four lines over the picture, keep up to three
// takes with the lines burned in as captions, then save or share the one you like.
// Everything stays in the browser: nothing here sends a request.
// Uses byId, element, lines, recorder, webLanguage, stopPlayback, keepScreenOn and
// letScreenSleep from app.js.

const LONGEST_TAKE_S = 60;
const COUNT_FROM = 3;
// MP4 first: phones' photo libraries and social apps take it. WebM is the fallback.
const VIDEO_TYPES = [
  "video/mp4;codecs=avc1.42E01F,mp4a.40.2",
  "video/mp4;codecs=avc1,mp4a.40.2",
  "video/mp4",
  "video/webm;codecs=vp8,opus",
  "video/webm",
];
const VIDEO_BITS = 2_500_000; // about 20 MB a minute, small enough to share
const CAMERA_PROBLEMS = {
  NotAllowedError:
    "The camera was not allowed. Choose Allow when the browser asks, or turn the camera on for this site in its settings.",
  NotFoundError: "No camera was found on this device.",
  NotReadableError: "Another app is using the camera. Close it and try again.",
};
const READY_NOTE =
  "Press Record, then Next line after you say each one. Nothing is uploaded.";
const FILMING_NOTE = "Recording. Tap Next line after you say each one.";
const CAPTIONED_NOTE = "Recording with captions. Tap Next line after each line.";
const DONE_NOTE =
  "Your video is ready. It stays on this device unless you share it.";
const UNSAVED_NOTE = "This take is not saved. Press again to delete it.";
const CAMERA_STOPPED = "The camera stopped. Press Try again.";
const KEPT_WHAT_WAS_FILMED = "The camera stopped. Here is what was filmed.";
const CHECK_DOWNLOAD_NOTE =
  "Check that your download finished, then press again.";
const CONFIRM_PAUSE_MS = 300; // a double tap, or a held key, is not a second answer
const MAX_TAKES = 3; // a minute is about 20 MB, and a few short tries beat many
const FULL_NOTE = "You have three takes. Delete one to record another.";
const NO_CAPTIONS =
  "Captions did not work here, so they are off. Press Record again.";
const CAPTION_FPS = 30;
const CAPTION_SIZE = 0.062; // of the picture's shorter side
const CAPTION_WIDTH = 0.84; // of the picture, clear of the sides
const CAPTION_HEIGHT = 0.7; // down the picture, above where apps put their own text
// The caption styles: a dark pill, white letters with an ink edge, or a marigold card.
const CAPTION_LOOKS = {
  label: { weight: 700, scale: 1, leading: 1.6 },
  bold: { weight: 800, scale: 1.2, leading: 1.45 },
  poster: { weight: 800, scale: 1, leading: 1.5 },
};
const CAPTION_INK = "#14103a";
const CAPTION_MARIGOLD = "#ffc21f";
const MOST_CROP = 1.25; // past this the camera's whole picture is shown, with bars beside it

const studio = byId("studio");
const preview = byId("studio-video");
const replay = byId("studio-replay");
const takeButton = byId("studio-take");
const nextButton = byId("studio-next");
const studioNote = byId("studio-note");
const studioTime = byId("studio-time");
const countdown = byId("studio-countdown");
const saveLink = byId("studio-save");
const shareButton = byId("studio-share");
const styleBar = byId("studio-captions");
const styleButtons = [...styleBar.querySelectorAll("[data-look]")];
const view = byId("studio-view");
const guide = byId("studio-guide"); // on screen: where the caption will sit
const backButton = byId("studio-back");
const takesBar = byId("studio-takes");
// Drawn on while filming, and recorded in place of the camera. It is never seen.
const captionCanvas = document.createElement("canvas");
captionCanvas.className = "studio-canvas";
captionCanvas.setAttribute("aria-hidden", "true");
studio.append(captionCanvas);

let camera = null; // the open camera stream
let filming = null; // the video recorder, while it runs
let cueAt = 0;
let script = []; // the lines as they were when the camera opened: card and captions agree
let takes = []; // {number, file, url, name, saved, downloadStarted}, oldest first
let shown = 0; // which of them is playing back
let takeCount = 0; // numbers stay put when one is deleted
let asked = null; // {what, at}: the question before deleting, while it is showing
const canCaption = typeof captionCanvas.captureStream === "function";
let captionStyle = canCaption ? "label" : "off";
styleBar.hidden = !canCaption;
let cameraLost = false;
let sharing = false;
let takeClock = 0;
let counting = 0; // the countdown in progress, or 0
let counts = 0;
let visit = 0; // Each open, retake or close starts a new one: late answers are dropped.

// Any new message takes the question about deleting off the screen, so it is asked again.
function say(message) {
  studioNote.textContent = message;
  asked = null;
}

function showCue() {
  const line = script[cueAt];
  const next = script[cueAt + 1];
  byId("studio-count").textContent = `Line ${cueAt + 1} of ${script.length}`;
  byId("studio-line").textContent = line.text;
  byId("studio-line").lang = webLanguage(line.language);
  byId("studio-after-line").textContent = next ? next.text : "";
  byId("studio-after-line").lang = webLanguage(line.language);
  nextButton.textContent = next ? "Next line" : "First line";
  showProgress();
  drawGuide();
}

// One part for each line: said, being said, still to come.
function showProgress() {
  [...byId("studio-progress").children].forEach((part, index) => {
    part.hidden = index >= script.length;
    part.dataset.part =
      index < cueAt ? "done" : index === cueAt ? "now" : "next";
  });
}

function moveCue() {
  cueAt = (cueAt + 1) % script.length;
  showCue();
}

// Buttons come and go on this screen: the keyboard must not fall out of it.
function keepFocus(button) {
  const at = document.activeElement;
  // No boxes: it, or something around it, has been hidden.
  if (!studio.contains(at) || !at.getClientRects().length) button.focus();
}

// The camera screen, or the screen that plays a take back.
function showReplay(on) {
  studio.classList.toggle("replaying", on);
  replay.hidden = !on;
  byId("studio-title").hidden = !on;
  byId("studio-done").hidden = !on;
  preview.hidden = on;
  byId("studio-card").hidden = on;
  byId("studio-bar").hidden = on;
  showTakes();
}

// Three places for takes, filled as they are made. A tick marks one that was shared.
function showSlots() {
  [...byId("studio-slots").children].forEach((slot, index) => {
    slot.classList.toggle("filled", index < takes.length);
    slot.classList.toggle("saved", Boolean(takes[index]?.saved));
    slot.textContent = takes[index]?.number ?? index + 1;
  });
}

// The takes to choose between while watching, and the way back to them from the camera.
function showTakes() {
  showSlots();
  backButton.hidden = takes.length === 0 || Boolean(filming);
  backButton.textContent = `My takes (${takes.length})`;
  takesBar.hidden = replay.hidden || takes.length < 2;
  takesBar.replaceChildren(
    ...takes.map((take, index) => {
      const chip = element("button", "take-chip", `Take ${take.number}`);
      chip.type = "button";
      chip.setAttribute("aria-pressed", String(index === shown));
      if (take.saved) chip.classList.add("saved");
      chip.addEventListener("click", () => openTake(index, DONE_NOTE));
      return chip;
    }),
  );
}

function releaseCamera() {
  if (camera) camera.getTracks().forEach((track) => track.stop());
  camera = null;
  preview.srcObject = null;
  clearGuide();
}

// Lets go of the video that is playing, not of the take itself.
function stopReplay() {
  replay.pause();
  replay.removeAttribute("src");
  saveLink.removeAttribute("href");
}

function openTake(index, note) {
  const take = takes[index];
  const focused = takesBar.contains(document.activeElement);
  shown = index;
  replay.src = take.url;
  byId("studio-title").textContent = `Take ${take.number}`;
  saveLink.href = take.url;
  saveLink.download = take.name;
  shareButton.hidden = !navigator.canShare?.({ files: [take.file] });
  showReplay(true);
  say(note);
  if (focused) takesBar.children[index].focus();
  else keepFocus(shareButton.hidden ? saveLink : shareButton);
}

function discard(doomed) {
  doomed.forEach((take) => URL.revokeObjectURL(take.url));
  takes = takes.filter((take) => !doomed.includes(take));
}

// A take is deleted only when asked for twice, unless it was shared. `what` is which
// question this is, so that answering one never answers another.
function mayDelete(what, doomed) {
  const unsaved = doomed.filter((take) => !take.saved);
  if (!unsaved.length) return true;
  if (asked && asked.what === what)
    return Date.now() - asked.at >= CONFIRM_PAUSE_MS;
  say(deleteQuestion(unsaved));
  asked = { what, at: Date.now() };
  return false;
}

// Names every take the next press would delete.
function deleteQuestion(unsaved) {
  // Only when each of them was downloaded can a finished download be all there is to check.
  if (unsaved.every((take) => take.downloadStarted)) return CHECK_DOWNLOAD_NOTE;
  if (unsaved.length > 1)
    return `${unsaved.length} takes are not saved. Press again to delete them.`;
  const [take] = unsaved;
  if (take === takes[shown] && !replay.hidden) return UNSAVED_NOTE;
  return `Take ${take.number} is not saved. Press again to delete it.`;
}

function deleteTake() {
  const take = takes[shown];
  if (!take || !mayDelete(`take ${take.number}`, [take])) return;
  stopReplay();
  discard([take]);
  if (takes.length) openTake(Math.min(shown, takes.length - 1), DONE_NOTE);
  else startCamera();
}

/* ---- captions: the line being said, drawn into the video ---- */

function setStyle(name) {
  captionStyle = name;
  styleButtons.forEach((button) =>
    button.setAttribute("aria-pressed", String(button.dataset.look === name)),
  );
  drawGuide();
}

// The style cannot change in the middle of a take. The row keeps its room, so the
// picture does not jump.
const lockStyles = (on) => styleBar.classList.toggle("locked", on);

// The same letters the line has on the page, chosen by its language.
const captionFont = (size, weight) =>
  `${weight} ${size}px ${getComputedStyle(byId("studio-line")).fontFamily}`;

// A canvas does not wait for a font, so have them ready before the first frame.
const loadCaptionFonts = () =>
  Promise.all(
    script.flatMap((line) =>
      [700, 800].map((weight) =>
        document.fonts.load(captionFont(40, weight), line.text),
      ),
    ),
  ).catch(() => {});

function wrapWords(pen, text, width) {
  return text.split(/\s+/).reduce((rows, word) => {
    const last = rows[rows.length - 1];
    const joined = last ? `${last} ${word}` : word;
    if (!last || pen.measureText(joined).width <= width)
      return [...rows.slice(0, -1), joined];
    return [...rows, word];
  }, []);
}

// The rows of a caption and the size of its letters, for a picture this big.
function fitCaption(pen, width, height, text, look) {
  let size = Math.round(Math.min(width, height) * CAPTION_SIZE * look.scale);
  const room = width * CAPTION_WIDTH;
  pen.font = captionFont(size, look.weight);
  let rows = wrapWords(pen, text, room);
  // One long word can be wider than the picture: make the letters smaller until it fits.
  while (size > 16 && rows.some((row) => pen.measureText(row).width > room)) {
    size -= 2;
    pen.font = captionFont(size, look.weight);
    rows = wrapWords(pen, text, room);
  }
  return { size, rows };
}

function fillBox(pen, x, y, wide, tall, radius, colour) {
  pen.fillStyle = colour;
  pen.beginPath();
  if (pen.roundRect) pen.roundRect(x, y, wide, tall, radius);
  else pen.rect(x, y, wide, tall);
  pen.fill();
}

// What goes behind all the rows together: only the poster style has one.
function drawPosterCard(pen, width, { size, rows }, top, step) {
  const wide =
    Math.max(...rows.map((row) => pen.measureText(row).width)) + size * 1.3;
  const tall = step * rows.length + size * 0.45;
  const x = (width - wide) / 2;
  const y = top - size * 0.35; // the Indian scripts hang from the top of the line
  const edge = size * 0.12;
  const lift = size * 0.22;
  fillBox(pen, x - edge + lift, y - edge + lift, wide + edge * 2, tall + edge * 2, size / 2, CAPTION_INK);
  fillBox(pen, x - edge, y - edge, wide + edge * 2, tall + edge * 2, size / 2, CAPTION_INK);
  fillBox(pen, x, y, wide, tall, size * 0.4, CAPTION_MARIGOLD);
}

function drawRow(pen, row, x, middle, size, step) {
  if (captionStyle === "label") {
    const wide = pen.measureText(row).width + size;
    fillBox(pen, x - wide / 2, middle - step / 2, wide, step, size / 2, "rgb(20 16 58 / 0.85)");
  }
  if (captionStyle === "bold") {
    pen.lineJoin = "round";
    pen.lineWidth = size * 0.26;
    pen.strokeStyle = CAPTION_INK;
    pen.strokeText(row, x, middle);
  }
  pen.fillStyle = captionStyle === "poster" ? CAPTION_INK : "#fff";
  pen.fillText(row, x, middle);
}

function drawCaption(pen, width, height, text) {
  const look = CAPTION_LOOKS[captionStyle];
  if (!look) return;
  const fitted = fitCaption(pen, width, height, text, look);
  const step = fitted.size * look.leading;
  const top = height * CAPTION_HEIGHT - (step * fitted.rows.length) / 2;
  pen.textAlign = "center";
  pen.textBaseline = "middle";
  if (captionStyle === "poster") drawPosterCard(pen, width, fitted, top, step);
  fitted.rows.forEach((row, index) => {
    const middle = top + step * index + step / 2;
    drawRow(pen, row, width / 2, middle, fitted.size, step);
  });
}

function clearGuide() {
  guide.getContext("2d").clearRect(0, 0, guide.width, guide.height);
}

// The caption over the live picture, at the camera's own size, so that the screen
// scales it exactly as it scales the picture.
function drawGuide() {
  const { videoWidth: width, videoHeight: height } = preview;
  if (!width || !script.length) return clearGuide();
  guide.width = width;
  guide.height = height;
  drawCaption(guide.getContext("2d"), width, height, script[cueAt].text);
}

// Fill the screen, unless that would hide much of what is being recorded.
function fitView() {
  const { videoWidth, videoHeight } = preview;
  const { clientWidth, clientHeight } = view;
  if (!videoWidth || !clientWidth || !clientHeight) return;
  const crop = videoWidth / videoHeight / (clientWidth / clientHeight);
  studio.classList.toggle("whole", crop > MOST_CROP || crop < 1 / MOST_CROP);
}

// The camera's picture, filling the canvas as it fills the screen, with the line over it.
function paintFrame() {
  const pen = captionCanvas.getContext("2d");
  const { width, height } = captionCanvas;
  const scale = Math.max(
    width / preview.videoWidth,
    height / preview.videoHeight,
  );
  const wide = preview.videoWidth * scale;
  const tall = preview.videoHeight * scale;
  pen.drawImage(preview, (width - wide) / 2, (height - tall) / 2, wide, tall);
  drawCaption(pen, width, height, script[cueAt].text);
}

// What to record: the camera itself, or the captioned picture with the camera's sound.
function recordedPicture() {
  const plain = { stream: camera, captioned: false, stop: () => {} };
  if (captionStyle === "off" || !preview.videoWidth) return plain;
  captionCanvas.width = preview.videoWidth;
  captionCanvas.height = preview.videoHeight;
  paintFrame();
  const picture = captionCanvas.captureStream(CAPTION_FPS);
  const stream = new MediaStream([
    ...picture.getVideoTracks(),
    ...camera.getAudioTracks(),
  ]);
  // The loop starts only once nothing above can fail, so it is never left running.
  let frame = 0;
  const paint = () => {
    paintFrame();
    frame = requestAnimationFrame(paint);
  };
  frame = requestAnimationFrame(paint);
  return {
    stream,
    captioned: true,
    stop: () => {
      cancelAnimationFrame(frame);
      picture.getTracks().forEach((track) => track.stop());
    },
  };
}

const cameraWish = (width, height) => ({
  audio: { echoCancellation: true, noiseSuppression: true },
  video: {
    facingMode: "user",
    width: { ideal: width },
    height: { ideal: height },
    frameRate: { ideal: 30 },
  },
});

function firstFrame() {
  return new Promise((resolve) => {
    if (preview.requestVideoFrameCallback)
      preview.requestVideoFrameCallback(() => resolve());
    else preview.addEventListener("playing", resolve, { once: true });
    setTimeout(resolve, 1500);
  });
}

// Unplugged, or taken by another app.
function followTracks(stream) {
  stream.getTracks().forEach((track) =>
    track.addEventListener("ended", () => {
      if (camera !== stream) return;
      cameraLost = true;
      if (filming) return stopTake();
      showNoCamera(CAMERA_STOPPED);
    }),
  );
}

// The record button becomes the way to ask for the camera again.
function showNoCamera(message) {
  releaseCamera();
  cancelCount();
  takeButton.textContent = "Try again";
  takeButton.disabled = false;
  say(message);
}

async function showStream(stream) {
  camera = stream;
  followTracks(stream);
  preview.srcObject = stream;
  await preview.play().catch(() => {});
  await firstFrame();
}

const drop = (stream) => stream.getTracks().forEach((track) => track.stop());

// iPhones can give a sideways picture to an upright request: ask once more, the other way.
async function openCamera(mine) {
  const first = await navigator.mediaDevices.getUserMedia(
    cameraWish(1280, 720),
  );
  if (mine !== visit) return drop(first);
  await showStream(first);
  const upright = window.matchMedia("(orientation: portrait)").matches;
  if (mine !== visit || !upright || preview.videoWidth <= preview.videoHeight)
    return;
  releaseCamera();
  const second = await navigator.mediaDevices.getUserMedia(
    cameraWish(720, 1280),
  );
  if (mine !== visit) return drop(second);
  await showStream(second);
}

async function startCamera() {
  visit += 1;
  const mine = visit;
  cancelCount();
  stopReplay();
  cameraLost = false;
  showReplay(false);
  // A disabled button drops the keyboard's place: move it first.
  if (document.activeElement === takeButton) byId("studio-close").focus();
  takeButton.disabled = true;
  say("Starting the camera…");
  keepFocus(byId("studio-close"));
  if (!navigator.mediaDevices || !window.MediaRecorder) {
    say("This browser cannot record video. Try a recent Chrome or Safari.");
    return;
  }
  try {
    await openCamera(mine);
    if (mine !== visit) return;
    takeButton.disabled = false;
    say(READY_NOTE);
    if (document.activeElement === byId("studio-close")) takeButton.focus();
  } catch (error) {
    if (mine !== visit) return;
    showNoCamera(
      CAMERA_PROBLEMS[error.name] || "Could not start the camera. Try again.",
    );
  }
}

function showCount(number) {
  countdown.hidden = !number;
  countdown.textContent = number || "";
}

function cancelCount() {
  counting = 0;
  studio.classList.remove("counting");
  showCount(0);
  takeButton.textContent = "Record";
}

// Counts 3, 2, 1. Resolves false if it was cancelled or the screen moved on.
async function countDown() {
  counts += 1;
  const mine = counts;
  counting = mine;
  takeButton.textContent = "Cancel";
  studio.classList.add("counting");
  for (let number = COUNT_FROM; number > 0; number -= 1) {
    showCount(number);
    await new Promise((resolve) => setTimeout(resolve, 1000));
    if (counting !== mine) return false;
  }
  counting = 0;
  showCount(0);
  studio.classList.remove("counting");
  return true;
}

function showTakeTime() {
  const startedAt = Date.now();
  const show = () => {
    const seconds = Math.floor((Date.now() - startedAt) / 1000);
    const rest = String(seconds % 60).padStart(2, "0");
    studioTime.textContent = `${Math.floor(seconds / 60)}:${rest}`;
    if (seconds >= LONGEST_TAKE_S) stopTake();
  };
  studioTime.hidden = false;
  show();
  takeClock = setInterval(show, 250);
}

function stopTakeTime() {
  clearInterval(takeClock);
  studioTime.hidden = true;
}

function showTake(chunks, mimeType) {
  // The bare type: a codecs suffix makes Chrome refuse to share the file.
  const type = (mimeType || "video/mp4").split(";")[0];
  takeCount += 1;
  const extension = type === "video/webm" ? "webm" : "mp4";
  const name = `say-after-me-${takeCount}.${extension}`;
  const file = new File(chunks, name, { type });
  takes = [
    ...takes,
    {
      number: takeCount,
      file,
      name,
      url: URL.createObjectURL(file),
      saved: false,
      downloadStarted: false,
    },
  ];
  const note = cameraLost ? KEPT_WHAT_WAS_FILMED : DONE_NOTE;
  releaseCamera();
  openTake(takes.length - 1, note);
}

// Throws if the camera has gone, for the caller to say so.
function startRecorder(mine, picture) {
  if (camera.getTracks().some((track) => track.readyState === "ended"))
    throw new Error(CAMERA_STOPPED);
  const mimeType = VIDEO_TYPES.find((type) =>
    MediaRecorder.isTypeSupported(type),
  );
  const active = new MediaRecorder(picture.stream, {
    ...(mimeType && { mimeType }),
    videoBitsPerSecond: VIDEO_BITS,
  });
  let chunks = [];
  active.addEventListener("dataavailable", (event) => {
    if (event.data.size) chunks = [...chunks, event.data];
  });
  active.addEventListener("stop", () => {
    stopTakeTime();
    picture.stop();
    filming = null;
    takeButton.textContent = "Record";
    studio.classList.remove("rolling");
    lockStyles(false);
    if (mine !== visit) return; // the page is leaving
    if (chunks.length) return showTake(chunks, active.mimeType);
    showTakes();
    if (cameraLost || document.hidden) return showNoCamera(CAMERA_STOPPED);
    if (!picture.captioned) return say("Nothing was recorded. Try again.");
    setStyle("off");
    say(NO_CAPTIONS);
  });
  active.start(1000);
  return active;
}

function beginTake() {
  // A camera that has gone is not a fault of the captions.
  if (camera.getTracks().some((track) => track.readyState === "ended"))
    return showNoCamera(CAMERA_STOPPED);
  let picture = null;
  try {
    picture = recordedPicture();
    filming = startRecorder(visit, picture);
  } catch {
    picture?.stop();
    takeButton.textContent = "Record"; // the countdown left it saying "Cancel"
    if (captionStyle === "off") return showNoCamera(CAMERA_STOPPED);
    setStyle("off");
    say(NO_CAPTIONS);
    return;
  }
  takeButton.textContent = "Stop";
  studio.classList.add("rolling");
  lockStyles(true);
  showTakes();
  say(picture.captioned ? CAPTIONED_NOTE : FILMING_NOTE);
  showTakeTime();
}

function stopTake() {
  if (filming && filming.state !== "inactive") filming.stop();
}

async function pressTake() {
  if (filming) return stopTake();
  if (counting) return cancelCount();
  if (!camera) return startCamera();
  if (takes.length >= MAX_TAKES) return say(FULL_NOTE);
  cueAt = 0;
  showCue();
  say("");
  const ready = loadCaptionFonts();
  if (!(await countDown())) return;
  await ready;
  if (camera && !filming && !document.hidden) beginTake();
}

function openStudio() {
  if (recorder || !lines.length) return;
  stopPlayback();
  script = lines; // a rewrite makes a new list, so this one stays as it was
  cueAt = 0;
  showCue();
  studio.hidden = false;
  document.body.classList.add("filming");
  document.querySelector("main").inert = true;
  keepScreenOn();
  byId("studio-close").focus();
  startCamera();
  loadCaptionFonts().then(drawGuide);
}

function closeStudio() {
  if (studio.hidden) return;
  visit += 1;
  cancelCount();
  stopTake();
  stopTakeTime();
  releaseCamera();
  stopReplay();
  discard(takes);
  takeCount = 0;
  showTakes();
  letScreenSleep();
  studio.hidden = true;
  document.body.classList.remove("filming");
  document.querySelector("main").inert = false;
  byId("film").focus({ preventScroll: true });
}

// The Close button and Escape. While filming they stop, so the take is kept.
function pressClose() {
  if (studio.hidden) return;
  if (filming) return stopTake();
  if (counting) cancelCount(); // asked to close: nothing may start recording now
  if (mayDelete("close", takes)) closeStudio();
}

async function shareTake() {
  if (sharing) return; // the share sheet is already open
  sharing = true;
  const take = takes[shown];
  try {
    await navigator.share({ files: [take.file] });
    takes = takes.map((each) =>
      each === take ? { ...each, saved: true } : each,
    );
    showTakes();
    say(DONE_NOTE);
  } catch (error) {
    if (error.name !== "AbortError")
      say("Could not share it here. Use Download.");
  } finally {
    sharing = false;
  }
}

// A hidden page stops the camera on phones: keep what was filmed, and let go of the rest.
function followVisibility() {
  if (studio.hidden) return;
  if (document.hidden) {
    cancelCount();
    if (filming) stopTake();
    else {
      visit += 1; // a camera still opening is dropped when it arrives
      releaseCamera();
    }
    return;
  }
  keepScreenOn();
  if (!camera && !filming && replay.hidden) startCamera();
}

byId("film").addEventListener("click", openStudio);
byId("studio-close").addEventListener("click", pressClose);
byId("studio-again").addEventListener("click", () => {
  if (takes.length >= MAX_TAKES) return say(FULL_NOTE);
  startCamera(); // the takes so far are kept
});
byId("studio-delete").addEventListener("click", deleteTake);
backButton.addEventListener("click", () => {
  visit += 1; // a camera still opening is dropped when it arrives
  cancelCount();
  releaseCamera();
  openTake(Math.min(shown, takes.length - 1), DONE_NOTE);
});
styleButtons.forEach((button) =>
  button.addEventListener("click", () => setStyle(button.dataset.look)),
);
// The camera's picture arrives, or turns with the phone.
preview.addEventListener("resize", () => {
  fitView();
  drawGuide();
});
window.addEventListener("resize", fitView);
takeButton.addEventListener("click", pressTake);
nextButton.addEventListener("click", moveCue);
byId("studio-card").addEventListener("click", moveCue);
saveLink.addEventListener("click", () => {
  takes = takes.map((each, index) =>
    index === shown ? { ...each, downloadStarted: true } : each,
  );
  say(DONE_NOTE);
});
shareButton.addEventListener("click", shareTake);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !event.repeat) pressClose();
});
document.addEventListener("visibilitychange", followVisibility);
window.addEventListener("pagehide", closeStudio);
