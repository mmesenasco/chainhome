import { play } from "./live.js";
import * as maplibregl from "./vendor/maplibre-gl.mjs";
import { speak } from "./situations.js";
import { basemap } from "./basemap.js";
import { AMBER, BLUE, CLEAN, GREY, cheapest, crossings, hourBars, hourly, lineChart, sourceBars } from "./chart.js";
import { compass, windBox, windOn } from "./wind.js";
import { inItalian } from "./italian.js";
import { background } from "./under.js";
import { changesList } from "./changes.js";
import { eyes } from "./eyes.js";
import { nav } from "./nav.js";
import { SHOWN, things } from "./facts.js";
import { NIGHT, TONES, drawing, lateTone, picture, trainAt, trainFeatures, trainLayers } from "./symbols.js";

const IT = (navigator.language || "en").toLowerCase().startsWith("it");
if (IT) inItalian(document.body);
const $ = (id) => document.getElementById(id);
const EMPTY = { type: "FeatureCollection", features: [] };
const REFRESH = 60_000;
const LIVE = 30 * 60; // a position older than this is a trail, not a present aircraft
const WINDOWS = { "1 h": 1, "6 h": 6, "24 h": 24, "7 d": 168 };
const RINGS = [50, 150, 300]; // km
const SEVERITY = [TONES.quiet, TONES.mid, "#FF9F5C", TONES.bad, TONES.bad];
const ROLES = { recon: "#4cc9ba", awacs: "#4cc9ba", tanker: "#b79cff", combat: "#ff9fb2", government: "#dcc078",
  police: "#7ab8ff", rescue: "#7ab8ff", helicopter: "#b7d9f7", transport: "#d5dade", trainer: "#8f99a4", other: "#8f99a4" };
const ROLE_NAMES = { recon: "reconnaissance or patrol", awacs: "airborne early warning", tanker: "tanker", combat: "combat",
  government: "government or head of state", police: "police or coast guard", rescue: "rescue or firefighting", helicopter: "helicopter, often an air ambulance",
  transport: "transport", trainer: "training", other: "not known" };
const SHIPS = { // why a ship is shown: colour, name, explanation
  listed: ["#ff6fae", "On a sanctions or shadow fleet list"], military: ["#5b9dff", "Military"],
  authority: ["#7fd6ff", "Coast guard or rescue"], works: ["#c9a26b", "Dredging or underwater works"],
  slow: ["#f0b232", "Barely moving, away from ports"], traffic: ["#77828d", "Other traffic"] };
const MESH = "#7fd1ff", RIVER = ["#74C2F0", TONES.mid, TONES.bad, TONES.bad], RIVER_BARE = TONES.quiet;

// ---- layers the reader can switch ----
const shape = (inner) => `<svg viewBox="0 0 16 16" aria-hidden="true">${inner}</svg>`;
const plane = (c) => drawing("plane", c);
const dot = (c, r = 5) => shape(`<circle cx="8" cy="8" r="${r}" fill="${c}"/>`);
const ring = (c) => shape(`<circle cx="8" cy="8" r="5" fill="none" stroke="${c}" stroke-width="2"/>`);
const ship = (c) => drawing("ship", c);
const square = (c) => shape(`<rect x="3" y="3" width="10" height="10" fill="${c}"/>`);
const FLASH = ["#fff6a8", "#ffb13c", "#b5552e"], BOLT = drawing("bolt", FLASH[0]);
const ROAD = { accident: "#FF9F5C", closed: TONES.bad, hazard: "#C9A7FF", queue: TONES.mid, works: TONES.quiet, other: "#C8B79A" };
const FLOW = [TONES.bad, TONES.mid, TONES.ok, TONES.quiet];
const roadColour = (p) => (p.closed && p.what !== "cleared" ? ROAD.closed : ROAD[p.what] || ROAD.other);
const LENS = ["#9FD8CF", "#B7ADFF"], CAMERA = drawing("camera", LENS[0]), WEBCAM = drawing("camera", LENS[1]);
const RAIL = { stopped: TONES.bad, slowed: TONES.mid };
const CONVOY = shape(`<path d="M1.500 9.500C5 9.500 8 7 14 5.500" stroke="${TONES.ok}" stroke-width="4" fill="none" stroke-dasharray="3.600 .7"/>`);
const LATE = [TONES.ok, TONES.mid, TONES.bad];
const HEAT = { fresh: "#FF9F5C", familiar: TONES.quiet }, ALERT = TONES.bad, AIRSPACE = "#d58cff";
const EXTRA = { sigmet: "#c9a7ff", navarea: "#ff9f6b", travel: "#ff7a8a", telecom: "#7fd6ff", overhead: "#b9c2cf", power_cut: "#ffd84d", meteoalarm: "#ff9a3d", disaster: "#ff5d73", seveso: "#c6ff6b", electricity: "#ffe07a", plant: "#ff9f6b", smoke: "#c3b8ae", storm: "#ffb13d", thermometer: "#7fd6ea", fuel: "#7fe0c3", air_station: "#6fdca4", wind_station: "#9fd8ff", charging: "#ffd84d", jam: "#ff8a5c" };
const WET = ["#77828d", "#74c2f0", "#4f7dff", SEVERITY[2]]; // dry, rain, much rain, over a threshold
const MARINE = { cable: "#5f7fa8", surveyed: "#8fd0ff", landing: "#8fd0ff", pipeline: "#c98f5a", platform: "#e0b080", wind: "#7fc7a0", military: "#d06a7c", nuclear: "#d8e06a" };
// A line of a legend is also a filter: name, colour, and the test that finds its marks on the map.
const has = (key, ...values) => ["in", ["coalesce", ["get", key], "?"], ["literal", values]];
const band = (key, from, to) => ["all", ["has", key], [">=", ["get", key], from], ["<", ["get", key], to]];
const LAYERS = [
  { id: "radar", label: "Weather radar", about: "Rain seen by the two Arpa Piemonte radars, every 5 minutes. Colours are dBZ: above 40 heavy rain, above 55 probably hail. Darker map: out of their reach.", icon: square("#348ecf"), map: ["radar", "radar-reach", "blind"] },
  { id: "roads", label: "Road incidents", about: "CCISS bulletins of the last three hours. A street is shown in the middle of its town.", icon: drawing("sign", ROAD.accident), map: ["roads"], kind: (k) => k === "road",
    legend: [["accident", ROAD.accident, has("mark", "accident")], ["closed", ROAD.closed, has("mark", "closed")], ["flood, fire, landslide", ROAD.hazard, has("mark", "hazard")], ["queue", ROAD.queue, has("mark", "queue")], ["works", ROAD.works, has("mark", "works")], ["other", ROAD.other, has("mark", "other")]] },
  { id: "rail", label: "Railway lines", about: "RFI notices on stopped or slowed lines. A notice may name only the line: then the mark is halfway.", icon: drawing("train", RAIL.slowed), map: ["rail", "rail-line"], kind: (k) => k === "rail",
    legend: [["stopped", RAIL.stopped, has("mark", "stopped")], ["slowed", RAIL.slowed, has("mark", "slowed")]] },
  { id: "running", label: "Moving trains, estimated", about: "Passenger trains, white at the front, placed by the clock between two stops, from the boards of RFI and the delay they give. Not a measured position: a train held on the line seems to move until the next reading.", icon: CONVOY, map: ["running", "running-edge", "running-cars", "running-nose"],
    legend: [["on time", LATE[0], has("state", 0)], ["5 minutes late", LATE[1], has("state", 1)], ["30 minutes", LATE[2], has("state", 2)]] },
  { id: "trains", label: "Station boards", about: "Next departures at the stations you follow. RFI gives delays in steps of five minutes.", icon: ring(LATE[0]), map: ["trains"], kind: (k) => k === "train_delays",
    legend: [["on time", LATE[0], has("state", 0)], ["15 minutes late", LATE[1], has("state", 1)], ["30 minutes or cancelled", LATE[2], has("state", 2)]] },
  { id: "strikes", label: "Transport strikes", about: "National ones, and those of Piemonte, Liguria, Lombardia and Emilia-Romagna, from the ministry. They are in the Events tab, not on the map.", icon: ring("#c8b79a"), kind: (k) => k === "strike" },
  { id: "flow", label: "Traffic speed, Piemonte", about: "Measured on the road by 5T, compared with the usual speed of each point.", icon: dot(FLOW[2], 3), map: ["flow", "flow-labels"],
    legend: [["usual", FLOW[2], band("ratio", 0.8, 99)], ["slower", FLOW[1], band("ratio", 0.6, 0.8)], ["very slow", FLOW[0], band("ratio", -1, 0.6)], ["still learning", FLOW[3], ["!", ["has", "ratio"]]]] },
  { id: "cameras", label: "Road cameras", about: "Cameras that Autostrade per l'Italia publishes, and those you added. They open from the operator's own site; nothing is recorded.", icon: CAMERA, map: ["cameras"] },
  { id: "webcams", label: "Weather and town webcams", about: "Webcams of weather, rivers, ports, mountains and towns within 500 km, provided by windy.com.", icon: WEBCAM, map: ["webcams"] },
  { id: "lightning", label: "Lightning, last hour", about: "Seen by the Meteosat satellite, within several kilometres.", icon: BOLT, map: ["lightning"], kind: (k) => k === "lightning",
    legend: [["last 10 minutes", FLASH[0], band("age", -9999, 600)], ["last half hour", FLASH[1], band("age", 600, 1800)], ["older", FLASH[2], band("age", 1800, 1e6)]] },
  { id: "storm", label: "Storms and where they go", about: "Outline, direction and speed of each storm cloud, from Meteosat every 15 minutes. A dot marks those with lightning.", icon: square(EXTRA.storm), map: ["x-storm", "x-storm-dot"], kind: (k) => k === "storm_coming" },
  { id: "fog", label: "Fog and low clouds", about: "Drawn by Meteosat, judged by airports and road notices. Yellow: fog on the ground. Grey: low clouds with clear air below, or not known. Nothing is seen under high clouds.", icon: square("#ffd678"), map: ["fog"] },
  { id: "clouds", label: "High clouds", about: "Infrared picture from Meteosat. Low clouds and fog do not show.", icon: square("#cfd6de"), map: [] },
  { id: "aircraft", label: "Military and rescue", about: "Military over Europe; state, rescue and police within 460 km of home.", icon: plane("#d5dade"), map: ["trails", "aircraft"],
    legend: [["surveillance", "#4cc9ba", has("role", "recon", "awacs")], ["tanker", "#b79cff", has("role", "tanker")], ["combat", "#ff9fb2", has("role", "combat")], ["transport", "#d5dade", has("role", "transport")],
      ["government", "#dcc078", has("role", "government")], ["police, rescue", "#7ab8ff", has("role", "police", "rescue")], ["maybe air ambulance", "#b7d9f7", has("role", "helicopter")], ["other", "#8f99a4", has("role", "trainer", "other")]] },
  { id: "ships", label: "Ships of interest", about: "Sanctioned, military, rescue, works at sea, or drifting far from port.", icon: ship("#d5dade"), map: ["ships"],
    legend: [["listed", SHIPS.listed[0], has("why", "listed")], ["military", SHIPS.military[0], has("why", "military")], ["coast guard, rescue", SHIPS.authority[0], has("why", "authority")],
      ["underwater works", SHIPS.works[0], has("why", "works")], ["drifting", SHIPS.slow[0], has("why", "slow")]] },
  { id: "traffic", label: "Other ships", about: "Every other ship that reports its position.", icon: dot(SHIPS.traffic[0], 3), map: ["traffic"] },
  { id: "gnss", label: "Poor GNSS quality", about: "Squares where several aircraft had poor satellite navigation: can be jamming.", icon: square("#b0444a"), map: ["gnss"] },
  { id: "quake", label: "Earthquakes", about: "INGV: any size within 150 km, magnitude 2 or more in Italy. EMSC: 3.5 or more in the rest of Europe. Also shakes felt by the nearest seismograph, whatever made them.", icon: dot(TONES.quiet), kind: (k) => !OTHER_KINDS.has(k) },
  { id: "alert", label: "Civil Protection alerts", about: "Weather and flood alert of each zone, today and tomorrow. Colour is the level.", icon: dot(SEVERITY[1]), kind: (k) => k === "weather_alert" || k === "heavy_rain" },
  { id: "fires", label: "Fires and heat, last day", about: "Hot spots seen by two NASA satellites, a few times a day, about 3 hours late; large fires also by Meteosat, every ten minutes.", icon: drawing("flame", HEAT.fresh), map: ["fires"], kind: (k) => k === "heat",
    legend: [["new", HEAT.fresh, ["!", ["to-boolean", ["get", "familiar"]]]], ["familiar, such as a steelworks", HEAT.familiar, ["to-boolean", ["get", "familiar"]]]] },
  { id: "sirens", label: "Air alerts in Ukraine", about: "Stronger red: whole region. Faint: part of it, or on alert for more than a month.", icon: square(ALERT), map: ["sirens", "sirens-edge"], kind: (k) => k === "air_alert" },
  { id: "airspace", label: "Airspace warnings", about: "EASA bulletins on where it is dangerous to fly.", icon: ring(AIRSPACE), map: ["airspace"], kind: (k) => k === "airspace_warning" },
  { id: "outage", label: "Internet outages", about: "By country, from IODA. Strong while it lasts, faint afterwards.", icon: square(TONES.quiet), map: ["outages"], kind: (k) => k === "internet_outage" },
  { id: "line", label: "Our line and the operators", about: "Answer time of the line of this house, measured every minute, and operators or provinces where fewer networks answer than the day before.", icon: ring("#a8d86e"), kind: (k) => k === "line_down" || k === "network_drop" || k === "route_anomaly" },
  { id: "probes", label: "Internet probes", about: "RIPE Atlas: small measuring devices within 300 km, placed roughly. Many going off together mean a fault of the area or of an operator.", icon: dot("#a8d86e"), map: ["probes", "hubs"],
    legend: [["on", "#6FDCA4", has("state", 0)], ["off for less than half an hour", SEVERITY[3], has("state", 2)], ["off for longer", "#77828d", has("state", 1)], ["province or exchange", "#e8edf2", has("state", 3)]] },
  { id: "online", label: "Online services", about: "Faults that Google, Apple, Cloudflare and others report on their own pages, often late.", icon: ring(SEVERITY[2]), kind: (k) => k === "service_down" },
  { id: "cyber", label: "Security warnings", about: "From CSIRT Italia. Yellow: already used in attacks.", icon: dot(TONES.quiet, 3), kind: (k) => k === "cyber_alert" },
  { id: "sigmet", label: "Dangerous weather for aircraft", about: "SIGMET: storms, turbulence, icing, mountain waves and volcanic ash over Europe.", icon: square(EXTRA.sigmet), map: ["x-sigmet", "x-sigmet-dot"] },
  { id: "navarea", label: "Warnings to ships", about: "NAVAREA III, Mediterranean and Black Sea: exercises, cable works, platforms, dangers. Not for navigation.", icon: square(EXTRA.navarea), map: ["x-navarea", "x-navarea-dot"] },
  { id: "travel", label: "Travel warnings", about: "Countries, or parts of them, that the British government tells people not to visit.", icon: ring(EXTRA.travel), map: ["x-travel", "x-travel-dot"] },
  { id: "overhead", label: "Airliners overhead", about: "FlyItalyADSB, with your own key: flights of companies within 60 km, with the route they usually fly. Nothing is kept.", icon: dot(EXTRA.overhead), map: ["x-overhead", "x-overhead-dot"] },
  { id: "telecom", label: "Data centres and masts", about: "OpenStreetMap: data centres within 250 km, masts and telephone exchanges within 40 km. Many masts are missing.", icon: dot(EXTRA.telecom), map: ["x-telecom", "x-telecom-dot"] },
  { id: "power_cut", label: "Power cuts", about: "e-distribuzione, every half hour: faults and planned works, added up by town. Most of Italy, not all: some cities have another distributor.", icon: dot(EXTRA.power_cut), map: ["x-power_cut", "x-power_cut-dot"], kind: (k) => k === "power_cut" },
  { id: "meteoalarm", label: "Weather warnings of Europe", about: "MeteoAlarm: countries with an orange or red warning today.", icon: dot(EXTRA.meteoalarm), map: ["x-meteoalarm", "x-meteoalarm-dot"] },
  { id: "disaster", label: "Large emergencies", about: "Orange and red alerts of GDACS, and maps asked of Copernicus in the last two weeks.", icon: dot(EXTRA.disaster), map: ["x-disaster", "x-disaster-dot"], kind: (k) => k === "disaster" },
  { id: "seveso", label: "Plants with dangerous substances", about: "Seveso directive, from the ISPRA inventory. A full dot is the plant itself. A ring is a town, or a part of it, with plants somewhere inside: their place is not known.", icon: dot(EXTRA.seveso), map: ["x-seveso", "x-seveso-dot"] },
  { id: "circling", label: "Circling or on duty", about: "Aircraft that stay over one area, and rescue or police flights within 50 km.", icon: ring(SEVERITY[1]), kind: (k) => k === "aircraft_circling" || k === "aircraft_nearby" },
  { id: "emergency", label: "Aircraft emergencies", about: "Aircraft that declare an emergency by radio code.", icon: ring(SEVERITY[2]), kind: (k) => k === "aircraft_emergency" },
  { id: "grid", label: "European power grid", about: "Its frequency, the same in the whole of continental Europe, measured in Germany or, when that source is away, in Hungary. Normal is within 0.05 Hz of 50; a jump of 0.2 means that a large part of supply or demand has gone.", icon: ring("#ffd27a"), kind: (k) => k === "grid_frequency" },
  { id: "electricity", label: "Electricity in Italy", about: "ENTSO-E, with your own free token, one or two hours late: use, sources, price and exchanges with the neighbours. An arrow tells the country, not the path of the cables.", icon: ring(EXTRA.electricity), map: ["x-electricity", "x-electricity-dot"], kind: (k) => k === "power_missing" || k === "power_odd" },
  { id: "plant", label: "Power plants that stand still", about: "ENTSO-E, every half hour: units stopped or reduced, as told by their owners. On the map only the plants that are recognised.", icon: dot(EXTRA.plant), map: ["x-plant", "x-plant-dot"], kind: (k) => k === "plant_down" },
  { id: "jam", label: "Queues and incidents, TomTom", about: "With your own free key, while this layer is on: queues with the minutes they cost, accidents, closed roads. © TomTom.", icon: dot(EXTRA.jam), map: ["x-jam", "x-jam-dot"] },
  { id: "charging", label: "Charging points", about: "Open Charge Map, an open list written by volunteers, within 40 km. Large: 50 kW or more. Prices are often missing or old, and it does not tell which are free.", icon: dot(EXTRA.charging), map: ["x-charging", "x-charging-dot"] },
  { id: "fuel", label: "Fuel prices", about: "From far, the middle price of petrol in each province, blue where it is lower than in Italy and orange where it is higher. From near, every pump within 25 km and in the province of home. As reported to the Ministry, renewed each morning.", icon: dot(EXTRA.fuel), map: ["x-fuel", "x-fuel-dot", "fuel-price", "fuel-area", "fuel-area-price"], kind: (k) => k === "fuel_jump" },
  { id: "space", label: "Space weather", about: "Solar and geomagnetic storms, from NOAA. They disturb radio and GNSS.", icon: ring(SEVERITY[1]), kind: (k) => k === "space_weather" },
  { id: "news", label: "Violence in the news", about: "Classified by a machine, not verified and often misplaced.", icon: dot("#7c6a6a", 3), kind: (k) => k === "news_violence" },
  { id: "rivers", label: "River levels", about: "Each gauge against its own alert thresholds.", icon: drawing("drop", RIVER[0]), map: ["rivers", "river-labels"],
    legend: [["below", RIVER[0], has("over", 0)], ["attention", RIVER[1], has("over", 1)], ["guard", RIVER[2], has("over", 2)], ["danger", RIVER[3], has("over", 3)], ["no thresholds", RIVER_BARE, ["<", ["coalesce", ["get", "over"], -1], 0]]] },
  { id: "air_station", label: "Air, measured", about: "The colour is the European index. Stations of Lombardy tell the last hour; those of Piedmont, Tortona among them, the day before.", icon: dot(EXTRA.air_station), map: ["x-air_station", "x-air_station-dot"], kind: (k) => k === "air_peak" },
  { id: "wind_station", label: "Wind, measured", about: "Stations of every network, from ItaliaMeteo and OMIRL (Liguria). Kilometres an hour; the arrow goes where the wind goes.", icon: dot(EXTRA.wind_station), map: ["x-wind_station", "x-wind_station-dot"], kind: (k) => k === "strong_wind" },
  { id: "thermometer", label: "Thermometers", about: "Stations of every network, from ItaliaMeteo: degrees, or centimetres of snow where they measure only that. More appear as you come closer.", icon: dot(EXTRA.thermometer), map: ["x-thermometer", "x-thermometer-dot", "thermometer-label"] },
  { id: "smoke", label: "Smoke, where it would go", about: "For each new heat source of the last 12 hours within 150 km: where the forecast wind would carry smoke in the next six hours. Not a measure: something may not be burning.", icon: square(EXTRA.smoke), map: ["x-smoke", "x-smoke-dot"] },
  { id: "slides", label: "Landslide zones", about: "ISPRA, from the plans of the river basins, within 50 km: yellow and orange low and medium hazard, red high, purple very high. Not what is happening now.", icon: square("#e2553c"), map: ["slides"] },
  { id: "flood_seen", label: "Water seen from space", about: "Radar of Sentinel-1, every other day, some hours late. Bright blue: water in the flood zones of the rivers. Grey: in the fields, such as the rice fields from March to June.", icon: square("#28c8ff"), map: ["flood_seen"], kind: (k) => k === "water_seen" },
  { id: "flood", label: "Flood zones", about: "ISPRA, within 50 km: light blue rarely, blue every 100 or 200 years, violet more often. Not what is happening now.", icon: square("#3882f6"), map: ["flood"] },
  { id: "wind", label: "Wind", about: "Ten metres above the ground, from the Italian model ICON-2I, made again every three hours. The grains move with the wind; colours are its strength. Italy and the seas around it.", icon: square("#38bdb2"), map: [] },
  { id: "gauges", label: "Rain in 24 hours", about: "Rain gauges of Arpa Piemonte, about an hour and a half late, against the amounts beyond which the region expects damage.", icon: dot(WET[1]), map: ["gauges", "gauge-labels"],
    legend: [["dry", WET[0], ["<", ["get", "value"], 0.5]], ["rain", WET[1], ["all", [">=", ["get", "value"], 0.5], ["<", ["get", "value"], 30], ["==", ["get", "level"], 0]]], ["over 30 mm", WET[2], ["all", [">=", ["get", "value"], 30], ["==", ["get", "level"], 0]]], ["over a threshold", WET[3], [">", ["get", "level"], 0]]] },
  { id: "weather", label: "Weather in cities", about: "Measured at the nearest airport, or else from a model.", icon: ring("#ffd27a"), map: ["weather"] },
  { id: "air", label: "Air pollution", about: "Calculated by a European model, not measured. Colours follow the European index.", icon: square("#ebd750"), map: ["air"] },
  { id: "cables", label: "Submarine cables", about: "Named cables follow schematic routes.", icon: square(MARINE.cable), map: ["cable", "surveyed", "landing"],
    legend: [["schematic route", MARINE.cable, has("kind", "cable")], ["surveyed route", MARINE.surveyed, has("kind", "surveyed")]] },
  { id: "energy", label: "Pipelines, platforms, wind", about: "From EMODnet. Faint: no longer in use.", icon: square(MARINE.pipeline), map: ["wind", "pipeline", "platform"],
    legend: [["pipeline", MARINE.pipeline, has("kind", "pipeline")], ["platform", MARINE.platform, has("kind", "platform")], ["wind farm", MARINE.wind, has("kind", "wind")]] },
  { id: "ranges", label: "Military areas at sea", about: "Exercise and firing areas. Italy does not publish its own.", icon: square(MARINE.military), map: ["military", "military-edge"] },
  { id: "nuclear", label: "Nuclear power plants", about: "Faint: shut down for good.", icon: dot(MARINE.nuclear), map: ["nuclear"] },
  { id: "mesh", label: "Mesh nodes", about: "Nodes of your own MeshMonitor.", icon: dot(MESH, 3), map: ["mesh"] },
];
// How the panel lists the layers.
const GROUPS = [
  { id: "sky", label: "Sky", layers: ["aircraft", "overhead", "circling", "emergency", "gnss", "airspace", "sigmet"] },
  { id: "sea", label: "Sea", layers: ["ships", "traffic", "navarea", "cables", "energy", "ranges"] },
  { id: "meteo", label: "Weather", layers: ["radar", "lightning", "storm", "fog", "clouds", "weather", "wind", "wind_station", "thermometer", "gauges", "air", "air_station", "meteoalarm"] },
  { id: "roads", label: "Roads and railways", layers: ["roads", "jam", "flow", "rail", "running", "trains", "strikes"] },
  { id: "cameras", label: "Cameras", layers: ["cameras", "webcams"] },
  { id: "hazards", label: "Fires, floods, earthquakes", layers: ["fires", "smoke", "seveso", "rivers", "flood_seen", "flood", "slides", "alert", "quake", "disaster"] },
  { id: "conflict", label: "Conflict", layers: ["sirens", "travel", "news"] },
  { id: "power", label: "Energy", layers: ["electricity", "plant", "power_cut", "grid", "fuel", "charging", "nuclear"] },
  { id: "networks", label: "Networks", layers: ["line", "probes", "telecom", "online", "outage", "cyber", "space", "mesh"] },
];
const SHORT = { radar: "radar", roads: "incidents", rail: "railways", running: "trains", trains: "stations", strikes: "strikes", flow: "traffic speed", cameras: "roads", webcams: "weather and towns", lightning: "lightning", storm: "storms", fog: "fog", clouds: "clouds", aircraft: "military and rescue",
  ships: "of interest", traffic: "other ships", gnss: "GNSS", quake: "earthquakes", alert: "Civil Protection", fires: "fires", sirens: "air alerts", airspace: "airspace", grid: "power grid", outage: "internet", circling: "circling",
  emergency: "emergencies", space: "space weather", news: "news", rivers: "rivers", weather: "cities", wind: "wind", thermometer: "thermometers", smoke: "smoke", gauges: "rain gauges", air: "air pollution", cables: "cables", energy: "pipelines, wind", ranges: "military areas", nuclear: "nuclear", mesh: "mesh", line: "our line", probes: "probes", online: "services", cyber: "security", sigmet: "weather aloft", navarea: "warnings to ships", travel: "travel", telecom: "data centres and masts", overhead: "airliners", power_cut: "power cuts", plant: "power plants", meteoalarm: "warnings in Europe", disaster: "large emergencies", seveso: "dangerous plants", electricity: "electricity", fuel: "fuel", air_station: "air stations", charging: "charging points", jam: "queues", wind_station: "wind stations", slides: "landslide zones", flood: "flood zones", flood_seen: "water seen from space" };
// Presets: which layers, and where to look. What the reader then changes is kept with each preset.
const VIEWS = {
  alert: { label: "Alert", title: "Only what is out of the ordinary: warnings, accidents, faults and readings beyond their limits", place: "home", odd: true,
    on: ["roads", "jam", "rail", "running", "trains", "strikes", "flow", "rivers", "gauges", "wind_station", "air_station", "alert", "lightning", "storm", "flood_seen", "meteoalarm", "disaster", "fires", "smoke", "quake", "power_cut", "grid", "electricity", "fuel", "line", "probes", "online", "outage", "cyber", "space", "emergency", "circling"] },
  transport: { label: "Transport", title: "Aircraft, trains, ships, roads and their cameras", place: "home",
    on: ["aircraft", "overhead", "circling", "emergency", "running", "trains", "rail", "strikes", "roads", "jam", "flow", "cameras", "ships", "traffic"] },
  weather: { label: "Weather", title: "Rain, storms, wind, rivers and warnings", place: "region",
    on: ["radar", "lightning", "storm", "fog", "clouds", "weather", "thermometer", "wind_station", "gauges", "rivers", "alert", "meteoalarm", "sigmet", "webcams"] },
  wind: { label: "Wind", title: "The wind over Italy, now and in the next twelve hours", place: "region",
    on: ["wind", "wind_station", "smoke"] },
  energy: { label: "Energy", title: "Electricity in Italy, power cuts and fuel prices", place: "italy",
    on: ["electricity", "plant", "power_cut", "grid", "fuel", "charging", "nuclear"] },
  networks: { label: "Networks", title: "Internet and electricity, from this house to Europe", place: "region",
    on: ["line", "probes", "online", "outage", "cyber", "cables", "grid", "electricity", "power_cut", "nuclear", "mesh"] },
  military: { label: "Military", title: "Aircraft, ships, jamming and alerts over Europe", place: "europe",
    on: ["aircraft", "circling", "emergency", "gnss", "airspace", "ships", "navarea", "ranges", "sirens"] },
};
// What is out of the ordinary, for the marks of each layer and for the events. The "Alert" view draws nothing else.
const near = (f, reach) => Boolean(f.geometry) && km(home, f.geometry.coordinates) <= reach;
const ODD = {
  rivers: ({ properties: p }) => p.over >= 2, gauges: ({ properties: p }) => p.level > 0, fires: ({ properties: p }) => !p.familiar,
  flow: ({ properties: p }) => p.ratio < 0.6 && p.flow > 0, trains: ({ properties: p }) => p.state === 2,
  storm: ({ properties: p }) => p.home != null && p.flashes > 0, probes: ({ properties: p }) => p.state === 2 || p.level > 0, lightning: (f) => near(f, 150),
  plant: ({ properties: p }) => p.forced && p.gone >= 300, power_cut: ({ properties: p }) => p.fault && p.customers >= 10, meteoalarm: () => true, disaster: () => true,
  air_station: ({ properties: p }) => p.peaks.length > 0 || p.level >= 4, wind_station: ({ properties: p }) => p.strong, smoke: ({ properties: p }) => p.home != null,
  jam: ({ properties: p }) => p.minutes >= 5 || ["accident", "closed", "flood", "hazard"].includes(p.what), electricity: () => strained(), fuel: ({ properties: p }) => Boolean(p.why),
};
const warmth = (t) => (t <= 0 ? "#8fb4ff" : t <= 10 ? "#7fd6ea" : t <= 20 ? "#7bdc9e" : t <= 30 ? "#ffc55c" : "#ff7a66");
const strained = () => state.events.some(({ properties: p }) => (p.kind === "power_missing" || p.measure === "power_import") && now() - p.ts < 6 * 3600);
const ODD_EVENTS = {
  road: ({ properties: p }) => p.closed || ["accident", "hazard", "queue"].includes(p.what), rail: () => true, ground_shake: () => true,
  earthquake: (f) => f.properties.magnitude >= 3 || (f.properties.magnitude >= 2 && near(f, 50)),
  internet_outage: ({ properties: p }) => p.ongoing && (p.country === "IT" || p.severity >= 2), strike: ({ properties: p }) => p.start < now() + 86400,
};
const unusual = (f) => (ODD_EVENTS[f.properties.kind] || (() => f.properties.severity >= 1))(f);
const tagged = (id, features) => (ODD[id] ? features.map((f) => ({ ...f, properties: { ...f.properties, odd: Boolean(ODD[id](f)) } })) : features);
// No past is kept for these: while the clock is moved back they are hidden rather than wrong.
// A thousand stations would cover the map: from afar some are enough, the official ones first.
const FROM_ZOOM = ["<=", ["coalesce", ["get", "z"], 0], ["zoom"]];
function thinned(features) {
  const kept = [], far = (at, apart) => kept.every((k) => km(k, at) >= apart);
  return [...features].sort((a, b) => (a.properties.net === "mnw") - (b.properties.net === "mnw")).map((f) => {
    const at = f.geometry.coordinates, z = far(at, 28) ? 0 : 9; if (!z) kept.push(at);
    return { ...f, properties: { ...f.properties, z } };
  }).map((f) => { const at = f.geometry.coordinates; if (!f.properties.z || !far(at, 11)) return f; kept.push(at); return { ...f, properties: { ...f.properties, z: 8 } }; });
}
const LIVE_ONLY = new Set(["flow", "jam", "running", "trains", "cameras", "webcams", "traffic", "weather", "air", "mesh", "probes", "sigmet", "navarea", "travel", "telecom", "overhead", "power_cut", "meteoalarm", "disaster", "seveso", "gauges", "electricity", "plant", "fuel", "air_station", "wind_station", "thermometer", "smoke", "storm", "flood_seen", "fog", "charging"]);
const OTHER_KINDS = new Set(["weather_alert", "internet_outage", "aircraft_emergency", "aircraft_circling", "aircraft_nearby", "space_weather", "grid_frequency", "power_missing", "power_odd", "plant_down", "fuel_jump", "air_peak", "strong_wind", "news_violence",
  "heat", "air_alert", "airspace_warning", "lightning", "road", "rail", "strike", "train_delays", "line_down", "network_drop", "service_down", "cyber_alert", "route_anomaly", "power_cut", "heavy_rain", "disaster", "storm_coming", "water_seen"]);
// These have a layer of their own: no second mark on the map.
const DRAWN_ELSEWHERE = new Set(["internet_outage", "aircraft_nearby", "heat", "air_alert", "airspace_warning", "lightning", "road", "rail", "strike", "train_delays", "power_cut", "disaster", "power_missing", "plant_down", "fuel_jump", "air_peak", "strong_wind", "storm_coming", "water_seen"]);
// Meteosat looks every ten minutes: what it sees twice and the other satellites have not seen yet is added to theirs.
const hot = async () => {
  const [doc, quick] = await Promise.all([get("/api/now/fires"), get("/api/now/fires_now")]), far = (a, b) => km(a.geometry.coordinates, b.geometry.coordinates);
  return { features: [...doc.features, ...quick.features.filter((q) => !q.properties.familiar && q.properties.scans > 1 && !doc.features.some((f) => far(f, q) < 4))] };
};
const storms = (doc) => ({ features: doc.features.filter((f) => now() - f.properties.ts < 3600).flatMap((f) => {
  const { ring, ...rest } = f.properties, properties = { ...rest, layer: "storm" };
  return [{ type: "Feature", properties: { ...properties, outline: true }, geometry: { type: "Polygon", coordinates: [ring] } }, ...(rest.flashes ? [{ type: "Feature", properties, geometry: f.geometry }] : [])];
}) });
// Plants of which only the town is known: one ring for each town, never a dot in its square.
function plants(doc) {
  const exact = doc.features.filter((f) => f.properties.exact), towns = new Map();
  for (const f of doc.features) if (!f.properties.exact) towns.set(String(f.geometry.coordinates), [...(towns.get(String(f.geometry.coordinates)) || []), f]);
  return { features: [...exact, ...[...towns.values()].map((all) => {
    const p = all[0].properties;
    return { ...all[0], properties: { layer: "seveso", id: p.id, ring: true, many: all.length, town: p.town, name: p.place ? `${p.place}, ${p.town}` : p.town,
      list: all.map((f) => f.properties).map((q) => `${q.name}: ${q.what.toLowerCase()}, ${q.upper ? "upper" : "lower"} tier${q.address ? `, ${q.address}` : ""}`) } };
  })] };
}
const layerOf = (kind) => LAYERS.find((l) => l.kind?.(kind)).id;

// ---- remembered choices ----
const saved = (() => { try { return JSON.parse(localStorage.getItem("chainhome")) || {}; } catch { return {}; } })();
const state = {
  hours: Object.values(WINDOWS).includes(saved.hours) ? saved.hours : 24,
  view: VIEWS[saved.view] ? saved.view : "alert",
  edits: Object.fromEntries(Object.keys(VIEWS).map((v) => [v, new Set(saved.edits?.[v] || [])])), // layers switched by hand in each preset
  muted: new Set(Array.isArray(saved.muted) ? saved.muted : []), // lines of a legend switched off, as "layer/name"
  near: { alert: 150, ...(typeof saved.near === "object" ? saved.near : {}) }, // how far the list of events reaches in each preset, km; 0 is everywhere
  open: new Set(), // layers whose details are unfolded
  off: new Set(),
  folded: new Set(saved.edits && Array.isArray(saved.folded) ? saved.folded : GROUPS.map((g) => g.id)),
  at: null, // the moment on the map; null is the present
  serious: saved.serious === true,
  closed: saved.closed ?? innerWidth <= 700,
  tab: ["events", "changes"].includes(saved.tab) ? saved.tab : "layers",
  air: saved.air || "pm2_5",
  here: saved.here || 50,
  events: [],
  rivers: [],
  fires: [],
  cameras: [],
  planes: [],
};
const preset = (id) => VIEWS[state.view].on.includes(id);
const settle = () => { state.off = new Set(LAYERS.map((l) => l.id).filter((id) => preset(id) === state.edits[state.view].has(id))); };
settle();
// How much of a layer is drawn now: "all", only what is out of the ordinary ("odd"), or nothing.
function shown(id) {
  if (state.off.has(id)) return "";
  if (VIEWS[state.view].odd && !state.edits[state.view].has(id)) return "odd";
  return "all";
}
const save = () => {
  try {
    localStorage.setItem("chainhome", JSON.stringify({
      hours: state.hours, edits: Object.fromEntries(Object.entries(state.edits).map(([v, ids]) => [v, [...ids]])), muted: [...state.muted], near: state.near, view: state.view, folded: [...state.folded], here: state.here, serious: state.serious, closed: state.closed, tab: state.tab, air: state.air }));
  } catch { /* private window: choices last until the page closes */ }
};

// ---- small helpers ----
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const fc = (features) => ({ type: "FeatureCollection", features });
const now = () => Date.now() / 1000;
const pad = (n) => String(n).padStart(2, "0");
const time = (ts) => new Date(ts * 1000).toLocaleString(undefined,
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const ago = (ts) => {
  const m = Math.round((now() - ts) / 60);
  if (m < 1) return "now";
  return m < 60 ? `${m} min ago` : m < 2880 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
};
const km = ([lon1, lat1], [lon2, lat2]) => {
  const r = Math.PI / 180, a = Math.sin((lat2 - lat1) * r / 2) ** 2
    + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin((lon2 - lon1) * r / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(a));
};
const circle = ([lon, lat], radius) => Array.from({ length: 97 }, (_, i) => {
  const r = Math.PI / 180, d = radius / 6371, b = i / 96 * 2 * Math.PI, p = lat * r;
  const q = Math.asin(Math.sin(p) * Math.cos(d) + Math.cos(p) * Math.sin(d) * Math.cos(b));
  const l = lon * r + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(p), Math.cos(d) - Math.sin(p) * Math.sin(q));
  return [l / r, q / r];
});
const get = async (path) => {
  const response = await fetch(path, { signal: AbortSignal.timeout(20_000) });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
};

// ---- popups: every text comes from outside, so only text nodes are used ----
let popup, opened = 0;
const link = ([text, href]) => el("a", { href, textContent: text, target: "_blank", rel: "noopener noreferrer" });
function card(content) {
  const { title, tag, rows = [], notes = [], links = [], photo } = content;
  const box = el("div", {}, el("strong", { textContent: title }));
  if (tag) { const t = el("span", { className: "tag", textContent: tag[1] }); t.style.background = tag[0]; box.append(t); }
  if (photo) {
    box.append(el("img", { src: photo.src, alt: "", referrerPolicy: "no-referrer", onload: reveal }));
    box.append(el("p", {}, link([`© ${photo.by}, planespotters.net`, photo.link])));
  }
  const list = el("dl");
  for (const [k, v] of rows) {
    if (v !== null && v !== undefined && v !== "") list.append(el("dt", { textContent: k }), el("dd", { textContent: v }));
  }
  if (list.children.length) box.append(list);
  if (content.media) box.append(content.media);
  if (content.chart) box.append(content.chart, el("p", { textContent: "Last 24 hours" }));
  for (const note of notes) if (note) box.append(el("p", { textContent: note }));
  const safe = links.filter((l) => l && /^https?:\/\//.test(l[1]));
  if (safe.length) box.append(el("p", { className: "links" }, ...safe.map(link)));
  if (content.around) box.append(whereBox(content.around, content));
  return box;
}
// ---- where a card is: coordinates to copy, the name of the place, other maps ----
const LANGUAGE = (navigator.language || "en").slice(0, 2).toLowerCase();
const names = new Map(); // places already asked for
async function placeName([lon, lat]) {
  const key = `${lat.toFixed(4)},${lon.toFixed(4)}`;
  if (!names.has(key)) names.set(key, get(`/api/place?lat=${lat.toFixed(5)}&lon=${lon.toFixed(5)}&lang=${LANGUAGE}`).then((d) => d.name).catch(() => { names.delete(key); return null; }));
  return names.get(key);
}
function copyText(text) { // the clipboard of the browser works only on https, and this page is often on http
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  const area = el("textarea", { value: text }); document.body.append(area); area.select();
  const done = document.execCommand("copy"); area.remove();
  return done ? Promise.resolve() : Promise.reject(new Error("copy refused"));
}
function whereBox(at, { when = state.at || now(), camera } = {}) {
  const [lon, lat] = at, text = `${lat.toFixed(5)}, ${lon.toFixed(5)}`, day = (ts) => new Date(ts * 1000).toISOString().slice(0, 10);
  const name = el("span", { className: "place" }), copy = el("button", { className: "copy", textContent: "Copy" });
  if (config.geocoder) placeName(at).then((found) => { if (found) { name.textContent = found; requestAnimationFrame(reveal); } });
  copy.onclick = () => copyText(text).then(() => { copy.textContent = "Copied"; }, () => { copy.textContent = "Select it by hand"; });
  const above = el("button", { className: "more", textContent: "See from above" });
  above.onclick = () => { if (!ground.on) ground.choose("clear", { stay: true }); popup?.remove(); map.flyTo({ center: at, zoom: Math.max(map.getZoom(), 14), duration: 900 }); drawSpot(at); };
  const near = camera || state.at ? null : nearestCamera(at), look = near?.f && el("button", { className: "more", textContent: `Nearest camera, ${near.d < 1 ? "less than 1" : Math.round(near.d)} km` });
  if (look) look.onclick = () => openCamera(near.f);
  return el("div", { className: "where" }, name, el("span", { className: "row" }, el("code", { textContent: text }), copy),
    el("p", { className: "links" }, ...[["Google Maps", `https://www.google.com/maps/search/?api=1&query=${lat.toFixed(6)},${lon.toFixed(6)}`],
      ["OpenStreetMap", `https://www.openstreetmap.org/?mlat=${lat.toFixed(6)}&mlon=${lon.toFixed(6)}#map=16/${lat.toFixed(6)}/${lon.toFixed(6)}`],
      ["Sentinel", `https://browser.dataspace.copernicus.eu/?zoom=14&lat=${lat.toFixed(5)}&lng=${lon.toFixed(5)}&datasetId=S2_L2A_CDAS&fromTime=${day(when - 10 * 86400)}T00:00:00.000Z&toTime=${day(when)}T23:59:59.999Z`]].map(link)),
    el("div", { className: "actions" }, above, ...(look ? [look] : []), hereLink(at)));
}
const drawSpot = (at) => map.getSource("here").setData(fc([{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: circle(at, 0.2) } }]));
const hereLink = (at) => {
  const button = el("button", { className: "more", textContent: "What happened around here?" });
  button.onclick = () => openHere(at);
  return button;
};
function show(at, content) {
  popup?.remove();
  opened++;
  if (!content.node && !content.nowhere) content.around = Array.isArray(at) ? at : [at.lng, at.lat];
  const mine = popup = new maplibregl.Popup({ maxWidth: "330px" }).setLngLat(at).setDOMContent(content.node || card(content)).addTo(map);
  if (!map.isMoving()) requestAnimationFrame(reveal);
  mine.on("close", () => { if (popup === mine) { opened++; map.getSource("path").setData(EMPTY); map.getSource("here").setData(EMPTY); } });
}
// Move the map just enough to show the whole card, clear of the panel and of the radar bar.
function reveal() {
  const box = popup?.getElement()?.getBoundingClientRect();
  if (!box) return;
  const bar = $("time-bar"), wide = innerWidth > 700, gap = 10;
  const area = { left: (wide && !state.closed ? 330 : 0) + gap, right: innerWidth - gap, top: 48 + gap,
    bottom: (bar.hidden ? innerHeight : bar.getBoundingClientRect().top) - gap };
  const shift = (low, high, from, to) => (low < from ? low - from : high > to ? Math.min(high - to, low - from) : 0);
  const x = shift(box.left, box.right, area.left, area.right), y = shift(box.top, box.bottom, area.top, area.bottom);
  if (Math.abs(x) + Math.abs(y) > 1) map.panBy([x, y], { duration: 250 });
}
// Details that are fetched only when somebody asks. The first card stays if they do not come.
async function complete(path, fill, failed) {
  const turn = opened;
  try {
    const content = fill(await get(path));
    if (turn !== opened) return;
    popup.setDOMContent(card({ ...content, around: content.nowhere ? null : popup.getLngLat().toArray() }));
    requestAnimationFrame(reveal);
  } catch (error) {
    console.warn(error);
    if (failed && turn === opened) popup.setDOMContent(card({ ...failed(), around: popup.getLngLat().toArray() }));
  }
}
const country = (code) => { try { return code ? new Intl.DisplayNames(["en"], { type: "region" }).of(code) : ""; } catch { return code; } };
const nested = (v) => (typeof v === "string" ? JSON.parse(v) : v); // MapLibre turns objects into text
const upper = (text) => (text ? text[0].toUpperCase() + text.slice(1) : text);
function aircraftCard(p, more = {}) {
  const k = more.known, climb = Number(p.climb) || 0;
  return {
    title: p.flight || p.reg || p.entity, photo: more.photo, tag: [ROLES[p.role] || ROLES.other, upper(ROLE_NAMES[p.role] || p.role)],
    rows: [["Operator", k?.operator || p.owner], ["Aircraft", k?.model || p.model || p.type], ["Registration", p.reg],
      ["Altitude", typeof p.alt === "number" ? `${(Math.round(p.alt * 0.3048 / 10) * 10).toLocaleString()} m${
        climb > 300 ? ", climbing" : climb < -300 ? ", descending" : ""}` : p.alt === "ground" ? "on the ground" : p.alt],
      ["Speed", p.gs ? `${Math.round(p.gs * 1.852)} km/h` : null], ["Squawk", p.squawk], ["Seen", ago(p.ts)]],
    notes: [k || !more.loaded ? "" : "Not in the list of known aircraft: the role is a guess from the type."],
    links: [["Follow on adsb.lol", `https://adsb.lol/?icao=${encodeURIComponent(p.entity)}`],
      ["Photos", `https://www.planespotters.net/hex/${encodeURIComponent(p.entity.toUpperCase())}`],
      k?.link ? ["About it", k.link] : null],
  };
}
function shipCard(p) {
  const [color, label] = SHIPS[p.why], l = p.listing;
  const bound = p.port ? `${p.port.name}, ${country(p.port.country)}` : null;
  return {
    title: p.name || `MMSI ${p.entity}`, tag: [color, label],
    rows: [["Status", l?.status.filter((x) => x !== "detained" && (x !== "of interest" || l.status.length === 1)).map(upper).join(", ")], ["Listed by", l?.lists.join(", ")],
      ["Also named", l?.names.filter((n) => !n.includes("(") && n.toUpperCase() !== (p.name || "").toUpperCase()).slice(0, 3).join(", ")],
      ["Type", upper(p.type_name)], ["Flag", country(p.flag)],
      ["Going to", bound || p.destination], ["Typed as", bound ? p.destination : null], ["Arrival", p.eta ? `${p.eta} UTC, as declared` : null],
      ["Now", [upper(p.status), p.sog != null ? `${p.sog} kn` : ""].filter(Boolean).join(", ")],
      ["Slow since", p.slow_since ? ago(p.slow_since) : null],
      ["Size", p.length ? `${p.length}${p.beam ? ` × ${p.beam}` : ""} m` : null], ["Draught", p.draught ? `${p.draught} m` : null],
      ["Close to", p.near?.map((x) => `${thing(x).toLowerCase()} ${x.name}${x.km ? ` (${x.km} km)` : ""}`).join("; ")],
      ["IMO", p.imo], ["Seen", ago(p.ts)]],
    notes: [l?.status.includes("detained") ? "Held by port inspectors in the past." : "",
      p.why === "listed" ? "Matched by IMO number, which a ship can declare falsely." : ""],
    links: [["MarineTraffic", `https://www.marinetraffic.com/en/ais/details/ships/mmsi:${p.entity}`],
      p.imo ? ["VesselFinder", `https://www.vesselfinder.com/vessels/details/${p.imo}`] : null, l ? ["OpenSanctions", l.url] : null],
  };
}
const THINGS = { cable: "Submarine cable", surveyed: "Submarine cable", landing: "Cable landing", pipeline: "Pipeline", platform: "Offshore platform",
  wind: "Wind farm", military: "Military area", nuclear: "Nuclear power plant" };
const thing = (p) => THINGS[p.kind] || p.kind;
const marineCard = (p, more) => ({ title: p.name, tag: [MARINE[p.kind], thing(p)],
  rows: [["Status", more?.is_planned ? "Planned" : upper(p.status)], ["Carries", p.carries], ["From, to", p.route !== p.name ? p.route : null], ["Used for", p.use], ["Also", p.also],
    ["Power", p.power_mw ? `${p.power_mw} MW` : null], ["Turbines", p.turbines], ["Operator", p.operator], ["Country", p.country],
    ["In service", more?.rfs], ["Length", more?.length], ["Owners", more?.owners],
    ["Lands at", more?.points?.length ? more.points.slice(0, 8).join("; ") + (more.points.length > 8 ? ` and ${more.points.length - 8} more` : "") : null]],
  notes: [p.kind === "cable" ? "The route is schematic: the real cable can be tens of kilometres away." : "",
    p.kind === "surveyed" ? "The route comes from sea charts; the name of the cable is often not published." : ""],
  links: [p.kind === "cable" ? ["Submarine Cable Map", `https://www.submarinecablemap.com/submarine-cable/${encodeURIComponent(p.id)}`]
    : p.kind === "landing" ? ["Submarine Cable Map", `https://www.submarinecablemap.com/landing-point/${encodeURIComponent(p.id)}`] : null] });

// ---- what happened around one point ----
const RADII = [10, 25, 50, 100, 200];
const KIND_NAMES = { aircraft: "aircraft", ship: "ship", gnss: "satellite navigation", weather_alert: "weather alert", internet_outage: "internet",
  space_weather: "space weather", grid_frequency: "power grid", power_missing: "electricity in Italy", plant_down: "power plant", power_odd: "electricity in Italy", fuel_jump: "fuel", air_peak: "air", strong_wind: "wind", storm_coming: "storm on its way", water_seen: "water seen from space", power_cut: "power cut", heavy_rain: "heavy rain", ground_shake: "seismograph", disaster: "large emergency", line_down: "our line", network_drop: "internet", route_anomaly: "Internet routes", service_down: "online service", cyber_alert: "security", news_violence: "news, unverified", aircraft_emergency: "aircraft emergency", aircraft_circling: "circling", heat: "seen by satellite", air_alert: "air alert", airspace_warning: "airspace", lightning: "lightning", road: "road", rail: "railway", train_delays: "trains", river: "river" };
function openHere(at, keep) {
  const point = Array.isArray(at) ? at : [at.lng, at.lat], radius = state.here;
  const list = el("div", { className: "here" }, el("p", { textContent: "Looking…" }));
  const choose = (label, values, current, set) => {
    const box = el("select", { ariaLabel: label }, ...values.map((v) => el("option", { value: v, textContent: `${v} km`, selected: v === current })));
    box.onchange = () => { set(Number(box.value)); save(); openHere(point, true); };
    return box;
  };
  const span = Object.values(WINDOWS).includes(state.hours) ? (state.hours > 48 ? `${state.hours / 24} days` : `${state.hours} h`) : "";
  show(point, { node: el("div", {}, el("strong", { textContent: "What happened around here" }),
    el("div", { className: "row" }, el("span", { textContent: "Within" }), choose("Radius", RADII, radius, (v) => { state.here = v; }), el("span", { textContent: `, ${state.at ? `${span} before ${time(state.at)}` : `last ${span}`}` })), list) });
  map.getSource("here").setData(fc([{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: circle(point, radius) } }]));
  const turn = opened;
  get(`/api/here?lat=${point[1].toFixed(5)}&lon=${point[0].toFixed(5)}&km=${radius}&hours=${state.hours}${state.at ? `&until=${state.at}` : ""}`).then((doc) => {
    if (turn !== opened) return;
    drawHere(list, doc, point, radius);
    requestAnimationFrame(reveal);
  }).catch((error) => { console.warn(error); if (turn === opened) list.replaceChildren(el("p", { textContent: "No answer. Close and try again." })); });
}
function drawHere(list, doc, point, radius) {
  const high = state.rivers.filter((f) => f.properties.over > 0 && km(point, f.geometry.coordinates) <= radius).map((f) => ({
    ts: f.properties.ts, kind: "river", severity: f.properties.over, km: Math.round(km(point, f.geometry.coordinates)),
    title: `${f.properties.name}: ${STAGES[f.properties.over].toLowerCase()}`, lat: f.geometry.coordinates[1], lon: f.geometry.coordinates[0] }));
  const items = [...high, ...doc.items].sort((a, b) => b.ts - a.ts);
  const rows = items.map((x) => {
    const place = x.where || (x.km < 1 ? "here" : `${Math.round(x.km)} km`);
    const role = x.kind === "aircraft" ? ROLE_NAMES[x.detail] || x.detail : x.kind === "ship" ? SHIPS[x.detail]?.[1] : null;
    const long = x.since && x.ts - x.since > 600 ? `, for ${Math.round((x.ts - x.since) / 60)} min` : "";
    const row = el(x.lat != null ? "button" : "div", { className: "item" }, el("i"),
      el("span", {}, el("b", { textContent: x.title }), el("small", { textContent:
        [`${time(x.ts)}${long}`, role ? role.toLowerCase() : KIND_NAMES[x.kind] || x.kind.replaceAll("_", " "), place, x.times > 1 ? `${x.times} times` : ""].filter(Boolean).join(" · ") })));
    row.firstChild.style.background = x.kind === "ship" ? SHIPS[x.detail]?.[0] || "#8f99a4" : x.kind === "aircraft" ? ROLES[x.detail] || ROLES.other : SEVERITY[x.severity] || SEVERITY[0];
    if (x.lat != null) row.onclick = () => map.easeTo({ center: [x.lon, x.lat] });
    return row;
  });
  const parts = [rows.length ? el("div", {}, ...rows) : el("p", { textContent: "Nothing recorded here in this time." })];
  if (doc.count > doc.items.length) parts.push(el("p", { textContent: `Only the latest ${doc.items.length} of ${doc.count}.` }));
  if (doc.around.length) {
    const same = new Map(); // nearest first: keep the nearest of those with the same name
    for (const x of doc.around) { const k = `${x.kind} ${x.name}`; same.has(k) ? same.get(k).more++ : same.set(k, { ...x, more: 0 }); }
    const short = [...same.values()].slice(0, 12), rest = same.size - short.length;
    parts.push(el("h4", { textContent: `Standing here${radius > 50 ? ", within 50 km" : ""}` }), el("dl", {}, ...short.flatMap((x) => [
      el("dt", { textContent: thing(x) }), el("dd", { textContent: `${x.name}${x.schematic ? ", roughly" : x.km ? `, ${x.km} km` : ", inside"}${x.more ? ` and ${x.more} more` : ""}` })])));
    if (rest) parts.push(el("p", { textContent: `And ${rest} more.` }));
  }
  list.replaceChildren(...parts);
}
const MW = (v) => (v >= 10 ? `${Math.round(v)} MW` : `${v} MW`);
const ROAD_NAMES = { accident: "Accident", hazard: "Danger on the road", works: "Works", event: "Public event", queue: "Queue", obstacle: "Obstacle", cleared: "Being cleared", other: "Bulletin" };
const CAUSES = { accident: "accident on the line", theft: "theft of cables or equipment", trespass: "people on the tracks", weather: "weather", fire: "fire brigade at work", police: "police at work", crossing: "level crossing", technical: "technical fault or checks", strike: "strike" };
function railCard(p) {
  const at = state.at || now(), over = p.over && !(p.end && p.end > at), stations = nested(p.stations) || [];
  return { title: over ? "Trains run again" : p.stopped ? "Line stopped" : "Trains slowed", tag: [over ? "#8f99a4" : p.stopped ? RAIL.stopped : RAIL.slowed, over ? "Over" : p.stopped ? "Stopped" : "Slowed"],
    rows: [["Where", stations.join(" – ")], ["Cause", CAUSES[p.cause]], ["Notice of", time(p.ts)], ["Until", p.end ? time(p.end) : null]],
    notes: [p.title, p.whole_line ? "RFI names only the line: the mark is halfway between its ends." : ""], links: [["Notice of RFI", p.url]] };
}
function strikeRow(p) {
  const day = (t) => new Date(t * 1000).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
  const hour = (t) => new Date(t * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  const last = day(p.end - 1), when = p.exact ? `${day(p.start)}, ${hour(p.start)} to ${last === day(p.start) ? "" : `${last}, `}${hour(p.end)}` : last === day(p.start) ? day(p.start) : `${day(p.start)} to ${last}`;
  return el("li", { className: "strike" }, el("b", { textContent: `${when}. ${p.sector}` }), el("span", { textContent: p.who }), el("small", { textContent: [p.where || "All Italy", p.how, p.unions].filter(Boolean).join(" · ") }));
}
function roadCard(p) {
  // Streets are only placed in the middle of their town, one on top of the other: tell them all.
  const here = p.town_only ? roadsNow().filter((f) => f.properties.town_only && f.properties.where === p.where).map((f) => f.properties) : [];
  const others = here.filter((x) => x.uid !== p.uid).map((x) => `${x.road}: ${x.text}`);
  return { title: p.road, tag: [roadColour(p), p.closed && p.what !== "cleared" ? "Closed" : ROAD_NAMES[p.what]],
    rows: [["Published", time(p.ts)], ["Began", p.start ? time(p.start) : null], ["Until", p.end ? time(p.end) : null]],
    notes: [upper(p.text), p.town_only ? "Shown in the middle of the town: the exact street is not on the map." : "",
      others.length ? `Also in this town: ${others.slice(0, 8).join("; ")}` : "",
      "From CCISS. Nobody says when it is over: it leaves the map after three hours, or at the end stated."] };
}
// The clip or the picture comes from the operator, and only when a card is open.
function cameraMedia(p) {
  const credit = el("p", { textContent: `© ${p.operator}` });
  if (p.live) {
    const video = el("video"); video.addEventListener("loadedmetadata", reveal);
    play(video, p.live, () => { video.replaceWith(el("p", { textContent: "The clip does not open now. Try the page of the operator." })); reveal(); });
    return el("div", { className: "camera" }, video, credit);
  }
  if (p.video) {
    const video = el("video", { src: `${p.video}?${Math.floor(now() / 60)}`, autoplay: true, muted: true, loop: true, controls: true, playsInline: true });
    video.onloadedmetadata = reveal;
    video.onerror = () => { video.replaceWith(el("p", { textContent: "The clip does not open now. Try the page of the operator." })); reveal(); };
    return el("div", { className: "camera" }, video, credit);
  }
  const pictures = nested(p.pictures), picture = el("img", { alt: p.name, referrerPolicy: "no-referrer", onload: reveal });
  const turn = (i) => { picture.src = `${pictures[i]}${pictures[i].includes("?") ? "&" : "?"}${Math.floor(now() / 60)}`; [...views.children].forEach((b, k) => b.setAttribute("aria-pressed", String(k === i))); };
  const views = el("div", { className: "group" }, ...pictures.map((_, i) => { const b = el("button", { textContent: `View ${i + 1}` }); b.onclick = () => turn(i); return b; }));
  turn(0);
  return el("div", { className: "camera" }, picture, ...(pictures.length > 1 ? [views] : []), credit);
}
const openCamera = (f) => { map.easeTo({ center: f.geometry.coordinates, zoom: Math.max(map.getZoom(), 11) }); openFeature(f.properties.operator ? "cameras" : "webcams", f.properties, f.geometry.coordinates); };
const nearestCamera = (at) => state.cameras.reduce((best, f) => { const d = km(at, f.geometry.coordinates); return d < best.d ? { d, f } : best; }, { d: 15 });
const ABOUT_WEBCAM = { sportArea: "sports", meteo: "weather" };
function webcamCard(p, more) {
  const about = (nested(p.about) || []).map((k) => ABOUT_WEBCAM[k] || k).join(", "), media = el("div", { className: "camera windy" });
  if (more) {
    // Windy asks for a picture never larger than the original, with a link to its page.
    const picture = more.picture && el("a", { href: more.page, target: "_blank", rel: "noopener noreferrer" }, el("img", { src: more.picture, alt: p.name, referrerPolicy: "no-referrer", onload: reveal }));
    if (picture) media.append(picture);
    if (more.day) {
      const button = el("button", { textContent: "Play the last 24 hours" });
      button.onclick = () => { const frame = el("iframe", { src: more.day, title: `Last day of ${p.name}`, allowFullscreen: true, referrerPolicy: "no-referrer" }); picture ? picture.replaceWith(frame) : media.prepend(frame); button.remove(); reveal(); };
      media.append(button);
    }
    media.append(el("p", {}, "Webcams provided by ", link(["windy.com", "https://www.windy.com/"]), ", ", link(["add a webcam", "https://www.windy.com/webcams/add"])));
  }
  return { title: p.name, camera: true, media, rows: [["Shows", about], ["Picture of", more?.ts ? ago(more.ts) : null]],
    notes: [more ? "" : "Asking Windy for the picture…"], links: more ? [["Page on Windy", more.page]] : [] };
}
const describe = {
  cameras: (p) => ({ title: p.name, camera: true, media: cameraMedia(p), notes: [p.live ? "Live: it stops after five minutes, press play to go on." : "", p.video ? "A clip of a few seconds, renewed every few minutes: the time is written on it." : "", p.taken && now() - p.taken > 10800 ? `This picture has not changed since ${time(p.taken)}.` : ""], links: p.page ? [["Page of the operator", p.page]] : [] }),
  gauges: (p) => ({ title: p.name, tag: p.level ? [WET[3], `Over the threshold for ${p.span}`] : null, rows: [["Rain in 24 h", `${p.value} mm`], ["Wettest hour", p.max_1h == null ? null : `${p.max_1h} mm`], ["Measured", ago(p.ts)]], notes: ["Arpa Piemonte."] }),
  roads: roadCard,
  rail: railCard,
  running: (p) => {
    const t = moving.trains.find((x) => x.n === p.n), left = t ? t.stops.filter((s) => s[1] > now()) : [], hour = (x) => new Date(x * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
    return { title: `${p.kind || "Train"} ${p.n} to ${p.to}`, tag: [LATE[p.state], p.late == null ? "Late, not known how much" : p.late ? `${p.late} min late` : "On time"],
      rows: [["Position", "estimated"], ...left.slice(0, 7).map((s) => [hour(s[1]), s[0]])],
      notes: ["Placed by the clock between two stops. The times include the delay.", t ? `Delay read ${ago(t.seen)}.` : ""] };
  },
  trains: (p) => {
    const list = nested(p.trains) || [], state = (t) => (t.cancelled ? "cancelled" : t.late === null ? "late" : t.late ? `${t.late} min late` : "on time");
    return { title: `${p.name}, departures`, tag: [LATE[p.state], p.cancelled ? `${p.cancelled} cancelled` : p.worst ? `Up to ${p.worst} min late` : "On time"],
      rows: list.slice(0, 9).map((t) => [t.at, `${t.to}, ${state(t)}`]), notes: [list.length ? "" : "No train on the board.", `Board of ${ago(p.ts)}.`], links: [["Boards of RFI", "https://iechub.rfi.it/ArriviPartenze/"]] };
  },
  flow: (p) => ({ title: p.name, tag: [p.ratio == null ? FLOW[3] : p.ratio < 0.6 ? FLOW[0] : p.ratio < 0.8 ? FLOW[1] : FLOW[2], p.flow ? `${p.speed} km/h` : "No vehicles"],
    rows: [["Usual speed", p.usual ? `${p.usual} km/h` : "still learning, about a day"], ["Vehicles", `${p.flow} an hour`], ["Direction", p.direction === "positive" ? "as the road is numbered" : "opposite to the numbering"], ["Measured", ago(p.ts)]] }),
  lightning: (p) => ({ title: "Lightning", tag: [FLASH[0], `${p.n}${p.n >= 20 ? " or more" : ""} flash${p.n > 1 ? "es" : ""} in 5 minutes`], rows: [["Seen", time(p.ts)]],
    notes: ["Seen from space, inside the clouds too: the place is accurate to several kilometres, and it is not always a strike on the ground."] }),
  fires: (p) => ({ spot: 0.19, when: p.ts, title: p.familiar ? "Familiar heat source" : "New heat source", tag: [p.familiar ? HEAT.familiar : HEAT.fresh, MW(p.mw)],
    rows: [["Last seen", time(p.ts)], ["First, in these 24 h", p.first !== p.ts ? time(p.first) : null], ["Points", p.pixels], ["Days seen", p.days > 1 ? p.days : null]],
    notes: [p.familiar ? "Seen here before, days apart: often a steelworks, a refinery or a landfill." : "A fire, an explosion or a plant that was quiet until now. The place is accurate to about 400 m.",
      "Satellites pass a few times a day and do not see through clouds."] }),
  sirens: (p) => ({ nowhere: true, title: `${p.name}, Ukraine`, tag: [ALERT, p.always ? "Permanent alert" : p.whole ? "Air alert" : p.past ? "Alert in part of the region" : `Air alert in ${p.districts} of ${p.of} districts`],
    rows: [["Since", p.since ? time(p.since) : null], ["Level", p.level], ["Checked", p.past ? null : ago(p.ts)]], notes: ["From an unofficial copy of the alerts."] }),
  airspace: (p) => ({ title: p.name, tag: [AIRSPACE, "EASA conflict zone bulletin"],
    rows: [["Issued", p.issued], ["Updated", time(p.ts)], ["Valid until", p.until]], links: [["Read the bulletin", p.url]] }),
  gnss: (p) => ({ nowhere: true, title: "Poor GNSS quality", rows: [["Aircraft affected", `${p.degraded} of ${p.rated} readings`]],
    notes: ["Can be jamming, but also a faulty transponder."] }),
  weather: (p) => ({ title: p.name, tag: ["#ffd27a", p.temp != null ? `${Math.round(p.temp)} °C` : "Weather"],
    rows: [["Sky", p.code != null ? sky(p.code) : null], ["Rain, last 15 min", p.rain != null ? `${p.rain} mm` : null],
      ["Pressure", p.pressure ? `${Math.round(p.pressure)} hPa` : null],
      ["Wind", p.wind != null ? `${Math.round(p.wind)} km/h${p.wind_from != null ? ` from ${COMPASS[Math.round(p.wind_from / 45) % 8]}` : ""}${p.gusts ? `, gusts ${Math.round(p.gusts)}` : ""}` : null],
      ["Humidity", p.humidity != null ? `${p.humidity}%` : null], ["At", time(p.ts)]],
    notes: [p.station ? `Temperature, pressure and wind measured at ${p.station}; the rest is from a model.` : "From a weather model, not measured."] }),
  mesh: (p) => ({ nowhere: true, title: p.name || p.entity, rows: [["Heard", ago(p.ts)], ["Battery", p.battery != null ? `${p.battery}%` : null],
    ["SNR", p.snr], ["Hops", p.hops]] }),
  events: (p) => {
    const rows = [["When", time(p.ts)], ["Severity", p.severity]], notes = [], links = [];
    if (p.kind === "rail") return railCard(p);
    if (p.kind === "grid_frequency") return { nowhere: true, title: p.title, rows: [["Began", time(p.ts)], ["Last seen", time(p.until)], ["Farthest from 50", `${p.worst.toFixed(3)} Hz`]], notes: ["Measured at one point; the whole of continental Europe shares it. It does not say where the cause is."] };
    if (p.kind === "power_missing") return { nowhere: true, title: p.title, rows: [["Began", time(p.ts)], ["Used", `${(p.load / 1000).toFixed(1)} GW`], ["Forecast", `${(p.plan / 1000).toFixed(1)} GW`]], notes: ["From ENTSO-E. A late or partial figure can look the same."] };
    if (p.kind === "plant_down") return { nowhere: true, title: p.title, rows: [["Began", time(p.ts)], ["Expected end", time(p.until)], ["Plant", p.town]], notes: ["Told by the owner to ENTSO-E. One plant that stops does not cause a power cut."] };
    if (p.kind === "power_odd") return { nowhere: true, title: p.title, rows: [["When", time(p.ts)]], notes: ["Compared with the same hours of the last eight weeks. A holiday is enough to change it."] };
    if (p.kind === "fuel_jump") return { nowhere: true, title: p.title, rows: [["Now", `${p.now.toFixed(3)} €`], ["A week before", `${p.was.toFixed(3)} €`]], notes: ["The middle price of the pumps within 25 km."] };
    if (p.kind === "train_delays") return { title: p.title, rows: [["Began", time(p.ts)], ["Last seen", time(p.until)], ["At most", `${p.most} trains`], ["Stations", (nested(p.stations) || []).join(", ")]], notes: nested(p.trains) || [] };
    if (p.kind === "road") return roadCard({ ...p, where: state.events.find((f) => f.properties.uid === p.uid)?.geometry.coordinates.join() });
    if (p.kind === "lightning") return { title: p.title, tag: [FLASH[0], "Thunderstorm"],
      rows: [["Began", time(p.ts)], ["Last flash", time(p.until)], ["Nearest flash", `${p.nearest_km} km`], ["At its strongest", `${p.peak} flash${p.peak > 1 ? "es" : ""} in 5 minutes`]],
      notes: ["Within 50 km of home. Satellite positions are accurate to several kilometres."] };
    if (p.kind === "heat") return describe.fires(p);
    if (p.kind === "airspace_warning") return { ...describe.airspace(p), title: p.title };
    if (p.kind === "air_alert") return { title: p.title, tag: [ALERT, "Air alert"],
      rows: [["Started", time(p.ts)], ["Last checked on", time(p.until)], ["Regions", p.regions]], notes: ["From an unofficial copy of the alerts."] };
    if (p.kind === "aircraft_circling" || p.kind === "aircraft_nearby") {
      rows.pop();
      rows.push(["Role", upper(ROLE_NAMES[p.role])], ["Aircraft", p.model || p.type], ["Registration", p.reg],
        ["Stays within", p.radius_km ? `${Math.max(1, Math.round(p.radius_km))} km` : null],
        ["Altitude", p.alt ? `${(Math.round(p.alt * 0.3048 / 10) * 10).toLocaleString()} m` : null]);
      if (p.path) notes.push("Judged from positions about five minutes apart. It can be a search, a survey, a patrol or a pleasure flight.");
      if (p.hex) links.push(["Follow on adsb.lol", `https://adsb.lol/?icao=${encodeURIComponent(p.hex)}`]);
    } else if (p.kind === "weather_alert") {
      const words = ["none", "yellow", "orange", "red"], risks = nested(p.risks) || {};
      rows.push(["Valid", p.valid], ...Object.entries(risks).map(([k, v]) => [upper(k), words[v]]));
    } else if (p.kind === "internet_outage") {
      rows.push(["Seen by", p.datasource], ["Duration", `${Math.round(p.duration / 60)} min`], ["Still on", p.ongoing ? "yes" : "no"], ["Cause", p.cause && upper(p.cause.toLowerCase().replaceAll("_", " "))], ["Where", p.scope]);
      if (p.text) notes.push(p.text);
      if (p.url) links.push(["Read more", p.url]);
      notes.push(p.cause && !p.nationwide ? "Part of the country or some networks only." : "For the whole country: where exactly is not known.");
    } else if (p.kind === "cyber_alert") {
      rows.push(["Used in attacks", p.exploited ? "yes" : "not stated"]);
      links.push(["Read the warning", p.url]);
    } else if (["line_down", "network_drop", "service_down", "route_anomaly"].includes(p.kind)) {
      if (p.kind === "route_anomaly") { rows.push(["Announced by", p.by], ["Confidence", p.confidence ? `${p.confidence} (8 or more is high)` : null], ["Prefixes", nested(p.prefixes)?.join(", ") || p.count]); notes.push("Seen by Cloudflare Radar. Many are mistakes of configuration."); }
      rows.push(["Still on", p.ongoing ? "yes" : "no"], ["Last seen", ago(p.until)]);
      if (p.kind === "service_down") notes.push("As the service itself reports.");
    } else if (p.kind === "news_violence") {
      rows.push(["Country", p.country], ["Mentions", p.mentions]);
      notes.push("Classified by a machine from news articles, often wrong.");
      links.push(["Read the article", p.url]);
    } else if (p.magnitude != null) {
      rows.push(["Depth", `${p.depth_km} km`], ["From home", `${p.km} km`]);
    }
    return { title: p.title, rows, notes, links };
  },
  countries: (p) => {
    const all = outages(p.code);
    return { nowhere: true, title: p.name, tag: all.some((e) => e.ongoing) ? [SEVERITY[2], "Internet outage now"] : [TONES.quiet, "Internet outage, over"],
      rows: all.slice(0, 6).map((e) => [time(e.ts), `${Math.round(e.duration / 60)} min, ${e.datasource}`]),
      notes: [all.length > 6 ? `And ${all.length - 6} more in this time window.` : "", "For the whole country: where exactly is not known."] };
  },
};
const COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"];
const sky = (c) => (c === 0 ? "clear" : c <= 2 ? "partly cloudy" : c === 3 ? "overcast" : c <= 48 ? "fog" : c <= 57 ? "drizzle"
  : c <= 67 ? "rain" : c <= 77 ? "snow" : c <= 82 ? "rain showers" : c <= 86 ? "snow showers" : "thunderstorm");
const STAGES = ["Below attention level", "Above attention level", "Above guard level", "Above danger level"];
function riverCard(p, values) {
  const t = nested(p.thresholds) || [], names = ["Attention", "Guard", "Danger"], next = t.findIndex((x, i) => x != null && i >= (p.over || 0));
  const m = (v) => `${v.toFixed(2)} m`, sign = (v) => `${v > 0 ? "+" : ""}${v.toFixed(2)} m`;
  return { title: p.name, tag: p.over == null ? [RIVER_BARE, "No thresholds published"] : [RIVER[p.over], STAGES[p.over]],
    rows: [["River", p.river], ["Level", m(p.value)], ["Last hour", p.change_1h == null ? null : sign(p.change_1h)],
      ...names.map((n, i) => [`${n} level`, t[i] == null ? null : m(t[i])]),
      ["Usually", nested(p.usual) ? `${m(nested(p.usual).mean)}, highest ${m(nested(p.usual).high)}` : null], ["Still missing", next >= 0 ? `${(t[next] - p.value).toFixed(2)} m to ${names[next].toLowerCase()}` : null], ["Read", ago(p.ts)]],
    chart: values?.length > 2 ? levelChart(values, t) : null,
    notes: [p.over == null ? "The zero of a gauge is arbitrary: without thresholds only the change says something." : ""] };
}
// The last day, with the thresholds that fit; it always shows at least the next one.
function levelChart(values, thresholds) {
  const W = 270, H = 90, ys = values.map((v) => v[1]), t0 = values[0][0], t1 = values.at(-1)[0];
  const top = Math.max(...ys), shown = thresholds.map((v, i) => [v, i]).filter(([v]) => v != null);
  const next = shown.find(([v]) => v > top)?.[0] ?? top;
  let low = Math.min(...ys), high = Math.max(top, next); const pad = Math.max((high - low) * 0.08, 0.05); low -= pad; high += pad;
  const x = (t) => (t - t0) / Math.max(t1 - t0, 1) * W, y = (v) => H - (v - low) / (high - low) * H;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", "Level in the last 24 hours");
  const line = (d, color, dash) => {
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    for (const [k, v] of Object.entries({ d, stroke: color, fill: "none", "stroke-width": dash ? 1 : 2, "stroke-dasharray": dash || "none" })) p.setAttribute(k, v);
    svg.append(p);
  };
  for (const [v, i] of shown) if (v < high) line(`M0 ${y(v)}H${W}`, RIVER[i + 1], "4 3");
  line(values.map((v, i) => `${i ? "L" : "M"}${x(v[0]).toFixed(1)} ${y(v[1]).toFixed(1)}`).join(""), RIVER[0]);
  return svg;
}
const outages = (code) => state.events.map((f) => f.properties).filter((p) => p.kind === "internet_outage" && p.country === code);
const spot = (at, content) => { // how wide the place is: a satellite pixel is not a point
  if (content.spot) map.getSource("here").setData(fc([{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: circle(Array.isArray(at) ? at : [at.lng, at.lat], content.spot) } }]));
};
const drawPath = (p) => {
  const coordinates = nested(p.path);
  if (coordinates?.length > 1) map.getSource("path").setData({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates } });
};
// Probes, provinces and exchanges share one source; "state" says which and how they are.
const netMarks = (probes, networks, exchanges) => [
  ...probes.map((f) => ({ ...f, properties: { ...f.properties, state: f.properties.on ? 0 : now() - f.properties.since < 1800 ? 2 : 1 } })),
  ...networks.filter((f) => f.properties.placed).map((f) => ({ ...f, properties: { ...f.properties, state: 3 } })),
  ...exchanges.map((f) => ({ ...f, properties: { ...f.properties, state: 3, level: f.properties.low ? 2 : 0 } })),
];
function netCard(p) {
  if (p.gbps != null) return { title: `Exchange in ${p.city}`, rows: [["Name", p.name], ["Traffic now", `${p.gbps} Gb/s`], ["Yesterday at this time", p.yesterday ? `${p.yesterday} Gb/s` : null], ["Peak of the day", `${p.peak} Gb/s`], ["Measured", ago(p.ts)]] };
  if (p.scope) {
    const m = nested(p.methods) || {}, part = (k) => (m[k] ? `${Math.round(m[k].share * 100)}% of the usual` : null);
    return { title: `Networks around ${p.name}`, rows: [["Announced in BGP", part("bgp")], ["Answering to ping", part("ping-slash24")], ["Measured", ago(p.ts)]], notes: ["Against the median of the day before."] };
  }
  return { title: p.anchor ? "RIPE Atlas anchor" : "RIPE Atlas probe", rows: [["Network", `${p.operator ? `${p.operator}, ` : ""}AS${p.asn}`], ["State", p.on ? "on" : "off"], ["Since", ago(p.since)], ["Ping to root servers", p.rtt ? `${p.rtt} ms` : p.lost ? "no answer" : null]],
    notes: ["Its place is rounded to about a kilometre."], links: [["Page of the probe", `https://atlas.ripe.net/probes/${encodeURIComponent(p.entity)}/`]] };
}
// Areas and points of several small sources: "layer" says which.
const AQI = ["#50c8a0", "#9bd35a", "#ebd750", "#ff9f5c", "#ff7a66", "#c774e8"], AIRS = { no2: "Nitrogen dioxide", o3: "Ozone", so2: "Sulphur dioxide", pm10: "PM10", pm2_5: "PM2.5", benzene: "Benzene", nh3: "Ammonia", co: "Carbon monoxide", hf: "Hydrogen fluoride", hcl: "Hydrogen chloride" };
const NAMES = IT ? { FR: "Francia", CH: "Svizzera", AT: "Austria", SI: "Slovenia" } : { FR: "France", CH: "Switzerland", AT: "Austria", SI: "Slovenia" };
// The state of Italy becomes one arrow for each neighbour.
const flows = (doc) => { state.italy = doc.features[0]?.properties; const p = state.italy; return { features: !p || now() - p.ts > 6 * 3600 ? [] : crossings(p.from).flatMap(({ code, mw, path, at, turn }) => { const properties = { layer: "electricity", code, mw, turn, size: 0.5 + Math.min(1, Math.abs(mw) / 3000), label: `${NAMES[code]} ${(Math.abs(mw) / 1000).toFixed(1)} GW` }; return [{ type: "Feature", properties, geometry: { type: "LineString", coordinates: path } }, { type: "Feature", properties, geometry: { type: "Point", coordinates: at } }]; }) }; };
const extraMarks = (features) => features.flatMap((f) => (f.properties.layer === "jam" && f.properties.path ? [f, { ...f, geometry: { type: "LineString", coordinates: f.properties.path } }] : f.properties.ring ? [f, { ...f, geometry: { type: "Polygon", coordinates: [f.properties.ring] } }] : [f]));
const ADVICE = ["", "Avoid some areas unless essential", "Avoid some areas", "Avoid unless essential", "Avoid the whole country"];
function extraCard(p) {
  const metres = (feet) => `${(Math.round(feet * 0.3048 / 100) * 100).toLocaleString()} m`;
  if (p.layer === "sigmet") return { title: p.name, tag: [EXTRA.sigmet, `Flight region of ${p.region}`], rows: [["Height", p.top ? `${metres(p.base || 0)} to ${metres(p.top)}` : null], ["Until", time(p.until)]] };
  if (p.layer === "navarea") return { title: p.name, tag: [EXTRA.navarea, p.sea], rows: [["Number", `NAVAREA III ${p.number}`], ["Issued", ago(p.ts)]], notes: [p.text] };
  if (p.layer === "overhead") return { title: p.from ? `${p.from} → ${p.to}` : p.flight, tag: [EXTRA.overhead, "Airliner"], rows: [["Flight", p.flight], ["Aircraft", p.type], ["Altitude", p.alt ? metres(p.alt) : null], ["Speed", p.gs ? `${Math.round(p.gs * 1.852)} km/h` : null], ["Seen", ago(p.ts)]], notes: [p.from ? "The route this flight usually takes." : ""], links: [["Flight data: FlyItalyADSB, CC BY-SA 4.0", "https://flyitalyadsb.com"]] };
  if (p.layer === "telecom") return { title: p.name || p.operator || { data_center: "Data centre", mast: "Telecom mast", exchange: "Telephone exchange" }[p.what], tag: [EXTRA.telecom, { data_center: "Data centre", mast: "Telecom mast", exchange: "Telephone exchange" }[p.what]], rows: [["Operator", p.operator], ["Used for", (typeof p.carries === "string" ? JSON.parse(p.carries) : p.carries).join(", ")], ["Height", p.height ? `${p.height.replace(/ ?m$/, "")} m` : null]], links: [["See it on OpenStreetMap", p.url]] };
  if (p.layer === "power_cut") return { title: p.name, tag: [EXTRA.power_cut, p.fault ? "Power cut, fault" : "Planned works"], rows: [["Without power", `${p.customers} customers`], ["Since", time(p.since)], ["Expected back", p.until ? time(p.until) : "not given"]], notes: ["The mark is the town, not the place of the fault."] };
  if (p.layer === "meteoalarm") return { title: p.country, tag: [EXTRA.meteoalarm, p.level >= 4 ? "Red warning" : "Orange warning"], rows: [["For", nested(p.kinds).join(", ")], ["Areas", p.many], ["Until", time(p.until)]], notes: [nested(p.areas).join(", ")], links: [["MeteoAlarm", "https://meteoalarm.org"]] };
  if (p.layer === "electricity") return { title: NAMES[p.code], tag: [EXTRA.electricity, p.mw >= 0 ? "Italy buys" : "Italy sells"], rows: [["Now", `${(Math.abs(p.mw) / 1000).toFixed(1)} GW`]], notes: ["The arrow tells the country, not the path of the cables."] };
  if (p.layer === "fuel" && p.area) return { title: `${p.name}, province`, tag: [EXTRA.fuel, "Middle price of fuel"], rows: ["petrol", "diesel"].filter((f) => p[f]).map((f) => [upper(f), `${p[f].toFixed(3)} €, Italy ${p[`${f}_italy`].toFixed(3)} €`]), notes: ["All pumps of the province but those on motorways, self-service.", ...(nested(p.why) || []).map((w) => `Unusual: ${w.fuel} was ${w.was.toFixed(3)} € a week before, a change unlike the rest of Italy.`)] };
  if (p.layer === "fuel") return { title: p.brand || p.name, tag: [EXTRA.fuel, "Fuel"], rows: [["Petrol", p.petrol && `${p.petrol.toFixed(3)} €`], ["Diesel", p.diesel && `${p.diesel.toFixed(3)} €`], ["LPG", p.lpg && `${p.lpg.toFixed(3)} €`], ["Methane", p.cng && `${p.cng.toFixed(3)} €`], ["Address", `${p.address.replace(/ +\d{5}$/, "")}, ${p.town}`], ["Reported", ago(p.told)]], notes: (nested(p.why) || []).map((w) => (w.was ? `Unusual: ${w.fuel} was ${w.was.toFixed(3)} € in the last week.` : `Unusual: the ${w.fuel} price around here is ${w.usual.toFixed(3)} €.`)) };
  if (p.layer === "air_station") return { title: p.name, tag: [AQI[p.level], !p.worst || p.worst === "null" ? "No value out of the ordinary" : `Air ${["good", "fair", "moderate", "poor", "very poor", "extremely poor"][p.level]}`], rows: Object.entries(nested(p.values)).map(([k, [ts, v]]) => [AIRS[k], `${v} ${k === "co" ? "mg" : "µg"}/m³${p.day ? "" : `, ${time(ts)}`}`]), notes: [p.day ? `Values of ${new Date(p.ts * 1000).toLocaleDateString()}: Piedmont publishes them the day after.` : "Measured. Dust is the mean of a day.", nested(p.peaks).length ? "Unusual for this station." : ""] };
  if (p.layer === "jam") return { title: `${upper(p.what === "jam" ? "queue" : p.what)}${nested(p.roads)?.[0] ? `, ${nested(p.roads)[0]}` : ""}`, tag: [EXTRA.jam, p.minutes ? `${p.minutes} minutes lost` : "Traffic"], rows: [["From", p.from], ["To", p.to], ["Length", p.length ? `${p.length} km` : null], ["Until", p.until ? time(p.until) : null], ["Seen", ago(p.ts)]], notes: [p.text, "© TomTom"] };
  if (p.layer === "plant") return { title: p.name, tag: [EXTRA.plant, p.forced ? "Stop not planned" : "Planned stop"], rows: [["Missing", `${p.gone} MW of ${p.nominal}`], ["Plant", p.town], ["Since", time(p.since)], ["Expected end", time(p.until)]], notes: ["Told by the owner to ENTSO-E, which does not always give the reason."] };
  if (p.layer === "thermometer") return { title: p.name, tag: [p.temp == null ? EXTRA.thermometer : warmth(p.temp), p.temp == null ? "Snow gauge" : `${p.temp.toFixed(1)}°`], rows: [["Humidity", p.humidity == null ? null : `${p.humidity}%`], ["Pressure", p.pressure == null ? null : `${Math.round(p.pressure)} hPa`], ["Snow", p.snow >= 1 ? `${p.snow} cm` : null], ["Rain in the last hour", p.mm_1h == null ? null : `${p.mm_1h} mm`], ["Height", p.alt ? `${p.alt} m` : null], ["At", time(p.ts)]] };
  if (p.layer === "smoke") return { title: "Where smoke would go", tag: [EXTRA.smoke, p.calm ? "Little wind: it would stay there" : `${p.gone} km in ${p.hours} h`], rows: [["Heat source", `${p.km} km from home, ${p.mw} MW`], ["Seen", time(p.ts)], ["At home", p.home == null ? "not expected" : p.home < 30 ? "at once" : `after ${Math.round(p.home / 30) / 2} h`]], notes: ["Worked out from the forecast wind near the ground. Higher up it can be stronger and turned, and what the satellite sees may not make smoke."] };
  if (p.layer === "storm") return { title: p.flashes ? "Thunderstorm" : "Storm cloud, no lightning", tag: [EXTRA.storm, { born: "Just born", growing: "Growing", mature: "At its height", fading: "Fading" }[p.phase]], rows: [["Goes", p.kmh >= 8 ? `${p.kmh} km/h towards ${compass(p.to)}` : "Almost still"], ["Here in", p.home == null ? null : `${p.home} min`], ["Flashes", p.flashes || null], ["Cloud top", `${p.top}°`], ["Seen", time(p.ts)]], notes: ["It may turn or die out on the way."] };
  if (p.layer === "charging") return { title: p.name || p.operator, tag: [EXTRA.charging, p.kw >= 50 ? `Fast charging, ${p.kw} kW` : "Charging point"], rows: [["Plugs", nested(p.plugs).map(([n, kw, q]) => `${q} × ${n}${kw ? ` ${kw} kW` : ""}`).join(", ")], ["Operator", p.operator], ["Price", p.price || "not given"], ["Address", [p.address, p.town].filter(Boolean).join(", ")], ["Last seen", String(new Date(p.seen * 1000).getFullYear())]], notes: ["A list written by volunteers: check in the operator’s app."] };
  if (p.layer === "wind_station") return { title: p.name, tag: [EXTRA.wind_station, "Wind, measured"], rows: [["Wind", `${p.kmh} km/h${p.from == null ? "" : ` from ${compass(p.from)}`}`], ["Gust", p.gust ? `${p.gust} km/h` : null], ["Height", p.alt ? `${p.alt} m` : null], ["Measured", ago(p.ts)]] };
  if (p.layer === "disaster") return { title: p.name, tag: [EXTRA.disaster, p.from], rows: [["Where", p.where], ["Since", ago(p.ts)]], links: p.url ? [["Report", p.url]] : [] };
  if (p.layer === "seveso" && p.ring) return { title: p.name, tag: [EXTRA.seveso, p.many === 1 ? "One Seveso plant" : `${p.many} Seveso plants`], rows: [], notes: [...nested(p.list), "Somewhere in this area: the ring is not the place of the plant."] };
  if (p.layer === "seveso") return { title: p.name, tag: [EXTRA.seveso, p.upper ? "Seveso plant, upper tier" : "Seveso plant, lower tier"], rows: [["Town", p.town], ["Address", p.address], ["Activity", p.what]] };
  return { title: p.country, tag: [EXTRA.travel, ADVICE[p.level]], rows: [["Page changed", ago(p.ts)], ["Last change", p.note]], links: [["Read the advice", p.url]] };
}
function openFeature(layer, p, at) {
  if (layer === "extra") { show(at, extraCard(p)); return; }
  if (layer === "probes") { show(at, netCard(p)); return; }
  if (layer === "aircraft") {
    show(at, aircraftCard(p));
    complete(`/api/aircraft/${p.entity.replace("~", "")}`, (more) => aircraftCard(p, { ...more, loaded: true }));
  } else if (layer === "ships" || layer === "traffic") {
    show(at, { title: p.name || `MMSI ${p.entity}`, tag: SHIPS[p.why], rows: [["Seen", ago(p.ts)]] });
    complete(`/api/ships/${p.entity}`, (more) => {
      if (more.path?.length > 1) map.getSource("path").setData({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: more.path } });
      return shipCard(more);
    });
  } else if (layer === "webcams") {
    show(at, webcamCard(p));
    complete(`/api/webcams/${p.entity}`, (more) => webcamCard(p, more), () => ({ ...webcamCard(p), notes: ["Windy does not answer now."] }));
  } else if (layer === "rivers") {
    show(at, riverCard(p));
    complete(`/api/samples?source=${p.source}&series=${encodeURIComponent(p.series)}`, (more) => riverCard(p, more.values));
  } else if (layer === "infrastructure") {
    show(at, marineCard(p));
    if (p.kind === "cable") complete(`/api/cables/${encodeURIComponent(p.id)}`, (more) => marineCard(p, more));
  } else { const content = describe[layer](p); show(at, content); drawPath(p); spot(at, content); }
}

// ---- start ----
const config = await get("/api/config");
const home = config.home;
const sharedView = location.hash.includes("map="); // MapLibre writes the hash itself as soon as it starts
const map = new maplibregl.Map({
  container: "map", style: basemap(config.tiles), hash: "map", center: home, zoom: 5,
  minZoom: 2.5, maxPitch: 0, dragRotate: false, attributionControl: false,
});
map.touchZoomRotate.disableRotation();
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
// Our own buttons, in the look of those of the library.
const control = (...children) => ({ onAdd: () => el("div", { className: "maplibregl-ctrl maplibregl-ctrl-group places" }, ...children), onRemove() {} });
const control_home = el("button", { textContent: "⌂", title: "Go home", ariaLabel: "Go home" }), control_europe = el("button", { textContent: "EU", title: "All of Europe", ariaLabel: "All of Europe" });
map.addControl(control(control_home, control_europe), "top-right");
map.addControl(new maplibregl.ScaleControl(), "bottom-right");
map.addControl(new maplibregl.AttributionControl({ compact: true,
  customAttribution: '<a href="/status">Data sources</a>' }), "bottom-right");
map.on("error", (e) => console.warn(e.error?.message || e));

const bySeverity = ["match", ["get", "severity"], 1, SEVERITY[1], 2, SEVERITY[2], 3, SEVERITY[3], 4, SEVERITY[4], SEVERITY[0]];

function addLayers() {
  // The shapes of the guided view, smaller: here there are many more of them.
  const image = (id, shape, color) => map.addImage(id, picture(shape, color), { pixelRatio: 3.4 });
  image("flow-arrow", "arrow", EXTRA.electricity);
  image("wind-arrow", "arrow", EXTRA.wind_station); image("wind-none", "dot", EXTRA.wind_station);
  for (const [role, color] of Object.entries(ROLES)) { image(`plane-${role}`, "plane", color); image(`heli-${role}`, "heli", color); }
  for (const [why, [color]] of Object.entries(SHIPS)) image(`ship-${why}`, "ship", color);
  for (const [what, color] of Object.entries(RAIL)) image(`rail-${what}`, "train", color);
  for (const [what, color] of Object.entries(ROAD)) image(`road-${what}`, "sign", color);
  for (const [what, color] of Object.entries(HEAT)) image(`heat-${what}`, "flame", color);
  [RIVER_BARE, ...RIVER].forEach((color, i) => image(`river-${i - 1}`, "drop", color));
  image("camera", "camera", LENS[0]); image("webcam", "camera", LENS[1]); image("clear", "clear");
  for (const id of ["gnss", "trails", "path", "events", "rivers", "mesh", "traffic", "ships", "aircraft", "blind", "cities", "infrastructure", "here", "fires", "airspace", "lightning", "roads", "rail", "trains", "running", "flow", "cameras", "webcams", "probes", "extra", "gauges"]) {
    map.addSource(id, { type: "geojson", data: EMPTY });
  }
  map.addSource("rings", { type: "geojson", data: fc([
    ...RINGS.map((r) => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: circle(home, r) } })),
    ...RINGS.map((r) => ({ type: "Feature", properties: { label: `${r} km` }, geometry: { type: "Point", coordinates: circle(home, r)[0] } })),
    { type: "Feature", properties: { home: true }, geometry: { type: "Point", coordinates: home } },
  ]) });
  // One transparent pixel until the first picture arrives.
  map.addSource("radar", { type: "image", url: "/static/blank.png",
    coordinates: [[5, 46], [6, 46], [6, 45], [5, 45]] });
  map.addSource("radar-reach", { type: "geojson", data: EMPTY });
  const text = (size) => ({ "text-font": ["Noto Sans Regular"], "text-size": size });
  const halo = { "text-halo-color": NIGHT, "text-halo-width": 1.4 };
  const add = (layer, before) => map.addLayer(layer, before);
  map.addSource("air", { type: "image", url: "/static/blank.png", coordinates: [[5, 46], [6, 46], [6, 45], [5, 45]] });
  map.addSource("clouds", { type: "image", url: "/static/blank.png", coordinates: [[5, 46], [6, 46], [6, 45], [5, 45]] });
  add({ id: "clouds", type: "raster", source: "clouds", layout: { visibility: "none" }, paint: { "raster-opacity": 0.75, "raster-fade-duration": 0 } }, "borders");
  for (const id of ["flood", "slides", "flood_seen", "fog"]) {
    map.addSource(id, { type: "image", url: "/static/blank.png", coordinates: [[5, 46], [6, 46], [6, 45], [5, 45]] });
    add({ id, type: "raster", source: id, layout: { visibility: "none" }, paint: { "raster-opacity": 0.55, "raster-fade-duration": 0 } }, "borders");
  }
  add({ id: "air", type: "raster", source: "air", paint: { "raster-opacity": 0.42, "raster-fade-duration": 0 } }, "borders");
  add({ id: "radar", type: "raster", source: "radar", layout: { visibility: "none" },
    paint: { "raster-opacity": 0.7, "raster-resampling": "nearest", "raster-fade-duration": 0 } }, "borders");
  add({ id: "radar-reach", type: "line", source: "radar-reach",
    paint: { "line-color": "#348ecf", "line-width": 1, "line-opacity": 0.35 } }, "borders");
  add({ id: "gnss", type: "fill", source: "gnss", paint: { "fill-color": "#e5484d",
    "fill-opacity": ["interpolate", ["linear"], ["/", ["get", "degraded"], ["get", "rated"]], 0.05, 0.1, 0.5, 0.55] } }, "admin");
  add({ id: "rings", type: "line", source: "rings", filter: ["==", ["geometry-type"], "LineString"],
    paint: { "line-color": "#7d8894", "line-width": 1, "line-dasharray": [3, 4], "line-opacity": 0.7 } });
  add({ id: "ring-labels", type: "symbol", source: "rings", filter: ["has", "label"], minzoom: 4.5,
    layout: { ...text(11), "text-field": ["get", "label"] }, paint: { "text-color": TONES.quiet, ...halo } });
  add({ id: "home", type: "circle", source: "rings", filter: ["has", "home"],
    paint: { "circle-radius": 4, "circle-color": NIGHT, "circle-stroke-color": "#e6e8eb", "circle-stroke-width": 2 } });
  add({ id: "trails", type: "line", source: "trails", paint: { "line-color": "#a9b2bc", "line-width": 1, "line-opacity": 0.4 } });
  const stage = ["match", ["coalesce", ["get", "over"], -1], 0, RIVER[0], 1, RIVER[1], 2, RIVER[2], 3, RIVER[3], RIVER_BARE];
  const over = ["coalesce", ["get", "over"], -1];
  add({ id: "rivers", type: "symbol", source: "rivers", minzoom: 5.5, layout: { "icon-image": ["concat", "river-", ["to-string", over]], "icon-allow-overlap": true, "icon-ignore-placement": true, "symbol-sort-key": over,
    "icon-size": ["interpolate", ["linear"], ["zoom"], 6, ["+", 0.34, ["*", 0.14, ["max", 0, over]]], 10, ["+", 0.72, ["*", 0.16, ["max", 0, over]]]] } });
  add({ id: "river-labels", type: "symbol", source: "rivers", minzoom: 9.5,
    layout: { ...text(11), "text-field": ["concat", ["number-format", ["get", "value"], { "min-fraction-digits": 2, "max-fraction-digits": 2 }], " m"],
      "text-offset": [0, 1.2] }, paint: { "text-color": stage, ...halo } });
  const damp = ["case", [">", ["get", "level"], 0], WET[3], [">=", ["get", "value"], 30], WET[2], [">=", ["get", "value"], 0.5], WET[1], WET[0]];
  add({ id: "gauges", type: "circle", source: "gauges", minzoom: 6, paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 2.5, 10, 5], "circle-color": damp, "circle-stroke-color": NIGHT, "circle-stroke-width": 1 } });
  add({ id: "gauge-labels", type: "symbol", source: "gauges", minzoom: 8.5, filter: [">=", ["get", "value"], 0.5], layout: { ...text(11), "text-field": ["concat", ["to-string", ["get", "value"]], " mm"], "text-offset": [0, 1.1] }, paint: { "text-color": damp, ...halo } });
  add({ id: "mesh", type: "circle", source: "mesh", minzoom: 6,
    paint: { "circle-radius": 3.5, "circle-color": MESH, "circle-stroke-color": NIGHT, "circle-stroke-width": 1 } });
  const size = ["interpolate", ["linear"], ["zoom"], 4, ["+", 3, ["*", 1.5, ["get", "severity"]]], 10, ["+", 6, ["*", 2, ["get", "severity"]]]];
  add({ id: "events", type: "circle", source: "events", layout: { "circle-sort-key": ["get", "severity"] },
    paint: { "circle-radius": size, "circle-color": bySeverity,
      "circle-opacity": ["match", ["get", "kind"], "news_violence", 0.35, ["aircraft_emergency", "aircraft_circling"], 0.15, 0.6],
      "circle-stroke-color": bySeverity, "circle-stroke-width": 1.2 } });
  map.addSource("ukraine", { type: "geojson", data: "/static/ukraine.json" });
  add({ id: "sirens", type: "fill", source: "ukraine", filter: ["in", ["get", "code"], ["literal", []]], paint: { "fill-color": ALERT, "fill-opacity": 0.3 } }, "water");
  add({ id: "sirens-edge", type: "line", source: "ukraine", filter: ["in", ["get", "code"], ["literal", []]], paint: { "line-color": ALERT, "line-width": 0.7, "line-opacity": 0.6 } }, "borders");
  add({ id: "airspace", type: "symbol", source: "airspace", layout: { ...text(11), "text-font": ["Noto Sans Bold"], "text-field": "⚠ EASA", "text-padding": 4 },
    paint: { "text-color": AIRSPACE, ...halo } });
  const pace = ["case", ["!", ["has", "ratio"]], FLOW[3], ["<", ["get", "ratio"], 0.6], FLOW[0], ["<", ["get", "ratio"], 0.8], FLOW[1], FLOW[2]];
  add({ id: "flow", type: "circle", source: "flow", minzoom: 6.5, layout: { "circle-sort-key": ["-", ["coalesce", ["get", "ratio"], 9]] },
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 7, 2, 12, 6], "circle-color": pace, "circle-stroke-color": NIGHT, "circle-stroke-width": 0.8 } });
  add({ id: "flow-labels", type: "symbol", source: "flow", minzoom: 10, filter: [">", ["get", "flow"], 0],
    layout: { ...text(11), "text-field": ["concat", ["to-string", ["get", "speed"]], " km/h"], "text-offset": ["case", ["==", ["get", "direction"], "positive"], ["literal", [0, -1.1]], ["literal", [0, 1.1]]] }, paint: { "text-color": pace, ...halo } });
  add({ id: "webcams", type: "symbol", source: "webcams", minzoom: 7, layout: { "icon-image": "webcam", "icon-padding": 0,
    "icon-size": ["interpolate", ["linear"], ["zoom"], 7, 0.45, 11, 0.85] } });
  add({ id: "cameras", type: "symbol", source: "cameras", minzoom: 7, layout: { "icon-image": "camera", "icon-padding": 0,
    "icon-size": ["interpolate", ["linear"], ["zoom"], 7, 0.45, 11, 0.85] } });
  for (const [id, colour] of Object.entries(EXTRA)) {
    const mine = (shape) => ["all", ["==", ["get", "layer"], id], ["==", ["geometry-type"], shape]];
    if (id === "wind_station") {
      add({ id: "x-wind_station", type: "line", source: "extra", filter: mine("LineString") }); // only to have the pair of names that every layer has
      add({ id: "x-wind_station-dot", type: "symbol", source: "extra", minzoom: 6, filter: [...mine("Point"), FROM_ZOOM], layout: { "icon-image": ["case", ["all", [">=", ["get", "kmh"], 2], ["!=", ["get", "from"], null]], "wind-arrow", "wind-none"], "icon-rotate": ["+", 180, ["coalesce", ["get", "from"], 0]], "icon-rotation-alignment": "map", "icon-allow-overlap": true, "icon-size": ["interpolate", ["linear"], ["get", "kmh"], 0, 0.55, 80, 1.5], ...text(12), "text-font": ["Noto Sans Bold"], "text-field": ["step", ["zoom"], "", 8, ["to-string", ["round", ["get", "kmh"]]]], "text-optional": true, "text-variable-anchor": ["left", "right", "top"], "text-radial-offset": 1 }, paint: { "text-color": "#eef4fc", ...halo } });
      continue;
    }
    if (id === "jam") {
      const tint = ["case", ["in", ["get", "what"], ["literal", ["works", "lane"]]], TONES.quiet, [">=", ["get", "minutes"], 10], TONES.bad, ["==", ["get", "what"], "jam"], TONES.mid, TONES.bad];
      add({ id: "x-jam", type: "line", source: "extra", filter: mine("LineString"), layout: { "line-cap": "round" }, paint: { "line-color": tint, "line-opacity": 0.85, "line-width": 4 } });
      add({ id: "x-jam-dot", type: "circle", source: "extra", minzoom: 7, filter: mine("Point"), paint: { "circle-radius": 5, "circle-color": tint, "circle-stroke-color": "#0b1220", "circle-stroke-width": 1.5 } });
      continue;
    }
    if (id === "thermometer") {
      add({ id: "x-thermometer", type: "line", source: "extra", filter: mine("LineString") });
      add({ id: "x-thermometer-dot", type: "circle", source: "extra", minzoom: 6, filter: [...mine("Point"), FROM_ZOOM], paint: { "circle-radius": 5, "circle-color": ["step", ["coalesce", ["get", "temp"], 0], "#8fb4ff", 0.05, "#7fd6ea", 10.05, "#7bdc9e", 20.05, "#ffc55c", 30.05, "#ff7a66"], "circle-stroke-color": NIGHT, "circle-stroke-width": 1.5 } });
      continue;
    }
    if (id === "electricity") {
      add({ id: "x-electricity", type: "line", source: "extra", filter: mine("LineString"), layout: { "line-cap": "round" }, paint: { "line-color": colour, "line-opacity": 0.8, "line-width": ["*", 5, ["get", "size"]] } });
      add({ id: "x-electricity-dot", type: "symbol", source: "extra", filter: mine("Point"), layout: { "icon-image": "flow-arrow", "icon-rotate": ["get", "turn"], "icon-rotation-alignment": "map", "icon-allow-overlap": true, "icon-size": ["get", "size"], ...text(13), "text-font": ["Noto Sans Bold"], "text-field": ["get", "label"], "text-variable-anchor": ["left", "right", "top"], "text-radial-offset": 1.4, "text-allow-overlap": true }, paint: { "text-color": "#eef4fc", ...halo } });
      continue;
    }
    add({ id: `x-${id}`, type: "fill", source: "extra", filter: mine("Polygon"), paint: { "fill-color": colour, "fill-opacity": id === "smoke" ? 0.35 : 0.14, "fill-outline-color": colour } });
    if (id === "overhead") { add({ id: "x-overhead-dot", type: "symbol", source: "extra", filter: mine("Point"), layout: { "icon-image": "plane-other", "icon-rotate": ["coalesce", ["get", "track"], 0], "icon-rotation-alignment": "map", "icon-allow-overlap": true, "icon-size": 0.8 } }); continue; }
    add({ id: `x-${id}-dot`, type: "circle", source: "extra", minzoom: id === "seveso" ? 7 : id === "fuel" ? 8.5 : id === "charging" ? 9 : 0, filter: id === "fuel" ? [...mine("Point"), ["!", ["has", "area"]]] : mine("Point"), paint: { "circle-radius": id === "charging" ? ["case", [">=", ["get", "kw"], 50], 6, 3.5] : ["case", ["has", "ring"], 9, ["match", ["coalesce", ["get", "what"], ""], ["mast", "exchange"], 3, 5]], "circle-color": id === "air_station" ? ["to-color", ["at", ["get", "level"], ["literal", AQI]]] : ["case", ["has", "ring"], "rgba(0,0,0,0)", colour], "circle-stroke-color": ["case", ["has", "ring"], colour, NIGHT], "circle-stroke-width": ["match", ["coalesce", ["get", "what"], ""], ["mast", "exchange"], 0.5, 1.5] } });
  }
  // Provinces: how far from the price of Italy, in cents.
  const apart = ["*", 100, ["-", ["get", "petrol"], ["get", "petrol_italy"]]], provinces = ["all", ["==", ["get", "layer"], "fuel"], ["has", "area"], ["has", "petrol"]];
  add({ id: "fuel-area", type: "circle", source: "extra", maxzoom: 8.5, filter: provinces, paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 4, 7, 9], "circle-color": ["interpolate", ["linear"], apart, -4, "#4f8fe8", 0, "#8a8f98", 4, "#e8862e"], "circle-stroke-color": NIGHT, "circle-stroke-width": 1.5 } });
  add({ id: "fuel-area-price", type: "symbol", source: "extra", minzoom: 6, maxzoom: 8.5, filter: provinces, layout: { ...text(12), "text-font": ["Noto Sans Bold"], "text-field": ["number-format", ["get", "petrol"], { "min-fraction-digits": 3, "max-fraction-digits": 3 }], "text-variable-anchor": ["left", "right", "top", "bottom"], "text-radial-offset": 0.9 }, paint: { "text-color": "#eef4fc", ...halo } });
  add({ id: "thermometer-label", type: "symbol", source: "extra", minzoom: 8, filter: ["==", ["get", "layer"], "thermometer"], layout: { ...text(12), "text-font": ["Noto Sans Bold"], "text-field": ["case", ["has", "temp"], ["concat", ["to-string", ["round", ["get", "temp"]]], "°"], ["concat", ["to-string", ["get", "snow"]], " cm"]], "text-variable-anchor": ["left", "right", "top", "bottom"], "text-radial-offset": 0.8 }, paint: { "text-color": "#eef4fc", ...halo } });
  add({ id: "fuel-price", type: "symbol", source: "extra", minzoom: 10.5, filter: ["all", ["==", ["get", "layer"], "fuel"], ["has", "petrol"], ["!", ["has", "area"]]], layout: { ...text(12), "text-font": ["Noto Sans Bold"], "text-field": ["number-format", ["get", "petrol"], { "min-fraction-digits": 3, "max-fraction-digits": 3 }], "text-variable-anchor": ["left", "right", "top", "bottom"], "text-radial-offset": 0.8, "symbol-sort-key": ["get", "petrol"] }, paint: { "text-color": "#eef4fc", ...halo } });
  add({ id: "probes", type: "circle", source: "probes", filter: ["!=", ["get", "state"], 3], paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 2, 10, 5.5], "circle-color": ["match", ["get", "state"], 0, "#6FDCA4", 2, SEVERITY[3], "#77828d"], "circle-stroke-color": NIGHT, "circle-stroke-width": 1 } });
  add({ id: "hubs", type: "circle", source: "probes", filter: ["==", ["get", "state"], 3], paint: { "circle-radius": 9, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": ["match", ["get", "level"], 0, "#e8edf2", 1, SEVERITY[1], SEVERITY[3]], "circle-stroke-width": 2 } });
  add({ id: "trains", type: "circle", source: "trains", minzoom: 6.5, paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 7, 4, 11, 7], "circle-color": NIGHT,
    "circle-stroke-color": ["match", ["get", "state"], 2, LATE[2], 1, LATE[1], LATE[0]], "circle-stroke-width": 3 } });
  for (const layer of trainLayers("running", "running", 7)) add(layer);
  add({ id: "running", type: "symbol", source: "running", minzoom: 7, filter: ["==", ["geometry-type"], "Point"], layout: { "icon-image": "clear", "icon-allow-overlap": true, "icon-ignore-placement": true,
    ...text(11), "text-field": ["step", ["zoom"], "", 10, ["concat", "to ", ["get", "to"]]], "text-optional": true, "text-variable-anchor": ["left", "right"], "text-radial-offset": 1.4 }, paint: { "text-color": "#eef4fc", ...halo } });
  const railColour = ["match", ["get", "mark"], "stopped", RAIL.stopped, RAIL.slowed];
  add({ id: "rail-line", type: "line", source: "rail", filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": railColour, "line-width": 2, "line-dasharray": [2, 2], "line-opacity": 0.8 } });
  add({ id: "rail", type: "symbol", source: "rail", filter: ["==", ["geometry-type"], "Point"], layout: { "icon-image": ["concat", "rail-", ["get", "mark"]], "icon-allow-overlap": true, "icon-size": ["interpolate", ["linear"], ["zoom"], 5, 0.8, 10, 1.2] } });
  add({ id: "roads", type: "symbol", source: "roads", layout: { "icon-image": ["concat", "road-", ["get", "mark"]], "icon-allow-overlap": true, "symbol-sort-key": ["get", "severity"],
    "icon-size": ["interpolate", ["linear"], ["zoom"], 5, ["match", ["get", "severity"], 0, 0.45, 0.7], 10, ["match", ["get", "severity"], 0, 0.8, 1.1]] } });
  add({ id: "lightning", type: "circle", source: "lightning", layout: { "circle-sort-key": ["-", ["get", "age"]] },
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, ["interpolate", ["linear"], ["get", "n"], 1, 1.6, 20, 3.5], 9, ["interpolate", ["linear"], ["get", "n"], 1, 5, 20, 11]],
      "circle-color": ["step", ["get", "age"], FLASH[0], 600, FLASH[1], 1800, FLASH[2]], "circle-opacity": ["step", ["get", "age"], 0.95, 600, 0.75, 1800, 0.45] } });
  add({ id: "fires", type: "symbol", source: "fires", layout: { "icon-image": ["case", ["to-boolean", ["get", "familiar"]], "heat-familiar", "heat-fresh"], "icon-allow-overlap": true, "icon-ignore-placement": true, "symbol-sort-key": ["get", "mw"],
    "icon-size": ["interpolate", ["linear"], ["sqrt", ["get", "mw"]], 0, 0.5, 5, 0.75, 20, 1.3] } });
  add({ id: "outages", type: "fill", source: "borders", filter: ["in", ["get", "code"], ["literal", []]],
    paint: { "fill-color": SEVERITY[1], "fill-opacity": 0.1 } }, "water");
  add({ id: "blind", type: "fill", source: "blind", minzoom: 5.5,
    paint: { "fill-color": "#000", "fill-opacity": 0.28, "fill-antialias": false } }, "borders");
  const marine = (id, layer, kind = id) => add({ id, source: "infrastructure", filter: ["==", ["get", "kind"], kind], ...layer }, "rings");
  const gone = ["match", ["get", "status"], ["not in use", "Not in use", "Abandoned", "Decommissioned", "Closed down", "Removed", "Dismantled", "Permanently shut down"], 0.25, 0.8];
  marine("military", { type: "fill", paint: { "fill-color": MARINE.military, "fill-opacity": 0.14 } });
  marine("military-edge", { type: "line", paint: { "line-color": MARINE.military, "line-width": 0.8, "line-opacity": 0.6 } }, "military");
  marine("wind", { type: "fill", paint: { "fill-color": MARINE.wind, "fill-opacity": ["*", gone, 0.5] } });
  marine("cable", { type: "line", paint: { "line-color": MARINE.cable, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.8, 9, 1.8], "line-opacity": 0.55 } });
  marine("surveyed", { type: "line", minzoom: 5, paint: { "line-color": MARINE.surveyed, "line-width": 1.2, "line-opacity": gone } });
  marine("pipeline", { type: "line", paint: { "line-color": MARINE.pipeline, "line-width": 1.2, "line-opacity": gone } });
  marine("landing", { type: "circle", minzoom: 6.5, paint: { "circle-radius": 3, "circle-color": NIGHT, "circle-stroke-color": MARINE.landing, "circle-stroke-width": 1.2 } });
  marine("platform", { type: "circle", minzoom: 5, paint: { "circle-radius": 3, "circle-color": MARINE.platform, "circle-opacity": gone } });
  marine("nuclear", { type: "circle", paint: { "circle-radius": 5, "circle-color": MARINE.nuclear, "circle-opacity": gone, "circle-stroke-color": NIGHT, "circle-stroke-width": 1.5 } });
  add({ id: "here", type: "line", source: "here", paint: { "line-color": "#4cc9ba", "line-width": 1.5, "line-opacity": 0.9 } });
  add({ id: "path", type: "line", source: "path", paint: { "line-color": "#e6e8eb", "line-width": 2, "line-opacity": 0.8 } });
  add({ id: "traffic", type: "circle", source: "traffic", minzoom: 4.5,
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 1.2, 9, 3.5], "circle-color": SHIPS.traffic[0],
      "circle-opacity": ["case", ["get", "still"], 0.45, 0.9] } });
  add({ id: "ships", type: "symbol", source: "ships", layout: { "icon-image": ["concat", "ship-", ["get", "why"]],
    "icon-rotate": ["coalesce", ["get", "cog"], 0], "icon-rotation-alignment": "map", "icon-allow-overlap": true,
    "symbol-sort-key": ["match", ["get", "why"], "listed", 3, "military", 2, 1],
    "icon-size": ["interpolate", ["linear"], ["zoom"], 4, 0.6, 9, 1] } });
  add({ id: "aircraft", type: "symbol", source: "aircraft", layout: { "icon-image": ["concat", ["case", ["has", "heli"], "heli-", "plane-"], ["get", "role"]],
    "icon-rotate": ["coalesce", ["get", "track"], 0], "icon-rotation-alignment": "map", "icon-allow-overlap": true,
    "icon-size": ["interpolate", ["linear"], ["zoom"], 4, 0.8, 9, 1.2] } });
  add({ id: "aircraft-labels", type: "symbol", source: "aircraft", minzoom: 6, layout: { ...text(11),
    "text-field": ["coalesce", ["get", "flight"], ""], "text-offset": [0, 1.4] }, paint: { "text-color": "#d5dade", ...halo } });

  add({ id: "weather", type: "symbol", source: "cities", layout: { ...text(13), "text-font": ["Noto Sans Bold"], "text-padding": 6,
    "text-field": ["format", ["concat", ["get", "name"], "\n"], { "font-scale": 0.95, "text-color": "#c0c7ce" },
      ["concat", ["to-string", ["round", ["get", "temp"]]], "°"], {},
      ["case", [">", ["coalesce", ["get", "rain"], 0], 0], ["concat", "\n", ["to-string", ["get", "rain"]], " mm"], ""], { "font-scale": 0.8, "text-color": "#7ab8ff" }],
    "symbol-sort-key": ["get", "order"] },
    paint: { "text-color": ["interpolate", ["linear"], ["get", "temp"], -10, "#8ab4ff", 5, "#cfe3ee", 18, "#ffe08a", 30, "#ff9a5c", 40, "#ff5c5c"], ...halo } });

  const clickable = ["fuel-area", "probes", "hubs", ...Object.keys(EXTRA).map((id) => `x-${id}-dot`), "aircraft", "ships", "events", "rail", "running", "running-edge", "trains", "roads", "fires", "lightning", "airspace", "mesh", "rivers", "gauges", "weather", "cameras", "webcams", "flow", "traffic", "nuclear", "platform", "landing", "pipeline", "surveyed", "cable", "wind", "military", "gnss", "sirens", "outages"]; // first found wins
  // The library closes the open card before the click arrives here, so remember if there was one.
  let waiting, openBefore = false;
  map.getCanvas().addEventListener("pointerdown", () => { openBefore = Boolean(popup?.isOpen()); }, true);
  map.on("dblclick", () => clearTimeout(waiting)); // it was a zoom
  map.on("click", (e) => {
    const near = [[e.point.x - 4, e.point.y - 4], [e.point.x + 4, e.point.y + 4]]; // small marks, big fingers
    const found = map.queryRenderedFeatures(near, { layers: clickable });
    const f = clickable.map((id) => found.find((x) => x.layer.id === id)).find(Boolean);
    clearTimeout(waiting);
    if (!f) {
      // Empty map: the first click closes an open card, the next one asks about the place.
      if (!openBefore) waiting = setTimeout(() => openHere(e.lngLat), 260);
      return;
    }
    const at = f.geometry.type === "Point" ? f.geometry.coordinates : e.lngLat;
    if (f.layer.id === "sirens") openFeature("sirens", alerts.get(f.properties.code), at);
    else openFeature(f.layer.id === "outages" ? "countries" : f.source, f.properties, at);
  });
  map.on("mousemove", (e) => {
    map.getCanvas().style.cursor = map.queryRenderedFeatures(e.point, { layers: clickable }).length ? "pointer" : "";
  });
}

// ---- roads: what still holds at the moment shown ----
function roadsNow() {
  const at = state.at || now();
  return state.events.filter(({ properties: p }) => p.kind === "road" && p.ts <= at && (p.end ? p.end > at : at - p.ts <= 3 * 3600))
    .map((f) => ({ ...f, properties: { ...f.properties, where: f.geometry.coordinates.join(),
      mark: f.properties.closed && f.properties.what !== "cleared" ? "closed" : ROAD[f.properties.what] ? f.properties.what : "other" } }));
}

// ---- trains on their way: placed by the clock between two stops ----
const moving = { ways: [], trains: [] };
const whereIs = (train, at) => trainAt(train, moving.ways, at);
function moveTrains() {
  if (document.hidden || state.at || !shown("running") || map.getZoom() < 7) return;
  const at = now();
  map.getSource("running")?.setData(fc(moving.trains.flatMap((t) => {
    const point = whereIs(t, at), properties = { n: t.n, kind: t.kind, to: t.to, late: t.late, state: ["ok", "mid", "bad"].indexOf(lateTone(t.late)) };
    return point ? [{ type: "Feature", geometry: { type: "Point", coordinates: point }, properties }, ...trainFeatures(t, moving.ways, at, map.getZoom(), properties)] : [];
  })));
}

// ---- railways: the notices still open at the moment shown ----
function railNow() {
  const at = state.at || now();
  return state.events.filter(({ properties: p }) => p.kind === "rail" && p.ts <= at && (p.over ? p.end > at : at - p.ts <= 86400));
}
const railMarks = () => railNow().filter((f) => f.geometry).flatMap((f) => {
  const properties = { ...f.properties, mark: f.properties.stopped ? "stopped" : "slowed" }, path = nested(f.properties.path);
  return [{ ...f, properties }, ...(path ? [{ type: "Feature", properties, geometry: { type: "LineString", coordinates: path } }] : [])];
});

// ---- drawing the data ----
const counts = {}, baseFilter = {};
const muted = (layer) => (layer.legend || []).filter(([name]) => state.muted.has(`${layer.id}/${name}`));
// Hides the marks of the legend lines that are switched off.
function filterMarks() {
  for (const layer of LAYERS) {
    if (!layer.map || (!layer.legend && !ODD[layer.id])) continue;
    const tests = muted(layer).map((line) => line[2]), level = shown(layer.id);
    if (level === "odd" && ODD[layer.id]) tests.push(["!=", ["get", "odd"], true]);
    if (level === "odd" && layer.id === "running") tests.push(["!", has("state", 2)]);
    for (const id of [...layer.map, ...(layer.id === "aircraft" ? ["aircraft-labels"] : [])]) {
      if (id === "trails") {
        // A trail knows only whose it is.
        const roles = new Set(tests.flatMap((t) => t[2][1]));
        const gone = state.planes.filter((f) => roles.has(f.properties.role)).map((f) => f.properties.entity);
        map.setFilter(id, gone.length ? ["!", has("entity", ...gone)] : null);
        continue;
      }
      if (!(id in baseFilter)) baseFilter[id] = map.getFilter(id) || null;
      const keep = ["!", ["any", ...tests]];
      map.setFilter(id, !tests.length ? baseFilter[id] : baseFilter[id] ? ["all", baseFilter[id], keep] : keep);
    }
  }
}
function applyLayers() {
  filterMarks();
  for (const layer of LAYERS) {
    for (const id of [...(layer.map || []), ...(layer.id === "aircraft" ? ["aircraft-labels"] : [])]) {
      if (id === "radar") continue; // drawRadar decides, from the age of the picture
      const hidden = !shown(layer.id) || (state.at && LIVE_ONLY.has(layer.id));
      map.setLayoutProperty(id, "visibility", hidden ? "none" : "visible");
    }
  }
  const wanted = (f) => { const layer = layerOf(f.properties.kind); return !state.off.has(layer) && (shown(layer) !== "odd" || unusual(f)); };
  const visible = state.events.filter((f) => wanted(f) && (!state.at || f.properties.ts <= state.at));
  const drawn = (f, layer) => shown(layer) === "all" || (shown(layer) === "odd" && unusual(f));
  map.getSource("events").setData(fc(visible.filter((f) => f.geometry && !DRAWN_ELSEWHERE.has(f.properties.kind) && drawn(f, layerOf(f.properties.kind)))));
  const ongoing = new Set(), past = new Set(); // countries with an outage: strong while it lasts, faint afterwards
  for (const { properties: p } of visible) if (p.kind === "internet_outage" && p.severity) (p.ongoing && !state.at ? ongoing : past).add(p.country);
  map.setFilter("outages", ["in", ["get", "code"], ["literal", [...ongoing, ...past]]]);
  map.setPaintProperty("outages", "fill-opacity", ["case", ["in", ["get", "code"], ["literal", [...ongoing]]], 0.4, 0.12]);
  map.setPaintProperty("outages", "fill-color", ["case", ["in", ["get", "code"], ["literal", [...ongoing]]], SEVERITY[2], SEVERITY[1]]);
  map.getSource("rail").setData(fc(railMarks().filter((f) => drawn(f, "rail"))));
  map.getSource("roads").setData(fc(roadsNow().filter((f) => drawn(f, "roads"))));
  drawFeed(visible);
  drawCounts();
  drawWind();
  drawEnergy();
  drawWeek();
  drawSituations();
  drawZones();
  drawRadar();
  drawClouds();
  drawPanel();
}

function drawStrikes(list) {
  $("strikes").hidden = !list.length;
  if (!list.length) return;
  const at = state.at || now(), today = list.filter((p) => p.start <= at).length, next = list.find((p) => p.start > at);
  $("strikes-title").textContent = today ? `Strikes: ${today} now, ${list.length - today} ahead` : `Strikes ahead: ${list.length}, first ${new Date(next.start * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" })}`;
  $("strikes-list").replaceChildren(...list.map(strikeRow));
}
// Too far for the list. A grave event is listed from anywhere; a closed road or line, however serious, only matters nearby.
function isAway({ geometry, properties: p }, reach) {
  if (p.severity >= (p.kind === "road" || p.kind === "rail" ? 3 : 2)) return false;
  if (p.kind === "internet_outage") return p.country !== "IT"; // its point is only the middle of a country
  if (p.kind === "rail") return !(p.km <= reach); // from the nearest station named; unknown is far
  return Boolean(geometry) && km(home, geometry.coordinates) > reach;
}
function drawFeed(events) {
  // The same outage comes back many times a day: one row, with how often.
  const groups = new Map(), away = new Set(), reach = state.near[state.view] ?? 0;
  const strikes = events.filter((f) => f.properties.kind === "strike" && f.properties.end > (state.at || now())).map((f) => f.properties).sort((a, b) => a.start - b.start);
  drawStrikes(strikes);
  for (const f of events) {
    if (f.properties.kind === "strike") continue; // they have a list of their own
    const p = f.properties, key = p.kind === "internet_outage" ? p.title : `${p.source} ${p.uid}`;
    if (state.serious && p.severity < 2) continue;
    if (p.kind === "road" && !p.severity) continue; // queues and works stay on the map only
    if (reach && isAway(f, reach)) { away.add(key); continue; }
    if (groups.has(key)) groups.get(key).times++; else groups.set(key, { f, times: 1 });
  }
  const list = [...groups.values()].slice(0, 200);
  const items = list.map(({ f, times }) => {
    const p = f.properties, at = f.geometry?.coordinates;
    const where = at && p.kind !== "internet_outage" ? ` · ${Math.round(km(home, at))} km from home` : "";
    const button = el("button", { className: `s${p.severity}` },
      el("span", { className: "title" }, el("span", { textContent: p.title })),
      el("small", { textContent: ago(p.ts) + (times > 1 ? ` · ${times} times` : "") + where, title: time(p.ts) }));
    button.onclick = () => {
      if (!at) return;
      if (innerWidth <= 700) setPanel(true);
      map.flyTo({ center: at, zoom: Math.max(map.getZoom(), p.kind === "internet_outage" ? 4.5 : 8), duration: 900 });
      const content = describe.events(p);
      show(at, content); spot(at, content);
      drawPath(p);
    };
    return el("li", {}, button);
  });
  $("event-count").textContent = groups.size || "";
  $("feed").replaceChildren(...(items.length ? items
    : [el("li", { className: "empty", textContent: "No events in this time window." })]),
  el("li", { className: "empty", textContent: `${away.size ? `${away.size} farther away not listed. ` : ""}Events come from the layers that are on.` }));
  $("near").value = String(reach);
}

const oddCounts = {}; // how many marks of each layer are out of the ordinary
// Bulletins of roads and railways end; the other events stay for the whole window.
const happening = (id) => (id === "roads" ? roadsNow() : id === "rail" ? railNow() : state.events.filter((f) => layerOf(f.properties.kind) === id));
function drawCounts() {
  for (const layer of LAYERS) {
    const node = $(`count-${layer.id}`);
    if (node.classList.contains("silent") || node.textContent === "waiting") continue; // said by drawStates
    const odd = shown(layer.id) === "odd" && !(state.at && LIVE_ONLY.has(layer.id));
    node.textContent = (odd ? oddCounts[layer.id] ?? (layer.kind ? happening(layer.id).filter(unusual).length : counts[layer.id]) : counts[layer.id]) ?? "";
  }
}
// "0" must mean "looked and found nothing", never "has not looked yet".
const SOURCES = { radar: "arpa_radar", aircraft: ["adsb_area", "adsb_military"], circling: "adsb_area", fires: ["fires", "fires_now"], sirens: "sirens", airspace: "easa_airspace", lightning: "lightning", storm: "storm_cells", fog: "fog", clouds: "clouds", roads: "roads", rail: "rail", running: "trains", trains: "trains", strikes: "strikes", flow: "road_flow", cameras: ["cameras", "my_webcams"], webcams: "webcams", ships: "openwaters_ais", traffic: "openwaters_ais", gnss: "adsb_area",
  quake: ["ingv", "emsc"], alert: "dpc_bulletin", grid: "grid", outage: "ioda", space: "noaa_scales", news: "gdelt", rivers: ["arpa_rivers", "omirl", "emilia_rivers", "lombardy_rivers"], weather: "weather", wind: "wind", gauges: ["arpa_rain", "national_stations"], air: "air", cables: "infrastructure", energy: "infrastructure", ranges: "infrastructure", nuclear: "infrastructure", mesh: "meshmonitor", emergency: "adsb_area", line: ["home_line", "networks", "cf_radar"], probes: ["atlas", "exchanges"], online: "services", cyber: "cyber", sigmet: "sigmet", navarea: "navarea", travel: "travel_advice", telecom: "telecom", overhead: "overhead", power_cut: "power_cuts", meteoalarm: "meteoalarm", disaster: "emergencies", seveso: "seveso", electricity: "entsoe", plant: "plants", fuel: "fuel", air_station: ["air_measured", "air_piedmont"], charging: "charging", thermometer: ["national_stations", "thermometers", "arpa_stations"], smoke: ["fires", "wind"], jam: "tomtom", wind_station: ["wind_measured", "national_stations"], slides: "slide_zones", flood: "flood_zones", flood_seen: "flood_seen" };
const every = (s) => (s < 5400 ? `${Math.round(s / 60)} min` : s < 2 * 86400 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} days`);
// How old the data are. The date of the last earthquake or notice says nothing, so there it is when the source was asked.
function drawAge(layer, list) {
  const age = $(`age-${layer.id}`), asked = ["quake", "rail"].includes(layer.id), moment = (s) => (asked ? s.last_ok : Math.min(s.data_ts ?? s.last_ok, now()));
  const times = list.filter((s) => s.last_ok).map(moment);
  age.textContent = times.length ? `${asked ? "checked" : "data"} ${ago(Math.max(...times)).replace(/^now$/, "just now")}` : "no data yet";
  age.classList.toggle("old", list.every((s) => s.state !== "ok"));
  $(`sources-${layer.id}`).replaceChildren(...list.map((s) => el("li", {}, el("b", { textContent: s.attribution }),
    el("span", { textContent: s.last_ok ? `${s.data_ts && !asked ? `Data of ${time(s.data_ts)}. ` : ""}Read ${time(s.last_ok)}, every ${every(s.interval)}.` : `Never read. Asked every ${every(s.interval)}.` }))));
}
function drawStates(sources) {
  const by = Object.fromEntries(sources.map((s) => [s.source, s]));
  // A list that comes with the program, about Italy: shown where the other Italian lists are.
  if (by.flood_zones) by.seveso = { source: "seveso", state: "ok", attribution: "Ministry of the Environment and ISPRA, inventory of December 2026", data_ts: 1798502400, last_ok: 1798502400, interval: 365 * 86400 };
  for (const layer of LAYERS) {
    const list = [SOURCES[layer.id]].flat().map((n) => by[n]).filter(Boolean);
    // Several sources behind one layer: it answers as long as one of them does.
    const s = list.find((x) => x.state === "ok") || list[0], count = $(`count-${layer.id}`);
    $(`layer-${layer.id}`).hidden = !s; // the source is switched off
    drawAge(layer, list);
    count.classList.toggle("silent", s?.state === "blind");
    if (s?.state === "starting") { count.textContent = "waiting"; count.title = "Not asked yet"; }
    else if (s?.state === "blind") { count.textContent = "no answer"; count.title = s.error || ""; }
    else count.title = s?.last_ok ? `Asked ${ago(s.last_ok)}` : "";
  }
}

function drawHealth(sources) {
  const down = (s) => sources.filter((x) => x.state === s).length;
  const blind = down("blind"), stale = down("stale"), ok = down("ok");
  const link = $("pages").querySelector('a[href="/status"]');
  link.textContent = `${IT ? "Fonti" : "Sources"} ${ok}/${sources.length}`; link.classList.toggle("ill", blind + stale > 0); $("health").className = blind ? "blind" : stale ? "stale" : ok ? "ok" : "";
  link.title = sources.filter((s) => s.state !== "ok").map((s) => `${s.source}: ${s.state}`).join("\n") || "All sources answer";
}

// TomTom counts every request and lets nobody keep the answers: asked only while the layer is on.
const NONE = fc([]);
let queued = { at: 0, doc: NONE };
async function queues() {
  if (!config.traffic || document.hidden || !shown("jam")) return NONE;
  if (Date.now() - queued.at > 295_000) queued = { at: Date.now(), doc: await get("/api/live/traffic").catch(() => NONE) };
  return queued.doc;
}
let lastGood = null, loading = 0;
async function refresh() {
  if (state.at) return; // the past does not change
  const run = ++loading, t = Math.floor(now()), since = t - state.hours * 3600;
  try {
    const [status, events, tracks, trails, cells, stations, fleet, nodes, cities, close, closeTrails, fires, sirens, airspace, lightning, flow, roadCameras, webcams, ownWebcams, trains, onTheWay, atlas, networks, exchanges, line, ...extra] = await Promise.all([
      get("/api/status"), get(`/api/events?since=${since}&limit=5000`), get(`/api/tracks?since=${t - LIVE}&source=adsb_military`),
      get(`/api/trails?since=${since}&source=adsb_military`), get(`/api/cells?since=${since}`), get("/api/stations"), get("/api/ships"), get(`/api/tracks?since=${t - 6 * 3600}&source=meshmonitor`), get("/api/cities"),
      get(`/api/tracks?since=${t - LIVE}&source=adsb_area`), get(`/api/trails?since=${since}&source=adsb_area`),
      hot(), get("/api/now/sirens"), get("/api/now/easa_airspace"), get("/api/lightning"), get("/api/now/road_flow"), get("/api/now/cameras"), get("/api/now/webcams"), get("/api/now/my_webcams"), get("/api/now/trains"), get("/api/trains"), get("/api/now/atlas"), get("/api/now/networks"), get("/api/now/exchanges"), get("/api/now/home_line"), get("/api/now/sigmet"), get("/api/now/navarea"), get("/api/now/travel_advice"), get("/api/now/telecom"), get("/api/now/overhead"), get("/api/now/power_cuts"), get("/api/now/meteoalarm"), get("/api/now/emergencies"), get("/static/seveso.json").then(plants), get("/api/now/entsoe").then(flows), get("/api/now/plants").then((doc) => ({ features: doc.features.filter((f) => f.properties.town && f.properties.state === "now") })), get("/api/now/fuel"), get("/api/now/air_measured"), get("/api/now/wind_measured"), get("/api/now/thermometers"), get("/api/now/arpa_stations"), get("/api/now/national_stations").then((doc) => ({ features: [...thinned(doc.features.filter((f) => f.properties.temp != null || f.properties.snow != null)), ...thinned(doc.features.filter((f) => f.properties.kmh != null)).map((f) => ({ ...f, properties: { ...f.properties, layer: "wind_station" } }))] })), get("/api/smoke"), get("/api/now/storm_cells").then(storms), get("/api/now/air_piedmont"), get("/api/now/charging"), queues()]);
    const cameras = { features: [...roadCameras.features, ...ownWebcams.features] };
    cities.features.forEach((f, i) => { f.properties.order = km(home, f.geometry.coordinates); });
    if (run !== loading || state.at) return; // a newer request has started, or the clock was moved back
    const from = (source, max) => tracks.features.filter((f) => f.properties.source === source && t - f.properties.ts <= max);
    const latest = new Map(); // both sources can see the same aircraft: keep the newer position
    for (const f of [...from("adsb_military", LIVE), ...close.features]) {
      const { entity, ts } = f.properties;
      if (!(latest.get(entity)?.properties.ts >= ts)) latest.set(entity, f);
    }
    const aircraft = [...latest.values()], mesh = nodes.features;
    const afloat = fleet.features.filter((f) => t - f.properties.ts <= 2 * LIVE);
    const ships = afloat.filter((f) => f.properties.why !== "traffic"), traffic = afloat.filter((f) => f.properties.why === "traffic");
    const rivers = stations.features.filter((f) => f.properties.kind === "level_m");
    const gauges = stations.features.filter((f) => f.properties.kind === "rain_24h_mm").map((f) => ({ ...f, properties: { ...f.properties, level: f.properties.level || 0 } }));
    const wettest = gauges.reduce((m, f) => Math.max(m, f.properties.value), 0);
    
    const over = rivers.filter((f) => f.properties.over > 0).length;
    const gnss = cells.features.filter(({ properties: p }) => p.level > 0);
    state.events = events.features;
    for (const [id, data] of Object.entries({ aircraft, ships, traffic, cities: cities.features, mesh, rivers, gauges, gnss, fires: fires.features.filter((f) => t - f.properties.ts <= 86400 + 5400), airspace: airspace.features, flow: flow.features, cameras: cameras.features, webcams: webcams.features, trains: trains.features, extra: extraMarks(extra.flatMap((d) => d.features)), probes: netMarks(atlas.features, networks.features, exchanges.features), trails: [...trails.features, ...closeTrails.features] })) {
      const features = id === "extra" ? data.flatMap((f) => tagged(f.properties.layer, [f])) : tagged(id, data);
      if (ODD[id]) oddCounts[id] = features.filter((f) => f.properties.odd).length;
      map.getSource(id).setData(fc(features));
    }
    for (const id of ["plant", "power_cut", "meteoalarm", "disaster", "fuel", "air_station", "wind_station", "smoke", "storm"]) oddCounts[id] = extra.flatMap((d) => d.features).filter((f) => f.properties.layer === id && ODD[id](f)).length;
    drawSirens(sirens.features.map((f) => f.properties).filter((p) => t - p.ts <= 1800));
    state.rivers = rivers;
    state.planes = aircraft;
    state.cameras = [...cameras.features, ...webcams.features];
    Object.assign(counts, { cameras: cameras.features.length, webcams: webcams.features.length });
    state.fires = fires.features;
    Object.assign(counts, { aircraft: aircraft.length, ships: ships.length, traffic: traffic.length, mesh: mesh.length, rivers: over ? `${over} high of ${rivers.length}` : rivers.length, weather: cities.features.length, gnss: gnss.length, gauges: wettest ? `up to ${wettest} mm` : gauges.length ? "dry" : 0 });
    for (const layer of LAYERS) if (layer.kind && layer.id !== "grid") counts[layer.id] = 0;
    for (const f of state.events) if (!["grid_frequency", "power_missing", "power_odd", "plant_down", "fuel_jump", "air_peak", "strong_wind"].includes(f.properties.kind)) counts[layerOf(f.properties.kind)]++;
    const own = line.features[0]?.properties, low = networks.features.filter((f) => f.properties.level).length;
    if (own) counts.line = `${own.up ? `${Math.round(own.ms)} ms` : "line down"}${low ? `, ${low} low` : ""}`;
    for (const id of Object.keys(EXTRA)) counts[id] = extra.flatMap((d) => d.features).filter((f) => f.properties.layer === id).length;
    counts.electricity = state.italy && now() - state.italy.ts < 6 * 3600 ? `${(state.italy.load / 1000).toFixed(1)} GW` : ""; counts.fuel = extra.flatMap((d) => d.features).filter((f) => f.properties.layer === "fuel" && !f.properties.area).length;
    oddCounts.electricity = state.events.filter((f) => ["power_missing", "power_odd"].includes(f.properties.kind) && now() - f.properties.ts < 6 * 3600).length;
    drawZones();
    counts.probes = `${atlas.features.filter((f) => f.properties.on).length} on`;
    counts.lightning = drawLightning(lightning.flashes, t);
    counts.roads = roadsNow().length;
    counts.rail = railNow().length || "running";
    Object.assign(moving, onTheWay); moveTrains();
    counts.running = moving.trains.filter((x) => whereIs(x, t)).length;
    oddCounts.running = moving.trains.filter((x) => lateTone(x.late) === "bad" && whereIs(x, t)).length;
    const held = new Map(trains.features.flatMap((f) => (nested(f.properties.trains) || []).map((x) => [x.n, x])));
    const behind = [...held.values()].filter((x) => x.cancelled || x.late >= 15).length;
    counts.trains = behind ? `${behind} late of ${held.size}` : held.size;
    counts.strikes = state.events.filter((f) => f.properties.kind === "strike" && f.properties.end > t).length;
    const slow = flow.features.filter((f) => f.properties.ratio < 0.6 && f.properties.flow > 0).length;
    counts.flow = slow ? `${slow} slow of ${flow.features.length}` : flow.features.length;
    Object.assign(counts, { fires: fires.features.length, sirens: [...alerts.values()].filter((p) => p.whole && !p.always && p.level !== "yellow").length, airspace: airspace.features.length });
    if (!marineLoaded) await loadMarine().catch((error) => console.warn(error));
    for (const layer of LAYERS) { const node = $(`count-${layer.id}`); node.textContent = ""; node.classList.remove("silent"); }
    applyLayers(); drawStates(status.sources); drawHealth(status.sources);
    await Promise.all([refreshRadar(), refreshAir(), refreshClouds(), refreshGrid(status.sources)]);
    drawPanel();
    lastGood = Date.now();
    $("offline").hidden = true;
  } catch (error) {
    if (run !== loading) return;
    console.warn(error);
    $("offline").textContent = `Chainhome does not answer. ${lastGood
      ? `What you see is from ${new Date(lastGood).toLocaleTimeString()}.` : "Nothing could be loaded."}`;
    $("offline").hidden = false;
  }
}

// Everything out of reach of the radars: a large rectangle with their joined circles cut out.
function unseen(sites) {
  const inside = (p, s) => km(p, s.point) < s.range_km - 0.5;
  const edge = sites.flatMap((s) => circle(s.point, s.range_km).slice(1).filter((p) => !sites.some((o) => o !== s && inside(p, o))));
  const mid = [0, 1].map((i) => sites.reduce((sum, s) => sum + s.point[i], 0) / sites.length);
  edge.sort((a, b) => Math.atan2(a[1] - mid[1], a[0] - mid[0]) - Math.atan2(b[1] - mid[1], b[0] - mid[0]));
  return { type: "Feature", properties: {}, geometry: { type: "Polygon",
    coordinates: [[[-40, 20], [70, 20], [70, 80], [-40, 80], [-40, 20]], [...edge, edge[0]].reverse()] } };
}

// ---- air pollution: one picture for each substance ----
const air = { doc: null };
async function refreshAir() {
  air.doc = await get("/api/air");
  if (air.doc.active) drawAir();
}
function drawAir() {
  const { doc } = air, key = doc.substances[state.air] ? state.air : "pm2_5", s = doc.substances[key];
  const box = $("air-box");
  const choice = el("select", { ariaLabel: "Substance" }, ...Object.entries(doc.substances).map(([k, v]) => el("option", { value: k, textContent: v.name, selected: k === key })));
  choice.onchange = () => { state.air = choice.value; save(); drawAir(); };
  const scale = el("div", { className: "scale", title: "European Air Quality Index" }, ...s.limits.map((limit, i) => {
    const bar = el("i"); bar.style.background = doc.colours[i];
    return el("span", { title: doc.words[i] }, bar, String(limit));
  }));
  const level = s.home == null ? -1 : s.limits.findLastIndex((l) => s.home >= l);
  box.replaceChildren(el("div", { className: "row" }, choice, el("span", { textContent: level < 0 ? "" : `Home: ${s.home} ${s.unit}, ${doc.words[level]}` })), scale);
  map.getSource("air").updateImage({ url: s.url, coordinates: doc.corners });
}

// ---- the power grid: a number and a line, with nothing to put on the map ----
async function refreshGrid(sources) {
  if (!sources.some((s) => s.source === "grid" && s.last_ok)) return;
  const { values } = await get(`/api/samples?source=grid&series=mean&since=${Math.floor(now()) - 6 * 3600}`), last = values.at(-1);
  if (!last || $("count-grid").classList.contains("silent")) return;
  $("count-grid").textContent = counts.grid = `${last[1].toFixed(2)} Hz`;
  if (values.length < 3) return;
  const W = 260, H = 70, half = Math.max(0.06, ...values.map(([, v]) => Math.abs(v - 50))) * 1.1, t0 = values[0][0];
  const x = (t) => (t - t0) / (last[0] - t0) * W, y = (v) => H / 2 - (v - 50) / half * H / 2, ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg"); svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", "Grid frequency, last six hours at most");
  const line = (d, stroke, dash) => { const p = document.createElementNS(ns, "path"); for (const [k, v] of Object.entries({ d, stroke, fill: "none", "stroke-width": dash ? 1 : 1.5, "stroke-dasharray": dash || "none" })) p.setAttribute(k, v); svg.append(p); };
  for (const v of [49.95, 50.05]) line(`M0 ${y(v)}H${W}`, SEVERITY[1], "4 3");
  line(values.map(([t, v], i) => `${i && t - values[i - 1][0] < 600 ? "L" : "M"}${x(t).toFixed(1)} ${y(v).toFixed(1)}`).join(""), "#ffd27a");
  const hours = Math.round((last[0] - t0) / 360) / 10;
  $("grid-box").replaceChildren(svg, el("p", { textContent: `Last ${hours} hours. Dashed: the normal band, 49.95 to 50.05 Hz.` }));
}

// ---- alerts in Ukraine: which regions, and how much of each ----
const alerts = new Map();
function drawSirens(list) {
  alerts.clear();
  for (const p of list) alerts.set(p.code = p.entity, p);
  const all = ["in", ["get", "code"], ["literal", [...alerts.keys()]]], some = (test) => ["in", ["get", "code"], ["literal", list.filter(test).map((p) => p.code)]];
  map.setFilter("sirens", all); map.setFilter("sirens-edge", all);
  map.setPaintProperty("sirens", "fill-opacity", ["case", some((p) => p.always), 0.1, some((p) => !p.whole || p.level === "yellow"), 0.16, 0.4]);
}

// ---- cables and the like: they change once a week, so they load once ----
async function loadMarine() {
  const doc = await get("/api/infrastructure"), n = {};
  map.getSource("infrastructure").setData(doc);
  for (const f of doc.features) n[f.properties.kind] = (n[f.properties.kind] || 0) + 1;
  marineLoaded = doc.features.length > 0;
  Object.assign(counts, { cables: n.cable, energy: (n.pipeline || 0) + (n.platform || 0) + (n.wind || 0), ranges: n.military, nuclear: n.nuclear });
}
let marineLoaded = false;

// ---- weather radar: the picture of the moment shown ----
const RADAR_OLD = 45 * 60; // Chainhome fetches every 10 minutes, so 20 minutes is normal
const radar = { frames: [], sites: {}, active: false, hours: 0 };
async function refreshRadar(hours = 1) {
  const doc = await get(`/api/radar?hours=${Math.min(hours, 24)}`);
  if (!doc.active) return;
  Object.assign(radar, { active: true, frames: doc.frames, corners: doc.corners, sites: doc.sites });
  if (!$("scale").children.length) {
    $("scale").append(...doc.scale.map(([limit, color]) => {
      const bar = el("i"); bar.style.background = color;
      return el("span", {}, bar, String(limit));
    }));
    map.getSource("blind").setData(unseen(Object.values(doc.sites)));
    map.getSource("radar-reach").setData(fc(Object.values(doc.sites).map((s) => (
      { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: circle(s.point, s.range_km) } }))));
  }
  drawRadar();
}
// ---- situations: what the engine makes of all the layers, beside the "Alert" view ----
const say = speak(IT);
let going = null, shut = false;
async function drawSituations() {
  const on = state.view === "alert" && !state.at;
  if (!on) { going?.remove(); going = null; return; }
  const doc = await get("/api/situations").catch(() => null);
  if (!doc || state.view !== "alert" || state.at) return;
  if (!going) { going = el("section", { id: "situations-box", className: "side-box", ariaLabel: "Situations" }); $("map").append(going); }
  const fold = el("button", { className: "more", textContent: shut ? "Show" : "Hide", ariaExpanded: String(!shut) }); fold.onclick = () => { shut = !shut; drawSituations(); };
  const paint = { ok: TONES.ok, mid: TONES.mid, bad: TONES.bad, quiet: TONES.quiet }, line = (s) => {
    const row = el("button", { className: "sit" }, el("i"), el("span", {}, el("b", { textContent: say.title(s) }), el("small", { textContent: [say.detail(s), s.fading ? "no new sign" : say.sure(s).toLowerCase(), `gravity ${s.level} of 4`].filter(Boolean).join(" · ") })));
    row.firstChild.style.background = paint[say.tone(s)];
    row.onclick = () => { const at = [s.lon, s.lat]; map.easeTo({ center: at, zoom: Math.max(map.getZoom(), s.kind === "tension" ? 4 : 9) }); show(at, situationCard(s)); };
    return row;
  };
  going.replaceChildren(el("div", { className: "top" }, el("h2", { textContent: `House: ${say.house(doc.house).toLowerCase()}` }), fold), ...(shut ? [] : [...doc.open.map(line), doc.blind.length ? el("p", { className: "odd", textContent: `Blind now: ${doc.blind.map(say.source).join(", ")}` }) : ""]));
}
function situationCard(s) {
  const proofs = s.proofs.map(say.proof), side = (n, sign) => proofs.filter((p) => p.side === n).map((p) => `${sign} ${p.text} (${p.source}, ${p.at})`);
  return { title: say.title(s), tag: [{ mid: TONES.mid, bad: TONES.bad, quiet: TONES.quiet }[say.tone(s)], say.detail(s) || say.level(s)], rows: [["Certainty", say.sure(s)], ["Gravity", `${s.level} of 4, ${say.level(s)}`], ["For the house", `${s.house} of 3`], ["First sign", say.when(s.start)], ["Last sign", say.when(s.seen)]],
    notes: [...side(1, "+"), ...side(-1, "−"), ...side(0, "i"), say.advice(s)].filter(Boolean), links: proofs.filter((p) => p.url).slice(0, 3).map((p) => [p.source, p.url]) };
}
// ---- energy: what the map cannot say, in a box of charts beside it ----
let energy = null, folded = false;
async function drawEnergy() {
  const on = state.view === "energy" && !state.at;
  if (!on) { energy?.remove(); energy = null; return; }
  const doc = await get("/api/energy").catch(() => null);
  if (!doc || state.view !== "energy" || state.at) return;
  if (!energy) { energy = el("section", { id: "energy-box", className: "side-box", ariaLabel: "Energy" }); $("map").append(energy); }
  const p = state.italy, fresh = p && now() - p.ts < 6 * 3600, power = doc.entsoe || {}, fuel = doc.fuel || {}, gw = (v) => (v / 1000).toFixed(0), hour = (t) => new Date(t * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }), since = now() - 86400;
  const prices = hourly(power["price/north"] || [], new Date().setHours(0, 0, 0, 0) / 1000), low = cheapest(prices, now());
  const strange = state.events.filter(({ properties: e }) => ["power_missing", "power_odd", "fuel_jump"].includes(e.kind) && now() - e.ts < 86400);
  const fold = el("button", { className: "more", textContent: folded ? "Show" : "Hide", ariaExpanded: String(!folded) }); fold.onclick = () => { folded = !folded; drawEnergy(); };
  energy.replaceChildren(el("div", { className: "top" }, el("h2", { textContent: fresh ? `Italy uses ${(p.load / 1000).toFixed(1)} GW` : "Energy" }), fold), ...(folded ? [] : [
    ...strange.map((f) => el("p", { className: "odd", textContent: f.properties.title })),
    ...(fresh ? [] : [el("p", { textContent: doc.entsoe ? "ENTSO-E has no recent figures." : "Electricity needs the free token of ENTSO-E." })]),
    lineChart({ title: "Demand, last 24 hours, GW", lines: [{ name: "Used", colour: BLUE, values: (power.load || []).filter(([t]) => t >= since) }, { name: "Forecast", colour: GREY, dash: true, values: (power.plan || []).filter(([t]) => t >= since && t <= now() + 6 * 3600) }], say: gw, stamp: hour }),
    fresh && sourceBars({ title: "Where it comes from", rows: Object.entries(p.mix || {}).filter(([, v]) => v > 50).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ name: upper(k), value: v, clean: CLEAN.has(k) })), say: (v) => `${(v / 1000).toFixed(1)} GW`, names: ["Renewable", "Other"] }),
    hourBars({ title: "Wholesale price in the north, €/MWh", values: prices, now: now(), good: low?.hours || new Set(), say: (v) => v.toFixed(0), stamp: hour, names: ["Price", "Cheapest three hours"] }),
    lineChart({ title: "Fuel around here, last year, € per litre", months: true, gap: 6 * 86400, lines: [{ name: "Petrol", colour: BLUE, values: fuel["petrol/home"] || [] }, { name: "Diesel", colour: AMBER, values: fuel["diesel/home"] || [] }], say: (v) => v.toFixed(2), stamp: (t) => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" }) }),
  ].filter(Boolean)));
}
// ---- the week ahead of home, in the words and charts of the guided page ----
let weekBox = null, weekFolded = false;
async function drawWeek() {
  const on = () => state.view === "weather" && !state.at;
  if (!on()) { weekBox?.remove(); weekBox = null; return; }
  const [doc, themes] = await Promise.all([get("/api/now/week"), import("./themes.js")]).catch(() => []), week = doc?.features[0]?.properties;
  if (!on() || !week || now() - doc.features[0].properties.ts > 12 * 3600) { weekBox?.remove(); weekBox = null; return; }
  if (!weekBox) { weekBox = el("section", { id: "week-box", className: "side-box", ariaLabel: "Next days" }); $("map").append(weekBox); }
  const { risks, charts } = themes.weekSheet(week, true), fold = el("button", { className: "more", textContent: weekFolded ? "Show" : "Hide", ariaExpanded: String(!weekFolded) }); fold.onclick = () => { weekFolded = !weekFolded; drawWeek(); };
  weekBox.replaceChildren(el("div", { className: "top" }, el("h2", { textContent: "Next days at home" }), fold), ...(weekFolded ? [] : [...risks.map((r) => el("p", { className: "odd", textContent: `${r.title}. ${r.detail}` })), ...charts.filter(Boolean), el("p", { className: "small", textContent: "Forecast of Open-Meteo. Beyond three days it is only a hint." })]));
}
// ---- where water can reach and the ground can slide: two pictures, read when first wanted ----
const zoned = new Map(); // when each was read
function drawZones() {
  for (const id of ["flood", "slides", "flood_seen", "fog"]) {
    if (!shown(id) || now() - (zoned.get(id) || 0) < (id === "fog" ? 600 : 6 * 3600)) continue;
    zoned.set(id, now());
    get(`/api/${id}`).then((doc) => { if (doc.active && (doc.url || doc.days?.length)) map.getSource(id).updateImage({ url: doc.url || doc.days.at(-1).url, coordinates: doc.corners }); else zoned.delete(id); }).catch((error) => { zoned.delete(id); console.warn(error); });
  }
}
let wind = null;
function drawWind() {
  const on = Boolean(shown("wind"));
  if (!wind) {
    if (!on) return;
    const drawn = windOn(map, "borders");
    wind = windBox(map, drawn, { slider: "Hour of the wind", play: "Play the next hours", pause: "Pause", title: (ts) => `Wind at ${new Date(ts * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`, here: (kmh, from) => `${kmh} km/h from ${compass(from)}` });
    $("map").append(wind.box);
  }
  if (on) wind.open(state.at).then((ok) => { counts.wind = ok ? "" : "no data"; }).catch((error) => console.warn(error));
  else wind.close();
}
function drawRadar() {
  if (!radar.active) return;
  const on = Boolean(shown("radar")), at = state.at || now();
  const frame = radar.frames.findLast((f) => f.ts <= at);
  // An old picture shown as the present would be worse than none.
  const old = !frame || at - frame.ts > (state.at ? 15 * 60 : RADAR_OLD);
  map.setLayoutProperty("radar", "visibility", on && !old ? "visible" : "none");
  const clock = frame && new Date(frame.ts * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  const missing = frame ? Object.keys(radar.sites).filter((k) => !frame.radars.includes(k)).map((k) => radar.sites[k].name) : [];
  const count = $("count-radar");
  count.textContent = !frame ? (state.at ? "no picture" : "waiting") : old ? `none since ${clock}` : `${clock}${missing.length ? ", partial" : ""}`;
  count.title = missing.length ? `Without the radar of ${missing.join(", ")}` : "";
  if (!old && on && radar.shown !== frame.url) { radar.shown = frame.url; map.getSource("radar").updateImage({ url: frame.url, coordinates: radar.corners }); }
}

// ---- clouds and lightning from the satellite ----
const clouds = { active: false, frames: [] };
async function refreshClouds() {
  Object.assign(clouds, await get("/api/clouds"));
  drawClouds();
}
function drawClouds() {
  if (!clouds.active) return;
  const at = state.at || now(), frame = clouds.frames.findLast((f) => f.ts <= at);
  const old = !frame || at - frame.ts > (state.at ? 3600 : 2 * 3600), on = Boolean(shown("clouds"));
  map.setLayoutProperty("clouds", "visibility", on && !old ? "visible" : "none");
  $("count-clouds").textContent = old ? (state.at ? "no picture" : "waiting") : new Date(frame.ts * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  if (on && !old && clouds.shown !== frame.url) { clouds.shown = frame.url; map.getSource("clouds").updateImage({ url: frame.url, coordinates: clouds.corners }); }
}
function drawLightning(flashes, at) {
  const last = new Map(); // one mark for each place: its latest flash
  for (const [ts, lat, lon, n] of flashes) if (ts <= at && at - ts <= 3900) last.set(`${lat},${lon}`, { ts, lat, lon, n });
  const features = tagged("lightning", [...last.values()].map((p) => ({ type: "Feature", properties: { ts: p.ts, n: p.n, age: at - p.ts }, geometry: { type: "Point", coordinates: [p.lon, p.lat] } })));
  oddCounts.lightning = features.filter((f) => f.properties.odd).length;
  map.getSource("lightning").setData(fc(features));
  return last.size ? `${last.size} places` : 0;
}

// ---- one clock for every layer ----
const past = { doc: null, timer: null, loading: null, hours: 0 };
const stepOf = () => (state.hours > 24 ? 1800 : state.hours > 6 ? 600 : state.hours > 1 ? 120 : 30);
const lengthOf = () => state.hours * 3600 / stepOf();
function drawBar() {
  const bar = $("time-bar"), slider = $("time");
  slider.max = lengthOf();
  if (!state.at && !past.loading) slider.value = slider.max;
  bar.classList.toggle("past", Boolean(state.at));
  document.body.classList.toggle("past", Boolean(state.at)); // the age of the present data would mislead
  $("time-now").hidden = !state.at;
  $("time-label").textContent = past.loading ? "Loading the past…" : state.at ? time(state.at) : "Now";
}
async function loadPast() {
  if (past.doc && past.hours === state.hours && now() - past.doc.until < 600) return true;
  if (past.loading) return past.loading;
  const hours = state.hours;
  past.loading = (async () => {
    try {
      const [doc] = await Promise.all([get(`/api/replay?hours=${hours}`), refreshRadar(hours)]);
      for (const m of doc.movers) m.i = 0;
      Object.assign(past, { doc, hours });
      return true;
    } catch (error) {
      console.warn(error);
      return false;
    } finally { past.loading = null; }
  })();
  drawBar();
  return past.loading;
}
// Where something was: between two reports close in time it is assumed to have gone straight.
function whereWas(points, at) {
  let i = points.findLastIndex((p) => p[0] <= at);
  if (i < 0) return null;
  const [t, lon, lat, heading] = points[i], next = points[i + 1];
  if (next && next[0] - t <= 2400) {
    const f = (at - t) / (next[0] - t);
    return { at: [lon + (next[1] - lon) * f, lat + (next[2] - lat) * f], heading, ts: t, i };
  }
  return at - t <= LIVE ? { at: [lon, lat], heading, ts: t, i } : null;
}
function drawPast() {
  const { doc } = past, at = state.at;
  const aircraft = [], ships = [], trails = [];
  for (const m of doc.movers) {
    const w = whereWas(m.points, at);
    if (!w) continue;
    const plane = m.kind === "aircraft";
    (plane ? aircraft : ships).push({ type: "Feature", geometry: { type: "Point", coordinates: w.at },
      properties: { ...m.data, entity: m.entity, ts: w.ts, [plane ? "track" : "cog"]: w.heading ?? 0 } });
    if (plane) {
      const line = [w.at];
      for (let k = w.i; k >= 0 && at - m.points[k][0] <= 3 * 3600; k--) line.unshift([m.points[k][1], m.points[k][2]]);
      if (line.length > 1) trails.push({ type: "Feature", properties: { entity: m.entity }, geometry: { type: "LineString", coordinates: line } });
    }
  }
  const cells = new Map();
  for (const [ts, cell, bad, rated] of doc.gnss) {
    if (ts > at || at - ts > 3 * 3600) continue;
    const c = cells.get(cell) || [0, 0]; c[0] += bad; c[1] += rated; cells.set(cell, c);
  }
  const gnss = [...cells].filter(([, [bad, rated]]) => bad >= 3 && (bad - 1) / rated >= 0.05).map(([cell, [degraded, rated]]) => {
    const [s, w] = cell.split(",").map(Number), side = doc.gnss_size || 0.5;
    return { type: "Feature", properties: { degraded, rated }, geometry: { type: "Polygon", coordinates: [[[w, s], [w + side, s], [w + side, s + side], [w, s + side], [w, s]]] } };
  });
  const rivers = state.rivers.flatMap((f) => {
    const p = f.properties, was = doc.levels[`${p.source} ${p.series}`]?.findLast(([ts]) => ts <= at);
    if (!was || at - was[0] > 4 * 3600) return [];
    const limits = p.thresholds || [], over = limits.some((x) => x != null) ? limits.reduce((n, x, i) => (x != null && was[1] >= x ? i + 1 : n), 0) : null;
    return [{ ...f, properties: { ...p, value: was[1], ts: was[0], change_1h: null, over } }];
  });
  // Only the last day of satellite passes is kept in detail.
  const fires = now() - at > 86400 ? [] : state.fires.filter((f) => f.properties.first <= at);
  state.planes = aircraft; filterMarks();
  for (const [id, data] of Object.entries({ aircraft, ships, trails, gnss, rivers, fires })) {
    const features = tagged(id, data);
    if (ODD[id]) oddCounts[id] = features.filter((f) => f.properties.odd).length;
    map.getSource(id).setData(fc(features));
  }
  // Longer periods come in longer steps: a flash lasts until the next step.
  const { every, flashes } = doc.lightning;
  const places = drawLightning(flashes.filter(([ts]) => ts <= at && at - ts <= Math.max(3600, every)).map(([ts, ...rest]) => [Math.max(ts, at - 3600), ...rest]), at);
  const names = ["quiet", "partial", "alert", "always"], list = [];
  for (const [code, changes] of Object.entries(doc.alerts)) {
    const was = changes.findLast(([ts]) => ts <= at);
    if (was?.[1]) list.push({ entity: code, name: regionNames.get(code) || code, ts: was[0], since: was[1] === 3 ? null : was[0], whole: was[1] >= 2, always: names[was[1]] === "always", level: null, past: true });
  }
  drawSirens(list);
  const high = rivers.filter((f) => f.properties.over > 0).length;
  for (const layer of LAYERS) if (layer.kind && layer.id !== "airspace") counts[layer.id] = state.events.filter((f) => layerOf(f.properties.kind) === layer.id && f.properties.ts <= at).length;
  Object.assign(counts, { aircraft: aircraft.length, ships: ships.length, gnss: gnss.length, fires: fires.length, sirens: list.filter((p) => p.whole && !p.always).length,
    rivers: high ? `${high} high of ${rivers.length}` : rivers.length });
  counts.lightning = places; counts.roads = roadsNow().length;
  for (const id of LIVE_ONLY) counts[id] = "only now";
  applyLayers(); drawBar();
}
let regionNames = new Map();
async function goTo(step) {
  if (step >= lengthOf()) return backToNow();
  const at = Math.floor(now()) - (lengthOf() - step) * stepOf();
  const ready = await loadPast();
  if (state.hours !== past.hours && ready) return; // another window was chosen meanwhile
  if (!ready) { stopPlaying(); $("time-label").textContent = "The past did not load"; return; }
  popup?.remove();
  state.at = at;
  $("time").value = step;
  drawPast();
}
function backToNow() {
  stopPlaying();
  if (!state.at) { drawBar(); return; }
  state.at = null;
  drawBar();
  refresh();
}
function stopPlaying() {
  clearTimeout(past.timer); past.timer = null;
  $("time-play").textContent = "▶"; $("time-play").setAttribute("aria-label", "Play");
}
$("time-play").onclick = async () => {
  if (past.timer) { stopPlaying(); return; }
  $("time-play").textContent = "❚❚"; $("time-play").setAttribute("aria-label", "Pause");
  let step = state.at ? Number($("time").value) : 0;
  const next = async () => {
    $("time").value = step;
    await goTo(step);
    if (!past.timer) return;
    // Ask for the coming radar pictures now, so that they do not flicker.
    for (const f of radar.frames.filter((x) => x.ts > state.at && x.ts < state.at + 8 * stepOf()).slice(0, 8)) new Image().src = f.url;
    step++;
    past.timer = setTimeout(next, 140);
  };
  past.timer = setTimeout(next, 0);
};
$("time").oninput = (e) => { stopPlaying(); goTo(Number(e.target.value)); };
$("time-now").onclick = backToNow;

// ---- what lies under the layers: the same backgrounds as the desk ----
const quiet = matchMedia("(prefers-reduced-motion: reduce)"), small = matchMedia("(max-width: 860px)"), OWN_SOURCES = new Set(["osm", "relief", "borders", "floor"]);
const ground = background({ library: maplibregl, map: () => map, style: () => basemap(config.tiles), dress: () => {}, load: () => get("/api/space").catch(() => null), key: "chainhome-ground-expert", above: "roads-minor",
  roads: ["roads-minor", "roads-main", "motorways", "railways"], marks: (l) => l.source && !OWN_SOURCES.has(l.source), nodes: { button: $("under"), ways: $("ways"), stamp: $("stamp"), before: $("before") },
  small, calm: quiet, stay: () => sharedView, wide: () => goHome() });

// ---- the cameras, by place ----
const gallery = eyes({ grid: $("eyes"), home, facts: () => [], bounds: () => map.getBounds().toArray(), toggled: (on) => { document.body.classList.toggle("eyes", on); $("cameras").setAttribute("aria-expanded", String(on)); },
  cameras: async () => { const [cameras, webcams, mine] = await Promise.all(["cameras", "webcams", "my_webcams"].map((n) => get(`/api/now/${n}`).catch(() => null))); return things(SHOWN.find((l) => l.id === "cameras"), { cameras, webcams, mine, wide: 220 }, home); },
  open: (m) => { const f = state.cameras.find((x) => km(x.geometry.coordinates, m.at) < 0.05); map.flyTo({ center: m.at, zoom: Math.max(map.getZoom(), 11), duration: quiet.matches ? 0 : 900 }); if (f) openCamera(f); else show(m.at, { title: m.title }); } });
$("cameras").onclick = async () => { if (gallery.open) { gallery.show(false); return; } gallery.show(true); await gallery.refresh(true); };
map.on("moveend", () => gallery.moved());

// ---- what has changed ----
const diff = { hours: 3, doc: null, known: [] };
async function compare(hours = diff.hours) {
  if (hours !== diff.hours) { diff.hours = hours; diff.doc = null; drawDiff(); }
  const [doc, sits] = await Promise.all([get(`/api/changes?hours=${hours}`).catch(() => null), get("/api/situations").catch(() => null)]);
  if (hours !== diff.hours || !doc) return;
  diff.doc = doc; diff.known = [...(sits?.open || []), ...(sits?.closed || [])]; drawDiff();
}
function drawDiff() {
  const find = (o) => { const s = diff.known.find((x) => x.id === o.id); return s ? [say.title(s), ""] : null; };
  $("page-changes").replaceChildren(...changesList(diff.doc, { hours: diff.hours, set: compare, find, go: (at, o) => { map.flyTo({ center: at, zoom: Math.max(map.getZoom(), 10), duration: quiet.matches ? 0 : 900 }); drawSpot(at); openHere(at); } }));
  $("change-count").textContent = diff.doc ? String(diff.doc.worse + diff.doc.better) : "";
}

// ---- finding a place by name or by coordinates ----
const pointIn = (text) => {
  const m = text.trim().match(/^(-?\d{1,2}(?:[.,]\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:[.,]\d+)?)$/);
  if (!m) return null;
  const [lat, lon] = [m[1], m[2]].map((v) => Number(v.replace(",", ".")));
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? [lon, lat] : null;
};
function goPoint(at, title) {
  $("found").replaceChildren();
  if (innerWidth <= 700) setPanel(true);
  map.flyTo({ center: at, zoom: Math.max(map.getZoom(), 12), duration: 900 });
  show(at, { title }); drawSpot(at);
}
$("find").onsubmit = async (e) => {
  e.preventDefault();
  const words = $("find-text").value.trim(), at = pointIn(words), say = (text) => $("found").replaceChildren(el("li", { textContent: text }));
  if (at) { goPoint(at, "Point"); return; }
  if (words.length < 2) return;
  if (!config.geocoder) { say("Names are switched off: type latitude and longitude."); return; }
  say("Looking…");
  try {
    const places = await get(`/api/search?q=${encodeURIComponent(words)}&lang=${LANGUAGE}`);
    if (places.length === 1) { goPoint([places[0].lon, places[0].lat], places[0].name.split(",")[0]); return; }
    if (!places.length) { say("Nothing found with this name."); return; }
    $("found").replaceChildren(...places.map((p) => {
      const button = el("button", { textContent: p.name });
      button.onclick = () => goPoint([p.lon, p.lat], p.name.split(",")[0]);
      return el("li", {}, button);
    }));
  } catch (error) { console.warn(error); say("The search does not answer. Try again, or type coordinates."); }
};
$("find-text").oninput = (e) => { if (!e.target.value) $("found").replaceChildren(); };

// ---- controls ----
function setPanel(closed) {
  state.closed = closed;
  document.body.classList.toggle("closed", closed);
  $("toggle").setAttribute("aria-expanded", String(!closed));
  map.setPadding(innerWidth > 700 ? { left: closed ? 0 : 350 } : { bottom: closed ? 0 : innerHeight * 0.5 });
  save();
}
function setTab(tab) {
  state.tab = tab;
  for (const name of ["layers", "events", "changes"]) {
    $(`tab-${name}`).setAttribute("aria-selected", String(name === tab));
    $(`page-${name}`).hidden = name !== tab;
  }
  save();
}
$("tab-layers").onclick = () => setTab("layers");
$("tab-events").onclick = () => setTab("events");
$("tab-changes").onclick = () => setTab("changes");
setTab(state.tab);
function choose(id, on) {
  state.edits[state.view][on === preset(id) ? "delete" : "add"](id);
  settle();
}
const layersOf = (group) => group.layers.map((id) => LAYERS.find((l) => l.id === id));
const present = (id) => !$(`layer-${id}`).hidden; // its source is switched on in the settings
for (const group of GROUPS) {
  const all = el("input", { type: "checkbox", id: `all-${group.id}`, ariaLabel: `All of ${group.label}` });
  all.onchange = () => { for (const id of group.layers) choose(id, all.checked); save(); applyLayers(); };
  const fold = el("button", { className: "fold" }, el("span", { className: "names" }, el("b", { textContent: group.label }), el("span", { className: "short", id: `short-${group.id}` })), el("small", { id: `sum-${group.id}` }));
  fold.onclick = () => { state.folded[state.folded.has(group.id) ? "delete" : "add"](group.id); save(); drawPanel(); };
  fold.setAttribute("aria-controls", `group-${group.id}`); fold.id = `fold-${group.id}`;
  const list = el("ul", { id: `group-${group.id}` });
  $("layers").append(el("li", { className: "layer-group" }, el("div", { className: "head" }, all, fold), list));
  for (const layer of layersOf(group)) {
    const box = el("input", { type: "checkbox", id: `box-${layer.id}` });
    box.onchange = () => { choose(layer.id, box.checked); save(); applyLayers(); };
    const swatch = el("span"); swatch.innerHTML = layer.icon; // our own constant, never outside data
    const more = el("button", { className: "more", id: `more-${layer.id}`, ariaLabel: `About ${layer.label}` });
    more.onclick = () => { state.open[state.open.has(layer.id) ? "delete" : "add"](layer.id); drawPanel(); };
    more.setAttribute("aria-controls", `about-${layer.id}`);
    const lines = (layer.legend || []).map(([name, colour]) => {
      const key = `${layer.id}/${name}`, i = el("i"), chip = el("button", { className: "chip", title: `Show or hide: ${name}` }, i, name);
      i.style.background = colour; chip.dataset.key = key;
      chip.onclick = () => { state.muted[state.muted.has(key) ? "delete" : "add"](key); save(); filterMarks(); drawPanel(); };
      return chip;
    });
    list.append(el("li", { id: `layer-${layer.id}` },
      el("div", { className: "line", title: layer.about }, el("label", {}, box, swatch.firstChild, el("span", { className: "name" }, layer.label, el("small", { className: "age", id: `age-${layer.id}` }), el("small", { className: "scale-note", id: `scale-${layer.id}` })), el("span", { className: "count", id: `count-${layer.id}` })), more),
      el("div", { className: "about", id: `about-${layer.id}`, hidden: true }, el("p", { textContent: layer.about }), el("ul", { className: "sources", id: `sources-${layer.id}` }),
        ...(lines.length ? [el("div", { className: "chips", role: "group", ariaLabel: `Filter ${layer.label}` }, ...lines)] : []),
        ...(layer.id === "air" ? [el("div", { id: "air-box" })] : []),
        ...(layer.id === "grid" ? [el("div", { id: "grid-box" })] : []),
        ...(layer.id === "radar" ? [el("div", { className: "scale", id: "scale", title: "Reflectivity in dBZ: above 40 heavy rain, above 55 probably hail" })] : []))));
  }
}
function drawPanel() {
  for (const layer of LAYERS) {
    const off = state.off.has(layer.id), open = state.open.has(layer.id);
    $(`box-${layer.id}`).checked = !off;
    $(`layer-${layer.id}`).classList.toggle("off", off);
    const level = shown(layer.id);
    $(`scale-${layer.id}`).textContent = level === "odd" ? "unusual only" : "";
    $(`layer-${layer.id}`).classList.toggle("filtered", !off && muted(layer).length > 0);
    $(`about-${layer.id}`).hidden = !open;
    $(`more-${layer.id}`).setAttribute("aria-expanded", String(open));
  }
  for (const chip of document.querySelectorAll(".chip")) chip.setAttribute("aria-pressed", String(!state.muted.has(chip.dataset.key)));
  let total = 0;
  for (const group of GROUPS) {
    const here = group.layers.filter(present), on = here.filter((id) => shown(id));
    const all = $(`all-${group.id}`), folded = state.folded.has(group.id), short = $(`short-${group.id}`);
    total += on.length;
    const ticked = here.filter((id) => !state.off.has(id)).length;
    all.checked = ticked > 0 && ticked === here.length; all.indeterminate = ticked > 0 && ticked < here.length;
    $(`sum-${group.id}`).textContent = `${on.length} of ${here.length}`;
    // Folded, a group still says what it shows and what is wrong.
    const silent = on.filter((id) => $(`count-${id}`).classList.contains("silent"));
    const names = (ids) => ids.map((id) => SHORT[id]).join(", "), fine = on.filter((id) => !silent.includes(id));
    short.replaceChildren(on.length ? names(fine) : "nothing shown",
      ...(silent.length ? [el("em", { textContent: `${fine.length ? " · " : ""}no answer: ${names(silent)}` })] : []));
    short.hidden = !folded;
    $(`group-${group.id}`).hidden = folded;
    $(`fold-${group.id}`).setAttribute("aria-expanded", String(!folded));
    all.closest(".layer-group").hidden = !here.length;
  }
  for (const button of $("views").children) button.setAttribute("aria-pressed", String(button.value === state.view));
  const changes = [...state.edits[state.view]].filter(present).length + LAYERS.filter((l) => present(l.id) && !state.off.has(l.id) && muted(l).length).length;
  $("view-about").textContent = `${VIEWS[state.view].title}. ${total} ${total === 1 ? "layer" : "layers"}${changes ? `, ${changes} ${changes === 1 ? "change" : "changes"} by you.` : "."}`;
  $("view-reset").hidden = !changes;
}
$("view-reset").onclick = () => {
  state.edits[state.view].clear(); state.muted.clear();
  settle(); save(); applyLayers();
};
const goPlace = { italy: () => map.fitBounds([[5.2, 42.6], [15.4, 47.6]], { padding: 10 }), home: () => goHome(), europe: () => goEurope(), region: () => map.fitBounds([[home[0] - 4.2, home[1] - 2.6], [home[0] + 4.2, home[1] + 2.4]], { padding: 10 }) };
for (const [id, view] of Object.entries(VIEWS)) {
  const button = el("button", { value: id, id: `view-${id}`, textContent: view.label, title: `${view.title}. Moves the map there.` });
  button.onclick = () => { state.view = id; popup?.remove(); settle(); save(); applyLayers(); goPlace[view.place](); };
  $("views").append(button);
}
for (const [label, hours] of Object.entries(WINDOWS)) $("window").append(el("option", { value: hours, textContent: `Last ${label}`, selected: hours === state.hours }));
$("window").onchange = (e) => {
  state.hours = Number(e.target.value); save();
  if (state.at) backToNow(); else { drawBar(); refresh(); }
};
const [south, west, north, east] = config.theatre;
const goHome = (options) => { const c = circle(home, 160); map.fitBounds([[c[72][0], c[48][1]], [c[24][0], c[0][1]]], { padding: 20, ...options }); };
control_home.onclick = () => goHome();
const goEurope = () => map.fitBounds([[Math.max(west, -12), Math.max(south, 35)], [Math.min(east, 40), Math.min(north, 62)]], { padding: 10 });
control_europe.onclick = goEurope;
$("serious").checked = state.serious;
$("serious").onchange = (e) => { state.serious = e.target.checked; save(); applyLayers(); };
for (const reach of [50, 150, 300, 0]) $("near").append(el("option", { value: reach, textContent: reach ? `Within ${reach} km` : "Everywhere" }));
$("near").onchange = (e) => { state.near[state.view] = Number(e.target.value); save(); applyLayers(); };
$("pages").replaceWith(Object.assign(nav("/expert"), { id: "pages" }));
$("toggle").onclick = () => setPanel(!state.closed);

const tick = () => {
  const d = new Date();
  $("clock").textContent = `${pad(d.getHours())}:${pad(d.getMinutes())} · ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} UTC`;
};
tick(); setInterval(tick, 5000); setInterval(moveTrains, 1000);
let trainsWait = 0;
map.on("zoom", () => { trainsWait ||= requestAnimationFrame(() => { trainsWait = 0; moveTrains(); }); });

const begin = async () => {
  addLayers(); ground.refresh(); compare(); setPanel(state.closed); drawBar();
  regionNames = new Map((await get("/static/ukraine.json")).features.map((f) => [f.properties.code, f.properties.name]));
  if (!sharedView) goHome({ duration: 0 });
  await refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, REFRESH);
  setInterval(() => { if (!document.hidden) { ground.refresh(); compare(); } }, 120_000);
  // A page left open for days would go on with the program it was opened with.
  setInterval(async () => {
    const other = await get("/api/config").catch(() => null);
    if (other?.version && other.version !== config.version) location.reload();
  }, 300_000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  document.body.dataset.ready = "1";
  // OpenStreetMap allows folding its credit after five seconds; the "i" button opens it again.
  setTimeout(() => {
    const credit = document.querySelector(".maplibregl-ctrl-attrib");
    credit?.removeAttribute("open"); credit?.classList.remove("maplibregl-compact-show");
  }, 6000);
};
// "load" waits for the tiles; the style alone is enough, and it works without them.
if (map.isStyleLoaded()) begin(); else map.once("style.load", begin);
