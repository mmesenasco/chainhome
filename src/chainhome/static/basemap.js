// A quiet dark basemap on OpenFreeMap tiles (OpenMapTiles schema, OpenStreetMap data).
// The bundled borders stay visible when the tiles cannot be loaded: a network outage is
// exactly when this page must still make sense.
const REGULAR = ["Noto Sans Regular"];
const NAME = ["coalesce", ["get", "name:latin"], ["get", "name"]];
const ENGLISH = ["coalesce", ["get", "name:en"], ["get", "name:latin"], ["get", "name"]];
const HALO = { "text-halo-color": "#101316", "text-halo-width": 1.4 };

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
  paint: { "text-color": color, ...HALO },
});

export function basemap(tiles) {
  return {
    version: 8,
    glyphs: `${tiles}/fonts/{fontstack}/{range}.pbf`,
    sources: {
      osm: { type: "vector", url: `${tiles}/planet` },
      borders: { type: "geojson", data: "/static/countries.json" },
    },
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#1b2026" } },
      { id: "wood", type: "fill", source: "osm", "source-layer": "landcover",
        filter: ["==", ["get", "class"], "wood"], paint: { "fill-color": "#1e2527" } },
      { id: "water", type: "fill", source: "osm", "source-layer": "water",
        paint: { "fill-color": "#0d1418" } },
      { id: "waterway", type: "line", source: "osm", "source-layer": "waterway", minzoom: 8,
        paint: { "line-color": "#24485a", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 0.6, 14, 2] } },
      road("roads-minor", ["secondary", "tertiary", "minor"], 11, "#2f363e", 2),
      road("roads-main", ["trunk", "primary"], 8, "#363e47", 3),
      road("motorways", ["motorway"], 6, "#444e59", 4),
      road("railways", ["rail"], 9, "#3b3a45", 1.2),
      { id: "borders", type: "line", source: "borders",
        paint: { "line-color": "#4a545f", "line-width": 0.7 },
        maxzoom: 6 },
      { id: "admin", type: "line", source: "osm", "source-layer": "boundary", minzoom: 6,
        filter: ["all", ["<=", ["get", "admin_level"], 4], ["!=", ["get", "maritime"], 1]],
        paint: { "line-color": "#4a545f",
          "line-width": ["case", ["==", ["get", "admin_level"], 2], 1.1, 0.5] } },
      place("villages", ["village", "suburb"], 11, 15, 11, "#98a1ab"),
      place("towns", ["town"], 8, 15, 12, "#aab2bb"),
      place("cities", ["city"], 5, 14, 13, "#c0c7ce"),
      place("countries", ["country"], 3, 6, 12, "#98a1ab", ["<=", ["coalesce", ["get", "rank"], 9], 5], ENGLISH),
    ],
  };
}
