// Live cameras, as HLS. The operator's server starts to encode when somebody looks, and a picture
// takes some 4.6 Mbit/s: so a stream opens only on request, and stops by itself. Lists repeat a
// clip of five seconds, taken again every quarter of an hour at most.
const KEEP = 15 * 60_000, LONG = 5 * 60_000, WAIT = 20_000, MOST = 2, CLIP = 5;
const library = () => import("./vendor/hls.light.min.mjs").then((m) => m.default);

async function attach(video, url, failed) {
  const Hls = await library();
  if (Hls.isSupported()) {
    const hls = new Hls({ enableWorker: false, maxBufferLength: 6, maxMaxBufferLength: 10, backBufferLength: 10 });
    hls.on(Hls.Events.ERROR, (_, data) => { if (data.fatal) { hls.destroy(); failed(); } });
    hls.loadSource(url); hls.attachMedia(video);
    return { stop: () => hls.stopLoad(), go: () => hls.startLoad(-1), end: () => hls.destroy() };
  }
  if (!video.canPlayType("application/vnd.apple.mpegurl")) throw new Error("no HLS here"); // Safari on the iPhone plays it alone
  video.src = url; video.onerror = failed;
  return { stop() {}, go() {}, end() { video.removeAttribute("src"); video.load(); } };
}
// Plays until it leaves the page, or for five minutes: then it waits for a press on play.
export function play(video, url, failed = () => {}) {
  Object.assign(video, { autoplay: true, muted: true, playsInline: true, controls: true });
  let stream = null, since = Date.now(), seen = false, over = false;
  const end = () => { over = true; clearInterval(watch); stream?.end(); };
  const fail = () => { if (!over) { end(); failed(); } };
  const watch = setInterval(() => {
    seen ||= video.isConnected;
    if ((seen && !video.isConnected) || (!seen && Date.now() - since > WAIT)) end();
    else if (!video.paused && (Date.now() - since > LONG || document.hidden)) video.pause();
  }, 1000);
  video.addEventListener("pause", () => stream?.stop());
  video.addEventListener("play", () => { since = Date.now(); stream?.go(); });
  attach(video, url, fail).then((s) => { stream = s; if (over) s.end(); }).catch(fail);
}

const frames = new Map(), queue = [];
let busy = 0;
function next() {
  while (busy < MOST && queue.length) { busy += 1; queue.shift()().finally(() => { busy -= 1; next(); }); }
}
// Five seconds of the stream, drawn small and recorded again here: the operator has only the full
// size. What comes out is a clip of some tens of kilobytes that a list can repeat at no cost.
async function record(video, canvas, pen) {
  const type = ["video/webm;codecs=vp8", "video/webm", "video/mp4"].find((t) => globalThis.MediaRecorder?.isTypeSupported(t));
  if (!type || !canvas.captureStream) return null;
  const tape = canvas.captureStream(10), recorder = new MediaRecorder(tape, { mimeType: type, videoBitsPerSecond: 300_000 }), parts = [];
  recorder.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
  const stopped = new Promise((done, failed) => { recorder.onstop = done; recorder.onerror = failed; });
  const from = video.currentTime, started = Date.now(), timer = setInterval(() => {
    pen.drawImage(video, 0, 0, canvas.width, canvas.height);
    if ((video.currentTime - from >= CLIP || Date.now() - started > 2500 * CLIP) && recorder.state === "recording") recorder.stop();
  }, 100);
  try {
    await video.play(); recorder.start(); await stopped;
    return video.currentTime - from >= 1 && parts.length ? URL.createObjectURL(new Blob(parts, { type: type.split(";")[0] })) : null;
  } finally { clearInterval(timer); for (const t of tape.getTracks()) t.stop(); }
}
async function grab(url) {
  const video = Object.assign(document.createElement("video"), { muted: true, playsInline: true });
  let stream, timer;
  try {
    await new Promise((done, failed) => {
      timer = setTimeout(() => failed(new Error("no answer")), WAIT);
      video.onloadeddata = done;
      attach(video, url, () => failed(new Error("no stream"))).then((s) => { stream = s; }, failed);
    });
    const canvas = document.createElement("canvas"), pen = canvas.getContext("2d"); canvas.width = 480; canvas.height = Math.round(240 * video.videoHeight / video.videoWidth) * 2;
    pen.drawImage(video, 0, 0, canvas.width, canvas.height);
    const picture = canvas.toDataURL("image/jpeg", 0.8);
    return { picture, clip: await record(video, canvas, pen).catch(() => null) };
  } finally { clearTimeout(timer); stream?.end(); }
}
// A short clip of a live camera and its first picture; those who ask together share them.
export function glimpse(url) {
  const kept = frames.get(url);
  if (kept && Date.now() - kept.asked < KEEP) return kept.answer;
  kept?.answer.then((old) => { if (old.clip) setTimeout(() => URL.revokeObjectURL(old.clip), KEEP); }, () => {});
  const answer = new Promise((done, failed) => queue.push(() => grab(url).then(done, failed)));
  answer.catch(() => {}); frames.set(url, { asked: Date.now(), answer }); next();
  return answer;
}
