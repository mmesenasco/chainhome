// A dark map with real relief, in two lights and one accent per theme.
// Borders, places and roads: OpenFreeMap (OpenStreetMap). Heights: Terrain Tiles on AWS.
import { trainLayers } from "./symbols.js";
export const HEIGHTS = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
export const LIGHT = {
  day: { land: "#24323F", wood: "#24403B", water: "#12283A", river: "#4C86AB", main: "#6C7F90", minor: "#3D4E5D", motor: "#8496A6", rail: "#8296A8", town: "#8FA1B0", townFill: 0.3, shadow: "#0D161E", shine: "#8FA9B8", accent: "#1A2731", relief: 0.6, text: "#F0F5F8", dim: "#B7C6D1", halo: "#17222C", border: "#8398A8", sky: "#3E6A8A", horizon: "#9CC0D4", fog: "#4A6B80", ground: "#7E93A6", street: "#53677A" },
  night: { land: "#131E30", wood: "#152636", water: "#080F1C", river: "#2F668F", main: "#3D5070", minor: "#24344D", motor: "#566D90", rail: "#5D7391", town: "#F2B95A", townFill: 0.42, shadow: "#02060D", shine: "#4F6B8E", accent: "#0B1424", relief: 0.75, text: "#DCE6F4", dim: "#9DB0CA", halo: "#0B1220", border: "#566C8C", sky: "#0B1220", horizon: "#2F4C75", fog: "#152744", ground: "#4E6484", street: "#344A6B" },
  // For the desk: no colour at all, so that the only colours are those of what happens.
  plain: { land: "#111417", wood: "#121619", water: "#07090A", river: "#2C3439", main: "#4A555B", minor: "#2F373C", motor: "#77848B", rail: "#56626A", town: "#3A4348", townFill: 0.4, shadow: "#020303", shine: "#3B454B", accent: "#0A0C0E", relief: 0.6, text: "#D5DCE0", dim: "#98A4AA", halo: "#0B0D0F", border: "#5A666D", sky: "#0B0D0F", horizon: "#2A3034", fog: "#14181B", ground: "#3A4348", street: "#353E43" },
};
// Kept in the browser, and the same for both views: auto, day or night.
export const choice = { get: () => { try { return localStorage.getItem("chainhome-light") || "auto"; } catch { return "auto"; } }, set: (v) => { try { localStorage.setItem("chainhome-light", v); } catch { /* private window */ } } };
function sunUp([lon, lat], t = Date.now()) {
  const d = t / 86400000 - 10957.5, r = Math.PI / 180, g = (357.529 + 0.98560028 * d) * r, q = 280.459 + 0.98564736 * d;
  const l = (q + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * r, e = 23.439 * r, dec = Math.asin(Math.sin(e) * Math.sin(l));
  const hour = (280.46061837 + 360.98564736629 * d + lon) * r - Math.atan2(Math.cos(e) * Math.sin(l), Math.cos(l));
  return Math.sin(lat * r) * Math.sin(dec) + Math.cos(lat * r) * Math.cos(dec) * Math.cos(hour) > -0.05;
}
export const dayNow = (home, light = choice.get()) => (light === "auto" ? sunUp(home) : light === "day");
const NAME = ["coalesce", ["get", `name:${(navigator.language || "en").slice(0, 2)}`], ["get", "name:latin"], ["get", "name"]];
const EMPTY = { type: "geojson", data: { type: "FeatureCollection", features: [] } };
const NONE = "#000000";

// Close up, every view shows the roads: they tell where one is. The names come with them.
const NEAR = { motor: 8.5, main: 9.5, rail: 10, minor: 11, street: 12.5 }, FAR = { motor: 5, main: 8, rail: 8, minor: 10, street: 12.5 };
const line = (id, classes, minzoom, width) => ({
  id, type: "line", source: "osm", "source-layer": "transportation", minzoom,
  filter: ["all", ["in", ["get", "class"], ["literal", classes]], ["!", ["has", "service"]]], layout: { "line-cap": "round", "line-join": "round" },
  paint: { "line-color": NONE, "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], 7, width * 0.35, 13, width * 2.2] },
});
const place = (id, classes, minzoom, size, font) => ({
  id, type: "symbol", source: "osm", "source-layer": "place", minzoom, maxzoom: 14, filter: ["in", ["get", "class"], ["literal", classes]],
  layout: { "text-field": NAME, "text-font": [font], "text-size": size, "text-padding": 10, "text-variable-anchor": ["center", "top", "bottom", "left", "right"], "text-radial-offset": 0.9, "symbol-sort-key": ["coalesce", ["get", "rank"], 99] }, paint: { "text-color": NONE, "text-halo-width": 1.6 },
});
const dem = () => ({ type: "raster-dem", encoding: "terrarium", tileSize: 256, maxzoom: 12, tiles: [HEIGHTS] });

// Aircraft and ships point where they go, and turn with the map; a road sign always stands upright.
const symbols = (id, moving) => ({ id, type: "symbol", source: "marks", filter: ["==", ["get", "moving"], moving], layout: { "icon-image": ["get", "icon"], "icon-allow-overlap": true, "icon-ignore-placement": moving, "icon-rotate": ["get", "turn"], "icon-rotation-alignment": moving ? "map" : "viewport", "icon-pitch-alignment": "viewport", "symbol-sort-key": ["-", ["get", "order"]],
  "icon-size": ["interpolate", ["linear"], ["zoom"], 4, ["*", 0.5, ["get", "size"]], 9, ["*", 0.75, ["get", "size"]], 13, ["get", "size"]] } });
export const style = (tiles) => ({
  version: 8, glyphs: `${tiles}/fonts/{fontstack}/{range}.pbf`,
  sources: {
    osm: { type: "vector", url: `${tiles}/planet` }, relief: dem(), terrain: dem(),
    picture: { type: "image", url: "/static/blank.png", coordinates: [[-0.01, 0.01], [0.01, 0.01], [0.01, -0.01], [-0.01, -0.01]] },
    shade: EMPTY, lines: EMPTY, rails: EMPTY, trains: EMPTY, rings: EMPTY, marks: EMPTY, chosen: EMPTY,
  },
  layers: [
    { id: "ground", type: "background", paint: { "background-color": NONE } },
    { id: "wood", type: "fill", source: "osm", "source-layer": "landcover", filter: ["==", ["get", "class"], "wood"], paint: { "fill-color": NONE, "fill-opacity": 0.75 } },
    { id: "town", type: "fill", source: "osm", "source-layer": "landuse", filter: ["in", ["get", "class"], ["literal", ["residential", "suburb", "industrial", "commercial"]]], paint: { "fill-color": NONE } },
    { id: "hills", type: "hillshade", source: "relief", paint: { "hillshade-illumination-direction": 320 } },
    { id: "water", type: "fill", source: "osm", "source-layer": "water", paint: { "fill-color": NONE } },
    { id: "river", type: "line", source: "osm", "source-layer": "waterway", minzoom: 7, filter: ["==", ["get", "class"], "river"], layout: { "line-cap": "round" }, paint: { "line-color": NONE } },
    { id: "picture", type: "raster", source: "picture", paint: { "raster-opacity": 0, "raster-fade-duration": 0 } },
    { id: "shade", type: "fill", source: "shade", paint: { "fill-color": ["get", "color"], "fill-opacity": 0.3 } },
    { id: "border", type: "line", source: "osm", "source-layer": "boundary", filter: ["all", ["==", ["get", "admin_level"], 2], ["!=", ["get", "maritime"], 1]], paint: { "line-color": NONE, "line-width": 1.2 } },
    line("street", ["minor"], NEAR.street, 0.7), line("minor", ["secondary", "tertiary"], 10, 1.1), line("main", ["trunk", "primary"], 8, 1.8), line("motor", ["motorway"], 5, 3), line("rail", ["rail"], 8, 1.7),
    // As on paper maps: a light line cut by dark ties. Shown only where trains run on it.
    { id: "rails-edge", type: "line", source: "rails", layout: { visibility: "none", "line-cap": "round" }, paint: { "line-color": "#0B1220", "line-width": ["interpolate", ["linear"], ["zoom"], 6, 2.6, 12, 7], "line-opacity": 0.7 } },
    { id: "rails", type: "line", source: "rails", layout: { visibility: "none" }, paint: { "line-color": "#C9D8EA", "line-width": ["interpolate", ["linear"], ["zoom"], 6, 1.4, 12, 4.2] } },
    { id: "rails-ties", type: "line", source: "rails", minzoom: 7, layout: { visibility: "none" }, paint: { "line-color": "#33465F", "line-width": ["interpolate", ["linear"], ["zoom"], 6, 0.8, 12, 2.6], "line-dasharray": [3, 3] } },
    { id: "lines", type: "line", source: "lines", layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": ["get", "color"], "line-width": ["interpolate", ["linear"], ["zoom"], 5, 1.5, 12, 5], "line-opacity": 0.85 } },
    { id: "rings", type: "line", source: "rings", paint: { "line-color": "#7FE0B0", "line-width": 1.4, "line-opacity": 0.5 } },
    ...trainLayers("train", "trains"),
    { id: "road-names", type: "symbol", source: "osm", "source-layer": "transportation_name", minzoom: 11.5, filter: ["in", ["get", "class"], ["literal", ["motorway", "trunk", "primary", "secondary", "tertiary", "minor"]]],
      layout: { "symbol-placement": "line", "symbol-spacing": 380, "text-field": ["step", ["zoom"], ["coalesce", ["get", "ref"], ""], 13.5, ["coalesce", NAME, ["get", "ref"], ""]], "text-font": ["Noto Sans Regular"], "text-size": 12, "text-padding": 12 }, paint: { "text-color": NONE, "text-halo-width": 1.6 } },
    place("towns", ["town"], 8.4, 13, "Noto Sans Regular"), place("cities", ["city"], 4.5, ["interpolate", ["linear"], ["zoom"], 5, 12, 10, 17], "Noto Sans Bold"),
    { id: "chosen", type: "circle", source: "chosen", paint: { "circle-radius": 22, "circle-color": "#FFFFFF", "circle-opacity": 0.16, "circle-stroke-color": "#FFFFFF", "circle-stroke-width": 2.5 } },
    { id: "ring-names", type: "symbol", source: "rings", filter: ["has", "label"], layout: { "text-field": ["get", "label"], "text-font": ["Noto Sans Regular"], "text-size": 13, "text-offset": [0, -0.7], "text-allow-overlap": true }, paint: { "text-color": "#A9EBCB", "text-halo-color": "#0B1220", "text-halo-width": 1.6 } },
    symbols("marks", false), symbols("moving", true),
    { id: "labels", type: "symbol", source: "marks", filter: ["all", ["!=", ["get", "label"], ""], ["==", ["get", "id"], "home"]], layout: { "text-field": ["get", "label"], "text-font": ["Noto Sans Bold"], "text-size": 14, "text-anchor": "left", "text-offset": [1.1, 0], "text-max-width": 12, "text-allow-overlap": true },
      paint: { "text-color": "#FFFFFF", "text-halo-color": "#0B1220", "text-halo-width": 2 } },
  ],
});
const OWN = new Map();
// The towns that a mark already names are not written twice.
export function leaveOut(map, names) {
  for (const id of ["towns", "cities"]) { const own = OWN.get(id) || OWN.set(id, map.getFilter(id)).get(id); map.setFilter(id, names.length ? ["all", own, ["!", ["in", NAME, ["literal", names]]]] : own); }
}

const only = (themes, id) => (themes.includes(id) ? "visible" : "none");
export function look(map, day, theme) {
  const c = LIGHT[day === "plain" ? "plain" : day ? "day" : "night"], roads = theme === "travel", wet = theme === "water";
  const set = (layer, props) => Object.entries(props).forEach(([k, v]) => map.setPaintProperty(layer, k, v)), show = (layer, themes) => map.setLayoutProperty(layer, "visibility", only(themes, theme));
  set("ground", { "background-color": c.land }); set("wood", { "fill-color": c.wood }); set("water", { "fill-color": wet ? (day ? "#2F6F9C" : "#235F8C") : c.water }); set("border", { "line-color": c.border });
  // Warm lights on the cover, where they are the picture; elsewhere a quiet grey, or they look like data.
  set("town", theme === "cover" ? { "fill-color": c.town, "fill-opacity": c.townFill } : { "fill-color": c.ground, "fill-opacity": ["interpolate", ["linear"], ["zoom"], 6, 0, 8, 0.34, 11, 0.42] });
  set("hills", { "hillshade-shadow-color": c.shadow, "hillshade-highlight-color": c.shine, "hillshade-accent-color": c.accent, "hillshade-exaggeration": c.relief });
  set("river", { "line-color": wet ? "#4BA3DF" : c.river, "line-width": ["interpolate", ["linear"], ["zoom"], 7, wet ? 1.6 : 0.8, 12, wet ? 6 : 3] });
  set("motor", { "line-color": roads ? "#E8A33D" : c.motor }); set("main", { "line-color": roads ? (day ? "#A9B8C6" : "#7C90AE") : c.main }); set("minor", { "line-color": ["interpolate", ["linear"], ["zoom"], 10.5, c.minor, 12.5, c.main] }); set("rail", { "line-color": roads ? "#B9D0EC" : c.rail });
  // From afar only where they matter; from near everywhere.
  const early = { minor: ["travel", "radar", "desk"], main: ["travel", "cover", "radar", "desk"], rail: ["travel", "cover", "water", "radar", "desk"], motor: ["travel", "cover", "water", "sky", "land", "sea", "radar", "desk"] };
  for (const [id, themes] of Object.entries(early)) map.setLayerZoomRange(id, (themes.includes(theme) ? FAR : NEAR)[id], 24);
  set("street", { "line-color": c.street }); set("road-names", { "text-color": c.dim, "text-halo-color": c.halo });
  show("towns", ["travel", "water", "sky", "land", "cover", "radar", "desk"]);
  set("towns", { "text-color": c.dim, "text-halo-color": c.halo }); set("cities", { "text-color": c.text, "text-halo-color": c.halo });
  map.setSky({ "sky-color": c.sky, "horizon-color": c.horizon, "fog-color": c.fog, "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.7, "fog-ground-blend": 0.6 });
}
