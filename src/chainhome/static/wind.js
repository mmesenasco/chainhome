// The wind as something that moves: colours for its strength, and grains that it carries along.
// The same for both views. The data are small files, one for each hour, of the Italian model.

// Kilometres an hour, and the colour from there on. A breeze leaves the map as it is.
export const STRENGTH = [[0, [40, 70, 110, 0]], [8, [58, 130, 170, 70]], [20, [56, 189, 178, 150]], [35, [104, 200, 84, 175]], [50, [240, 205, 70, 190]], [70, [245, 140, 60, 205]], [90, [226, 70, 90, 215]], [120, [170, 60, 190, 225]]];
const colourOf = (kmh) => {
  const i = Math.max(0, STRENGTH.findLastIndex(([from]) => kmh >= from)), [from, a] = STRENGTH[i], [to, b] = STRENGTH[i + 1] || [from + 1, a];
  const f = Math.min(1, (kmh - from) / (to - from));
  return a.map((v, k) => v + (b[k] - v) * f);
};
const TABLE = Uint8ClampedArray.from({ length: 151 * 4 }, (_, i) => colourOf(Math.floor(i / 4))[i % 4]); // one colour for each km/h
export const gradient = `linear-gradient(to right, ${STRENGTH.map(([kmh, [r, g, b]]) => `rgb(${r},${g},${b}) ${Math.round(kmh / 1.2)}%`).join(", ")})`;
const mercator = (lat) => (1 - Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) / Math.PI) / 2;
const latitude = (y) => (Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180) / Math.PI;
const LIFE = 90, PACE = 0.55; // frames a grain lives, and pixels a frame for each metre a second

export function windOn(map, before) {
  const sheet = Object.assign(document.createElement("canvas"), { className: "wind-sheet" }), pen = sheet.getContext("2d");
  map.getCanvasContainer().append(sheet);
  const canvas = document.createElement("canvas"), visible = (yes) => { if (map.getLayer("breeze")) map.setLayoutProperty("breeze", "visibility", yes ? "visible" : "none"); };
  const kept = new Map(), still = matchMedia("(prefers-reduced-motion: reduce)");
  let meta = null, read = 0, field = null, shown = 0, on = false, frame = 0, grains = [], turn = 0;

  async function hours() {
    if (!meta || Date.now() - read > 600_000) {
      const answer = await fetch("/api/wind");
      meta = answer.ok ? await answer.json() : null; read = Date.now();
    }
    return meta?.active ? meta.hours : [];
  }
  async function load(hour) {
    if (!kept.has(hour.url)) {
      const answer = await fetch(hour.url);
      if (!answer.ok) throw new Error(`wind: ${answer.status}`);
      kept.set(hour.url, new Int8Array(await answer.arrayBuffer()));
      if (kept.size > 40) kept.delete(kept.keys().next().value);
    }
    return kept.get(hour.url);
  }
  // Eastward and northward, in metres a second, between the four cells around a point.
  function at(lon, lat) {
    if (!field) return null;
    const { rows, cols, unit } = meta, x = (lon - meta.west) / meta.broad, y = (lat - meta.south) / meta.tall;
    if (x < 0 || y < 0 || x >= cols - 1 || y >= rows - 1) return null;
    const i = Math.floor(x), j = Math.floor(y), fx = x - i, fy = y - j, k = j * cols + i, n = rows * cols;
    const mix = (o) => ((field[o + k] * (1 - fx) + field[o + k + 1] * fx) * (1 - fy) + (field[o + k + cols] * (1 - fx) + field[o + k + cols + 1] * fx) * fy) * unit;
    return [mix(0), mix(n)];
  }
  // The model has straight rows of latitude, the map does not: the picture is drawn line by line.
  function paint() {
    const { rows, cols } = meta, west = meta.west, east = west + meta.broad * (cols - 1.001), south = meta.south, north = south + meta.tall * (rows - 1.001);
    const top = mercator(north), bottom = mercator(south), w = cols * 2, h = Math.round((w * (bottom - top) * 360) / (east - west));
    if (canvas.width !== w || canvas.height !== h) Object.assign(canvas, { width: w, height: h });
    const ink = canvas.getContext("2d"), picture = ink.createImageData(w, h);
    for (let y = 0, k = 0; y < h; y++) {
      const lat = latitude(top + ((y + 0.5) / h) * (bottom - top));
      for (let x = 0; x < w; x++, k += 4) {
        const v = at(west + ((x + 0.5) / w) * (east - west), lat);
        if (!v) continue;
        const i = Math.min(150, Math.round(Math.hypot(...v) * 3.6)) * 4;
        picture.data.set(TABLE.subarray(i, i + 4), k);
      }
    }
    ink.putImageData(picture, 0, 0);
    const source = map.getSource("breeze");
    if (source) { source.play(); source.pause(); map.triggerRepaint(); return; } // reads the canvas once more
    map.addSource("breeze", { type: "canvas", canvas, animate: false, coordinates: [[west, north], [east, north], [east, south], [west, south]] });
    map.addLayer({ id: "breeze", type: "raster", source: "breeze", paint: { "raster-opacity": 0.75, "raster-fade-duration": 0 } }, before);
  }

  function size() {
    const box = map.getCanvas(), ratio = Math.min(2, devicePixelRatio || 1), w = box.clientWidth, h = box.clientHeight;
    sheet.width = w * ratio; sheet.height = h * ratio;
    pen.setTransform(ratio, 0, 0, ratio, 0, 0);
    grains = Array.from({ length: Math.min(2600, Math.round((w * h) / 420)) }, () => ({ age: Math.floor(Math.random() * LIFE), x: null }));
  }
  function born(g, w, h) {
    const p = map.unproject([Math.random() * w, Math.random() * h]);
    g.lon = p.lng; g.lat = p.lat; g.age = Math.floor(Math.random() * 20); g.x = null;
  }
  function step() {
    const w = sheet.clientWidth, h = sheet.clientHeight, scale = 512 * 2 ** map.getZoom();
    pen.globalCompositeOperation = "destination-in"; pen.fillStyle = "rgba(0,0,0,0.93)"; pen.fillRect(0, 0, w, h);
    pen.globalCompositeOperation = "source-over"; pen.lineWidth = 1.3; pen.strokeStyle = "rgba(255,255,255,0.8)";
    pen.beginPath();
    for (const g of grains) {
      const v = g.lon == null || ++g.age > LIFE ? null : at(g.lon, g.lat);
      if (!v) { born(g, w, h); continue; }
      const far = PACE / scale; // of the whole world, for each metre a second
      g.lon += v[0] * far * 360; g.lat = latitude(mercator(g.lat) - v[1] * far);
      const p = map.project([g.lon, g.lat]);
      if (g.x != null) { pen.moveTo(g.x, g.y); pen.lineTo(p.x, p.y); }
      g.x = p.x; g.y = p.y;
      if (p.x < -20 || p.y < -20 || p.x > w + 20 || p.y > h + 20) g.age = LIFE;
    }
    pen.stroke();
  }
  function run() {
    cancelAnimationFrame(frame);
    if (!on || !field) return;
    if (still.matches) { for (let i = 0; i < 40; i++) step(); return; } // a still picture of the same thing
    let last = 0;
    const loop = (t) => { frame = requestAnimationFrame(loop); if (document.hidden || map.isMoving() || t - last < 30) return; last = t; step(); };
    frame = requestAnimationFrame(loop);
  }
  const wipe = () => { pen.clearRect(0, 0, sheet.width, sheet.height); for (const g of grains) g.x = null; };
  map.on("movestart", wipe); map.on("move", wipe);
  map.on("moveend", () => { wipe(); if (on && still.matches) run(); });
  map.on("resize", () => { if (on) { size(); run(); } });

  return {
    at, hours,
    get hour() { return shown; },
    // Shows the hour closest to a moment, if there is one within an hour and a half.
    async show(moment = Date.now() / 1000) {
      const mine = ++turn, list = await hours(), hour = list.reduce((best, x) => (!best || Math.abs(x.ts - moment) < Math.abs(best.ts - moment) ? x : best), null);
      if (mine !== turn) return undefined; // a newer request took its place
      if (!hour || Math.abs(hour.ts - moment) > 5400) { this.hide(); return null; }
      const data = await load(hour);
      if (mine !== turn) return undefined; // a newer request took its place
      if (data !== field) { field = data; paint(); }
      shown = hour.ts;
      if (!on) { on = true; size(); }
      visible(true);
      wipe(); run();
      return hour.ts;
    },
    hide() {
      turn++; on = false; cancelAnimationFrame(frame); wipe();
      visible(false);
    },
  };
}

// The scale of the colours and the hours to come, for either view. "words" has the texts.
export function windBox(map, wind, words) {
  const box = document.createElement("div"), title = document.createElement("b"), slider = Object.assign(document.createElement("input"), { type: "range", min: 0, step: 1 }), scale = document.createElement("div"), here = document.createElement("span"), marks = document.createElement("small"), play = document.createElement("button");
  box.className = "wind-box"; box.hidden = true; scale.className = "wind-scale"; marks.className = "wind-marks";
  scale.style.background = gradient;
  marks.append(...[0, 30, 60, 90, 120].map((v) => Object.assign(document.createElement("span"), { textContent: v ? String(v) : "km/h" })));
  slider.setAttribute("aria-label", words.slider); play.type = "button";
  let list = [], timer = null, last = 0;
  const label = () => { play.textContent = timer ? "❚❚" : "▶"; play.setAttribute("aria-label", timer ? words.pause : words.play); };
  const stop = () => { clearInterval(timer); timer = null; label(); };
  const say = (ts) => { title.textContent = words.title(ts); };
  const go = async (i) => { slider.value = String(i); last = list[i].ts; say(last); await wind.show(last).catch((error) => console.warn(error)); };
  slider.oninput = () => { stop(); go(Number(slider.value)); };
  play.onclick = () => {
    if (timer) { stop(); return; }
    timer = setInterval(() => go((Number(slider.value) + 1) % list.length), 1600); label();
  };
  label();
  map.on("mousemove", (e) => { if (box.hidden) return; const v = wind.at(e.lngLat.lng, e.lngLat.lat); here.textContent = v ? words.here(Math.round(Math.hypot(...v) * 3.6), (Math.atan2(-v[0], -v[1]) * 180 / Math.PI + 360) % 360) : ""; });
  map.on("mouseout", () => { here.textContent = ""; });
  const head = document.createElement("div"); head.className = "wind-head"; head.append(play, title, here); here.className = "wind-here";
  box.append(head, slider, scale, marks);
  return {
    box,
    // From now on; "moment" is a past one, and then there is nothing to choose.
    async open(moment = null) {
      const now = Date.now() / 1000, all = await wind.hours();
      list = moment == null ? all.filter((h) => h.ts > now - 1800) : [];
      const ts = moment == null && list.some((h) => h.ts === last) ? last : await wind.show(moment ?? now);
      if (ts === undefined) return true;
      if (ts === null) { this.close(); return false; }
      if (moment == null && ts === last && await wind.show(ts) == null) return true;
      last = ts; say(ts);
      slider.max = String(Math.max(0, list.length - 1)); slider.value = String(Math.max(0, list.findIndex((h) => h.ts === ts)));
      slider.hidden = play.hidden = list.length < 2; box.hidden = false;
      return true;
    },
    close() { stop(); last = 0; box.hidden = true; wind.hide(); },
  };
}
export const compass = (from) => ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][Math.round(from / 45) % 8];
