// Live cameras, as HLS. The operator's server starts to encode when somebody looks, and a picture
// takes some 4.6 Mbit/s: so a stream opens only on request, and stops by itself. Lists show one
// frame, taken again every quarter of an hour at most.
const KEEP = 15 * 60_000, LONG = 5 * 60_000, WAIT = 20_000, MOST = 2;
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
async function grab(url) {
  const video = Object.assign(document.createElement("video"), { muted: true, playsInline: true, crossOrigin: "anonymous" });
  let stream, timer;
  try {
    await new Promise((done, failed) => {
      timer = setTimeout(() => failed(new Error("no answer")), WAIT);
      video.onloadeddata = done;
      attach(video, url, () => failed(new Error("no stream"))).then((s) => { stream = s; }, failed);
    });
    const canvas = document.createElement("canvas"); canvas.width = 640; canvas.height = Math.round(640 * video.videoHeight / video.videoWidth);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    return { at: Date.now(), src: canvas.toDataURL("image/jpeg", 0.8) };
  } finally { clearTimeout(timer); stream?.end(); }
}
// One frame of a live camera; those who ask together share it.
export function frame(url) {
  const kept = frames.get(url);
  if (kept && Date.now() - kept.asked < KEEP) return kept.answer;
  const answer = new Promise((done, failed) => queue.push(() => grab(url).then(done, failed)));
  answer.catch(() => {}); frames.set(url, { asked: Date.now(), answer }); next();
  return answer;
}
