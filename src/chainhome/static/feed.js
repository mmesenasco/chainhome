// Where each piece of data comes from, for the guided page and for the desk.
import { around } from "./themes.js";

const now = () => Date.now() / 1000;
const SPAN = 48 * 3600;
export const URLS = {
  events: () => `/api/events?since=${Math.floor(now() - SPAN)}&limit=8000`, running: () => "/api/trains", boards: () => "/api/now/trains", cameras: () => "/api/now/cameras", webcams: () => "/api/now/webcams", mine: () => "/api/now/my_webcams",
  stations: () => "/api/stations", cities: () => "/api/cities", replay: () => "/api/replay?hours=24", radarDay: () => "/api/radar?hours=24", radar: () => "/api/radar?hours=3", clouds: () => "/api/clouds", lightning: () => "/api/lightning", planes: () => `/api/tracks?since=${Math.floor(now() - 1800)}&source=adsb_area`,
  military: () => `/api/tracks?since=${Math.floor(now() - 1800)}&source=adsb_military`, cells: () => `/api/cells?since=${Math.floor(now() - 86400)}`, space: () => "/api/space", fires: () => "/api/now/fires", firesNow: () => "/api/now/fires_now", stormCells: () => "/api/now/storm_cells", fog: () => "/api/fog", fogPoints: () => "/api/now/fog", floodSeen: () => "/api/flood_seen", air: () => "/api/air", ships: () => "/api/ships", nearShips: () => "/api/ships?near=450",
  infrastructure: () => "/api/infrastructure", sirens: () => "/api/now/sirens", ukraine: () => "/static/ukraine.json", airspace: () => "/api/now/easa_airspace", grid: () => `/api/samples?source=grid&series=mean&since=${Math.floor(now() - 3600)}`, news: () => "/api/now/local_news", line: () => "/api/now/home_line", atlas: () => "/api/now/atlas", networks: () => "/api/now/networks", exchanges: () => "/api/now/exchanges", online: () => "/api/now/services", blocked: () => "/api/now/blocked", cloudflare: () => "/api/now/cf_radar", sigmet: () => "/api/now/sigmet", navarea: () => "/api/now/navarea", travel: () => "/api/now/travel_advice", week: () => "/api/now/week", station: () => "/api/now/home_station", forecasts: () => "/api/forecasts", thermometers: () => "/api/now/thermometers", weatherNet: () => "/api/now/national_stations", piedmont: () => "/api/now/arpa_stations", jams: () => "/api/live/traffic", trips: () => "/api/live/trips", services7: () => "/api/history/services?days=7", line24: () => "/api/history/home_line?days=1", grid24: () => "/api/history/grid?days=1", prices: () => "/api/now/power_prices", normal: () => "/api/normal", situations: () => "/api/situations", airliners: () => "/api/now/overhead", cuts: () => "/api/now/power_cuts", italy: () => "/api/now/entsoe", records: () => "/api/records", airYesterday: () => "/api/now/air_piedmont", pollen: () => "/api/now/pollen", smoke: () => "/api/smoke", plants: () => "/api/now/plants", charging: () => "/api/now/charging", airStations: () => "/api/now/air_measured", windStations: () => "/api/now/wind_measured", slides: () => "/api/slides", power: () => "/api/energy", pumps: () => "/api/now/fuel", forecast: () => "/api/now/rain_forecast", breeze: () => "/api/now/wind", meteoalarm: () => "/api/now/meteoalarm", emergencies: () => "/api/now/emergencies", flood: () => "/api/flood", tremor: () => `/api/samples?source=seismograph&series=strength&since=${Math.floor(now() - 3600)}`, seveso: () => "/static/seveso.json", countries: () => "/static/countries.json", cyber: () => `/api/events?source=cyber&since=${Math.floor(now() - 14 * 86400)}`, status: () => "/api/status",
};
// Asked for once: they do not change while a page is open.
export const FIXED = new Set(["infrastructure", "ukraine", "countries", "flood", "slides", "seveso"]);
// Does the last radar picture show anything within 30 km of home?
export async function wet({ frames, corners }, home) {
  const picture = new Image();
  picture.src = frames.at(-1).url;
  await picture.decode();
  const canvas = Object.assign(document.createElement("canvas"), { width: picture.width, height: picture.height }), pen = canvas.getContext("2d");
  pen.drawImage(picture, 0, 0);
  const [[west, north], , [east, south]] = corners, y = (lat) => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360));
  const at = ([lon, lat]) => [(lon - west) / (east - west) * canvas.width, (y(north) - y(lat)) / (y(north) - y(south)) * canvas.height];
  const [[w, s], [e, n]] = around(home, 30), [x0, y0] = at([w, n]), [x1, y1] = at([e, s]), [cx, cy] = at(home);
  if (cx < 0 || cy < 0 || cx > canvas.width || cy > canvas.height) return null; // home is outside the picture
  const { data, width, height } = pen.getImageData(x0, y0, Math.max(1, x1 - x0), Math.max(1, y1 - y0));
  let painted = 0;
  for (let i = 3; i < data.length; i += 4) painted += data[i] > 40;
  return painted / (width * height) > 0.004; // a few lone pixels are noise
}
