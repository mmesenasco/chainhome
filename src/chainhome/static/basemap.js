// A quiet dark basemap on OpenFreeMap tiles (OpenMapTiles schema, OpenStreetMap data).
// The bundled borders stay visible when the tiles cannot be loaded: a network outage is
// exactly when this page must still make sense.
import { HEIGHTS, LIGHT } from "./relief.js";
import { NIGHT } from "./symbols.js";
const REGULAR = ["Noto Sans Regular"];
const LANG = `name:${(navigator.language || "en").slice(0, 2)}`;
const NAME = ["coalesce", ["get", LANG], ["get", "name:latin"], ["get", "name"]];
const ENGLISH = ["coalesce", ["get", LANG], ["get", "name:en"], ["get", "name:latin"], ["get", "name"]];
const HALO = { "text-halo-width": 1.4 };

const road = (id, classes, minzoom, color, width) => ({
  id, type: "line", source: "osm", "source-layer": "transportation", minzoom,
  filter: ["in", ["get", "class"], ["literal", classes]],
  paint: { "line-color": color, "line-width": ["interpolate", ["linear"], ["zoom"], minzoom, 0.5, 14, width] },
});

const place = (id, classes, minzoom, maxzoom, size, color, filter = true, name = NAME) => ({
  id, type: "symbol", source: "osm", "source-layer": "place", minzoom, maxzoom,
  filter: ["all", ["in", ["get", "class"], ["literal", classes]], filter],
  layout: { "text-field": name, "text-font": REGULAR, "text-size": size, "text-max-width": 8,
    "symbol-sort-key": ["coalesce", ["get", "rank"], 99] },
  paint: { "text-color": color, "text-halo-color": NIGHT, ...HALO },
});

// The colours of the guided view, by day and by night.
export function light(map, day) {
  const c = LIGHT[day ? "day" : "night"];
  const colours = {
    background: { "background-color": c.land }, wood: { "fill-color": c.wood }, water: { "fill-color": c.water },
    town: { "fill-color": c.town, "fill-opacity": c.townFill * 0.4 }, waterway: { "line-color": c.river },
    hills: { "hillshade-shadow-color": c.shadow, "hillshade-highlight-color": c.shine, "hillshade-accent-color": c.accent },
    "roads-minor": { "line-color": c.minor }, "roads-main": { "line-color": c.main }, motorways: { "line-color": c.motor },
    railways: { "line-color": c.rail }, borders: { "line-color": c.border }, admin: { "line-color": c.border },
    villages: { "text-color": c.dim }, towns: { "text-color": c.dim }, cities: { "text-color": c.text }, countries: { "text-color": c.dim },
  };
  for (const [layer, all] of Object.entries(colours)) {
    if (layer in { villages: 1, towns: 1, cities: 1, countries: 1 }) all["text-halo-color"] = c.halo;
    for (const [property, value] of Object.entries(all)) map.setPaintProperty(layer, property, value);
  }
}

export function basemap(tiles, day) {
  const C = LIGHT[day ? "day" : "night"];
  return {
    version: 8,
    glyphs: `${tiles}/fonts/{fontstack}/{range}.pbf`,
    sources: {
      osm: { type: "vector", url: `${tiles}/planet` },
      relief: { type: "raster-dem", encoding: "terrarium", tileSize: 256, maxzoom: 12, tiles: [HEIGHTS] },
      borders: { type: "geojson", data: "/static/countries.json" },
    },
    layers: [
      { id: "background", type: "background", paint: { "background-color": C.land } },
      { id: "wood", type: "fill", source: "osm", "source-layer": "landcover",
        filter: ["==", ["get", "class"], "wood"], paint: { "fill-color": C.wood } },
      { id: "town", type: "fill", source: "osm", "source-layer": "landuse", minzoom: 7,
        filter: ["in", ["get", "class"], ["literal", ["residential", "suburb", "industrial", "commercial"]]],
        paint: { "fill-color": C.town, "fill-opacity": C.townFill * 0.4 } },
      { id: "hills", type: "hillshade", source: "relief", minzoom: 5,
        paint: { "hillshade-illumination-direction": 320, "hillshade-shadow-color": C.shadow,
          "hillshade-highlight-color": C.shine, "hillshade-accent-color": C.accent, "hillshade-exaggeration": 0.45 } },
      { id: "water", type: "fill", source: "osm", "source-layer": "water",
        paint: { "fill-color": C.water } },
      { id: "waterway", type: "line", source: "osm", "source-layer": "waterway", minzoom: 8,
        paint: { "line-color": C.river, "line-width": ["interpolate", ["linear"], ["zoom"], 8, 0.6, 14, 2] } },
      road("roads-minor", ["secondary", "tertiary", "minor"], 11, C.minor, 2),
      road("roads-main", ["trunk", "primary"], 8, C.main, 2.6),
      road("motorways", ["motorway"], 6, C.motor, 3.6),
      road("railways", ["rail"], 8, C.rail, 1.6),
      { id: "borders", type: "line", source: "borders",
        paint: { "line-color": C.border, "line-width": 0.7 },
        maxzoom: 6 },
      { id: "admin", type: "line", source: "osm", "source-layer": "boundary", minzoom: 6,
        filter: ["all", ["<=", ["get", "admin_level"], 4], ["!=", ["get", "maritime"], 1]],
        paint: { "line-color": C.border,
          "line-width": ["case", ["==", ["get", "admin_level"], 2], 1.1, 0.5] } },
      place("villages", ["village", "suburb"], 11, 15, 11, C.dim),
      place("towns", ["town"], 8, 15, 12, C.dim),
      place("cities", ["city"], 5, 14, 13, C.text),
      place("countries", ["country"], 3, 6, 12, C.dim, ["<=", ["coalesce", ["get", "rank"], 9], 5], ENGLISH),
    ],
  };
}
