# Chainhome, technical guide

Everything behind the [front page](../README.md) (in Italian): the sources, the pages, the settings, the API.

Named after [Chain Home](https://en.wikipedia.org/wiki/Chain_Home), the British radar network of 1940.
This is a personal project, built first for Tortona, in the province of Alessandria. Much of it works
anywhere in Europe: see [Using it elsewhere](#using-it-elsewhere).

It is an aid, not a safety system. For emergencies follow IT-alert and the Protezione Civile.

## Sources

| Name | What it stores | Every | Notes |
|---|---|---|---|
| `arpa_radar` | Raw volumes of the Monte Settepani and Bric della Croce weather radars | 10 min | Arpa keeps one hour online; **about 2.5 GB a day** |
| `adsb_military` | Military aircraft over Europe, by role | 12 min; 6 with a FlyItalyADSB key | adsb.lol, ODbL, and FlyItalyADSB, CC BY-SA 4.0; includes police, fire brigade and government flights |
| `adsb_area` | Within 250 NM of home: GNSS quality and traffic per 0.5° cell; military, state and rescue aircraft; aircraft that circle within 100 km | 5.5 min; 2 with a FlyItalyADSB key | A civil flight is stored only if it circles away from airfields, or is a helicopter of a model used as air ambulance within 100 km |
| `gnss_europe` | How well aircraft over Europe know their position, per 1° cell and hour | 1 min, one circle of 250 NM at a time; Europe in about half an hour | [adsb.fi](https://adsb.fi), personal and non-commercial use; only the counts are kept |
| `overhead` | Airliners within 60 km now, with the route they usually fly; nothing is kept, private aircraft are left out | 1 min | Off until you set a FlyItalyADSB key; CC BY-SA 4.0 |
| `gdelt` | News volume and conflict per country, violent events | 15 min | Media attention, not facts; single events are often misfiled |
| `ioda` | Internet outages per country | 15 min | Two methods agreeing is a confirmation |
| `grid` | Frequency of the European power grid, second by second; minute by minute from the reserve | 3 min | energy-charts.info, CC BY 4.0; at most two requests a minute allowed, about two minutes late. When it is away: MAVIR through the [Rebase Grid API](https://grid.rebase.energy), no key; MAVIR publishes no terms, so do not republish these |
| `noaa_scales` | Solar and geomagnetic storms | 30 min | Rules out a natural cause for GNSS trouble |
| `ingv` | Earthquakes: any within 150 km, M 2+ in Italy | 5 min | |
| `dpc_bulletin` | Civil Protection alert level for each zone, today and tomorrow | 30 min | Tortona is in zone "Scrivia" |
| `omirl` | River levels and rain in Liguria, upstream of Tortona | 15 min | Undocumented API, may change; learns alert thresholds a few gauges at a time |
| `arpa_rivers` | River levels in Piemonte, with thresholds | 30 min | Arpa Piemonte, CC BY 4.0 |
| `emilia_rivers` | River levels in Emilia-Romagna and along the Po, with thresholds | 30 min | Undocumented API, may change |
| `lombardy_rivers` | River levels in Lombardy: Staffora, Ticino, Po, Agogna, Sesia, Lambro, Adda; each against the months before | 20 min | Meteo-Hub of ItaliaMeteo, about 40 minutes late. What is usual, and the gauges missing there, from the open data of the region, some 6 hours late. No thresholds are published |
| `weather` | Temperature, rain, pressure and wind in the 60 nearest cities within 500 km | 30 min | Measured at an airport within 25 km when there is one, otherwise Open-Meteo |
| `air` | PM2.5, PM10, NO₂ and ozone around home | 3 h | **Calculated** by the CAMS European model, not measured |
| `roads` | Accidents, closures, queues and works on Italian roads | 10 min | CCISS; only the latest hundred bulletins of the country, placed through the national table of junctions |
| `rail` | Railway lines stopped or slowed, with the cause, all of Italy | 10 min | Official RSS feed of RFI; a notice names stations or only the line, and is placed by name |
| `trains` | Departures, delays and cancellations at eleven stations, and from these the estimated position of trains | 10 min | Boards of RFI, about 200 kB each, some 350 MB a day in all; choose the stations with `CHAINHOME_STATIONS` |
| `strikes` | Strikes in transport: national ones and those of the regions around Tortona | 6 h | Calendar of the ministry (MIT) |
| `home_station` | Temperature, humidity, wind, rain and pressure of your own weather station | 5 min | Through Weather Underground; off until you set key and station |
| `forecasts` | Rain or a storm within the hour, rain in the day, a wave down the Scrivia: written before, judged after | 2.5 min | Worked out here; needs the radar of Arpa Piemonte |
| `week` | The next 48 hours and seven days at home: temperature, rain, snow, fog, wind, sun | 60 min | One request an hour to Open-Meteo |
| `thermometers` | Temperature, humidity, pressure and lying snow measured in Liguria and on the Apennines | 20 min | OMIRL |
| `arpa_stations` | Temperature, humidity, wind and snow measured in Piedmont: all the stations within 60 km, and some hundred spread over the rest of the region | 1 h, up to 264 small files one after the other | Arpa Piemonte, CC BY 4.0; about an hour late. Its API has the same readings four hours late |
| `tomtom` | Queues with the minutes they cost, accidents and closed roads within 49 km, the speed of the roads, and how long the usual trips take now | While a page shows it, every 5 min | Off until you set a free key. The [terms](https://docs.tomtom.com/legal/terms-and-conditions) forbid storing the answers or sharing one copy between people: nothing is kept, and the engine does not use it |
| `road_flow` | Speed and flow at about 110 points in Piemonte | 10 min | 5T; learns the usual speed of each point in a day |
| `cameras` | About 1,000 public road cameras: the motorways of Autostrade per l'Italia, 63 on the A4, A5, A6, A10, A12, A15, A21, A32 and A33 in the north-west, and 21 live on the A7 (the toll gate of Tortona among them) and the ring roads of Milan | 30 min | Only the list, and the age of the clips; a live stream starts when you open it and stops after five minutes, lists repeat five seconds of it, made small by the browser and taken again every quarter of an hour at most; the position of the last two groups comes from the nearest junction. A clip or picture opens from the operator when you ask, and is never stored |
| `webcams` | Webcams of weather, rivers, ports, mountains and towns within 500 km | 1 day | Off until you set a Windy key; at most about 1,000 for each circle of 60 and 250 km, then 200 for each of six areas farther away, the most popular first; up to 66 requests a day |
| `my_webcams` | The webcams you wrote in the settings, and how old their picture is | 1 h | Off until you write one; only the age of each picture is asked |
| `emsc` | Earthquakes of magnitude 3.5 or more in Europe, without those INGV already tells | 15 min | EMSC |
| `sigmet` | Storms, turbulence, icing, mountain waves and volcanic ash dangerous for aircraft | 15 min | SIGMET through NOAA |
| `navarea` | Warnings to ships in the Mediterranean and the Black Sea | 3 h | NAVAREA III, Spanish Navy; **not for navigation** |
| `travel_advice` | Countries, or parts of them, that the British government advises against visiting | 6 h | FCDO, Open Government Licence; only changed pages are read again |
| `telecom` | Data centres within 250 km, telecom masts and telephone exchanges within 40 km | 7 days | OpenStreetMap, ODbL, through Overpass |
| `power_cuts` | Faults and planned works on the electricity network, added up by town, for most of Italy | 30 min | e-distribuzione; the service behind its public map, undocumented, may change. A fault that has just begun may be missing |
| `plants` | Italian power plants stopped or reduced, by a fault or for planned works, now and in the next week | 30 min | ENTSO-E, same token; places from powerplantmatching, CC BY 4.0 |
| `power_prices` | Wholesale price of electricity today in 25 countries of Europe | 3 h | ENTSO-E, same token |
| `entsoe` | Electricity in Italy: use against the forecast, what makes it, exchanges with the neighbours, price in the north | 30 min | ENTSO-E Transparency Platform, with your own free token |
| `fuel` | Fuel prices: every pump within 25 km and in the province of home, the middle price of each province and of Italy, with the last four quarters | 6 h | Ministry of Enterprises (MIMIT), IODL 2.0; each past quarter is an archive of about 50 MB, read once and deleted |
| `seismograph` | Shaking of the ground at the nearest station, a minute after it happens | 5 min | INGV, CC BY 4.0; about 25 MB a day. One station cannot tell a quake from a blast or from works nearby |
| `arpa_rain` | Rain fallen in 24 hours at 300 gauges, against the official thresholds | 30 min | Arpa Piemonte, CC BY 4.0; about an hour and a half late |
| `rain_forecast` | Rain and gusts of the next 24 hours at home, and rain over the valleys upstream of Tortona | every 3 h | ICON-2I RUC of ItaliaMeteo, CC BY 4.0; only the rows around home are downloaded. When its runs stop for 8 hours the main ICON-2I is read, then MET Norway (CC BY 4.0, place rounded to a kilometre, no gusts) |
| `wind` | Wind at ten metres over the whole of Italy, every hour for the next twelve, for the animated map | every 3 h | ICON-2I RUC of ItaliaMeteo, CC BY 4.0; about 240 MB a day. When its runs stop, the main ICON-2I |
| `national_stations` | Temperature, humidity, wind, snow and rain of about 1,000 stations of the north-west: the networks of Lombardy, Emilia-Romagna, Piedmont, Liguria and Tuscany, and the amateurs of MeteoNetwork | 20 min | Meteo-Hub of ItaliaMeteo, no key, CC BY 4.0. 10 to 40 minutes old, not checked by anybody. More than 30 mm in an hour within 80 km is a signal |
| `air_measured` | Air as stations measure it: nitrogen dioxide, ozone, sulphur dioxide, benzene, ammonia, dust. With eight weeks of past values | 30 min | Arpa Lombardia, open data. |
| `air_piedmont` | Air measured in Piedmont, in the whole region, with hydrogen fluoride and chloride at Spinetta Marengo; ten years of past days for the stations within 60 km | 2 h | Regione Piemonte, Aria Ambiente: the service behind the public page, undocumented, may change. The values of a day come out the day after |
| `arpa_archive` | Every day of rain since 1988 and of the rivers since 1995, around home | 30 min until all is read, then once a day | Arpa Piemonte, CC BY 4.0. The rivers are published once a year |
| `pollen` | Pollen at home, now and for the next days | 6 h | CAMS, by Open-Meteo |
| `charging` | Charging points within 40 km, with plugs, power and, where written, price | 7 days | Open Charge Map, open export, CC BY 4.0; about 50 MB each time |
| `wind_measured` | Wind as stations measure it, in the whole of Liguria | 15 min | OMIRL (Liguria); Arpa Lombardia every 3 h, up to a day late, kept for the past only |
| `flood_zones` | Zones that a flood can reach, within 50 km | 30 days | ISPRA IdroGEO, CC BY 4.0; whether home is in one is worked out here and sent to nobody |
| `slide_zones` | Where the ground can slide, within 50 km | 30 days | ISPRA IdroGEO, CC BY 4.0 |
| `meteoalarm` | Countries of Europe with an orange or red weather warning | 2 h | MeteoAlarm, CC BY 4.0 |
| `emergencies` | Orange and red disasters of the world, and maps asked of Copernicus | 1 h | GDACS; Copernicus Emergency Management Service |
| `local_news` | Headlines of seven local papers, placed on the town they are about; from fifteen papers of the other provinces of the north-west only accidents, fires, bad weather and rescues | 30 min | Headline, link and time only, kept for three days; what a paper says, not a checked fact |
| `home_line` | Whether the Internet line of the house works, its answer time, and whether well-known sites answer | 1 min | Opens a connection to three public resolvers (Cloudflare, Google, Quad9) and, every 5 min, to nine sites; sends nothing |
| `atlas` | RIPE Atlas probes within 300 km: on or off, by operator, and their ping to two root servers within 60 km | 10 min | Places rounded to about 1 km; a drop is at least 3 probes and 30% together |
| `networks` | Operators and provinces: networks announced and answering, against the day before | 20 min | IODA; a small fault does not show |
| `exchanges` | Traffic of the exchanges in Milano (MINAP) and Roma (Namex) | 15 min | |
| `services` | Faults reported by Google, Apple, Cloudflare, AWS, Azure and others | 15 min | What they say of themselves, often late |
| `blocked` | Countries where WhatsApp, Telegram, Signal, Messenger or Tor usually fail | 6 h | OONI, **non-commercial use only** (CC BY-NC-SA) |
| `cf_radar` | Outages confirmed by Cloudflare with their cause, drops in traffic, route hijacks and leaks that touch Italy | 30 min | Off until you set a token; **non-commercial use only** (CC BY-NC) |
| `cyber` | Warnings of CSIRT Italia | 1 h | |
| `lightning` | Lightning over Europe, from Meteosat | 7 min | 5 to 10 minutes late; places within several kilometres, flashes inside clouds included |
| `clouds` | Infrared picture of the clouds over Europe | 15 min | One every half hour, kept for a day; low clouds and fog do not show |
| `fires` | Fires and other heat sources over Europe, from two satellites; with the forecast wind, where their smoke would go in the next six hours | 90 min | NASA FIRMS; about 3 hours late, blind under clouds; tells a familiar source from a new one |
| `fires_now` | Large fires over Europe, followed every ten minutes with their power | 10 min | Meteosat, through EUMETView; about half an hour late, notices only large fires; told only when seen twice |
| `storm_cells` | Outline, direction, speed and age of each storm cloud over Europe, and whether one with lightning comes towards home | 10 min | Meteosat and NWC SAF, through EUMETView; a new scan every 15 minutes |
| `fog` | Banks of fog within 180 km, visibility at the airports, stretches of motorway in the fog | 15 min | Meteosat through EUMETView and airport reports of NOAA; no picture at dawn and dusk, nothing seen under high clouds |
| `scenes` | When each satellite last saw the ground around home, how much of it and how much under cloud; the pictures are shown on the desk | 10 min | Meteosat through EUMETView, NASA GIBS, Sentinel-1, Sentinel-2 and Landsat through the Planetary Computer of Microsoft, a **preview** that may change or stop; map of the Piedmont Region |
| `flood_seen` | Water on the ground within 50 km, by day, by night and through cloud | 1 h | Copernicus GFM, radar of Sentinel-1, CC BY 4.0; a pass about every other day, some hours late |
| `sirens` | Air alerts in Ukraine, by region | 3 min | Two **unofficial** services, one in reserve; never use it for safety |
| `easa_airspace` | EASA bulletins on airspace over conflict zones | 6 h | |
| `infrastructure` | Submarine cables and landing points, pipelines, platforms, wind farms, military areas at sea, nuclear plants | 7 days | TeleGeography, **non-commercial use only** (CC BY-NC-SA), and EMODnet; no military areas for Italy |
| `openwaters_ais` | Every ship in seven European seas (no pleasure craft); a history of listed, military, rescue, works and drifting ones | 15 min | Free for non-commercial use |
| `ship_lists` | Sanctioned ships, "shadow fleet" and port detentions, by IMO number | 1 day | OpenSanctions, **non-commercial use only** (CC BY-NC); turn it off otherwise |
| `aircraft_list` | Operator and role of 17,000 military, state and rescue aircraft | 1 day | plane-alert-db, ODbL |
| `meshmonitor` | Mesh nodes from your own MeshMonitor | 5 min | Off until configured, private |
| `alerts` | Not a source: tells your phone what the situations say, see [Alerts on the phone](#alerts-on-the-phone) | 1 min | Asks nothing of anybody |
| `situations` | Not a source: the rules that join all the others | 1 min | Asks nothing of anybody |

### When a source fails

`/status` lists the sources, those in trouble first. "Details" shows since when it fails, which errors
were seen and where the program stopped, until a week after it works again. A button copies a request for
the AI assistant you prefer, with all of that, the versions and, if you want, the code of the source. Keys,
the place of the house and addresses of the home network are taken out; read it before you send it anyway.
Nothing is sent by Chainhome.

### Request limits

| Provider | Published limit | Chainhome uses |
|---|---|---|
| adsb.lol | 500 a day per address, all programs together | 382 a day |
| adsb.fi | 1 a second | 1 a minute |
| TomTom | 2,500 incident readings, 20,000 routes and 200,000 map tiles a month (free plan) | Stops at 2,400, 19,000 and 190,000; at most 80 readings, 1,200 routes and 12,000 tiles a day |
| FlyItalyADSB | 30 a minute and 300,000 a month per key | 75,000 a month at most |
| Open Waters | 20 area queries a minute per address | 7 every 15 min, plus 1 when you open a ship |
| Open-Meteo | 10,000 calls a day, where each place may count as one; non-commercial use | About 5,000 a day at most |
| Others | None found | 50 to 900 a day each |

Do not run two copies behind the same connection. When a source asks to wait, Chainhome waits,
also across restarts, and a restart does not repeat a request that is not due yet.

## Forecasts with a score

"In arrivo", in the path "Situazioni", tells what is on its way to the house, and how often it was right.

- **Rain or a storm within the hour.** The last picture of the radar is laid over the one of twenty minutes before
  to find how the rain moves; what stands upstream now is expected here. It cannot see storms born on the spot. On
  14,500 cases of two winter days of the German radar, 73 warnings in 100 were right and 40 arrivals in 100 were
  foreseen, half of them within five minutes of the time told.
- **Rain in the day**, said at six in the morning by the model ICON-2I and judged by the nearest rain gauge.
- **A wave down the Scrivia**: a rise of half a metre in two hours upstream is expected at the next gauge. The times
  are a first guess from the length of the river, and are learnt from the waves that are seen.

Each forecast is kept with its outcome: right, false alarm, or missed when something came without a word. Where
pictures or gauges were lacking nobody is judged.

## The settings

At `/settings`, or from the gear of the home page: where home is (an address, the map or coordinates), where you
usually drive to, the train stations to follow, and which sources to switch off. Saving starts the program again by
itself. What is saved there counts more than the environment, and a button gives the value of the environment back.
It is kept in `settings.json`, in the data volume.

The page has no password, like the rest: keep the program inside the home network or a VPN, or set
`CHAINHOME_SETTINGS=false`. Keys are neither shown nor changed there: they stay in the environment.

## The desk

Every page has the same bar: Now (`/desk`), Paths (`/`), Layers (`/expert`), Sources (`/status`), Settings.

The desk, at `/desk`, is for who knows what to look for. It shows the whole north-west of Italy as it is now, before anything is touched.

- The map moves: the rain of the last hour, and when they are switched on the trains along their lines and the aircraft,
  carried on along their way for at most two minutes between two readings.
- On the far left a narrow bar opens and closes two columns. "Events" has the events, ten at most, the gravest and the
  nearest first; below, what came in during the last 24 hours. Its second tab is "What changed".
- "Show" chooses what is on the map, in four groups: weather, water and land, transport, energy and
  telecoms. Each thing has its
  switch and says how many there are; "only these" leaves one group alone. At first it shows rain, temperatures,
  storms, earthquakes, fires and power cuts; trains, aircraft and ships are there for who asks for them. The events of
  the list always stay on the map. Below 1480 pixels the column lies over the events instead of beside them.
- "Fuel stations" has those within 25 km of home and in its whole province, in green the cheaper ones; the two prices, petrol and diesel, appear from
  close by. "Internet probes" has the RIPE Atlas probes that are connected or went off in the last half hour.
- From afar only some of the cameras, stations, probes and fuel stations are drawn, always with those in trouble: the
  map stays readable and light. The numbers beside the switches count all of them.
- What is open and what is shown is kept in the browser.
- "Wind, moving" draws the forecast of this hour (ICON-2I) as grains that move, with colours for its strength; over the
  rain or a picture from space only the grains. "Wind stations" has what is measured.
- A card opened from a tile speaks of the same area and gives the same figure; what is further away stands apart, under its
  own heading. With a theme open the map keeps all its marks, but only those of the theme have a label.
- The roads are told motorway by motorway, each with its sign: a click opens its notices and moves the map there. The sign
  stands beside the event everywhere, on the map too: green for motorways, blue for the other roads.
- What stands in the list counts for somebody: how serious it is, for how many and how near are weighed together, so a queue
  at 15 km comes before snow on a pass at 160. What is serious for a whole region keeps its place from any distance.
  One late train is not an event; a line is, when at least three trains, and two in five, are 10 minutes late or more. A
  fault with fewer than 50 customers counts only within 12 km.
- The notices of one motorway are one line: a click shows them all, on the map too.
- Every event has an icon for what it is, after the Italian road signs where there is one (accident, queue, works, falling
  rocks, side wind, no entry), the same in the lists and on the map. The ground of the sign says how serious it is: red, amber,
  dark. The drawings are in `glyphs.js`.
- "What has changed" says each thing in words ("River rising at Tornolo") and opens its card with a click. It keeps to the
  north-west, and the rivers to 110 km, as their tile does.
- The page `/desk` is called "Situation room". The home page shows its first three lines under "Worth watching": a click opens
  that event there.
- The card of an event always has the same order: the event, who confirms it, the nearest camera, the weather, what is close by.
- The tiles say how much and where: the share of the trains around here that are late and the line with most of them; the
  town or the province where most of a power cut is, and how it compares with the usual (after ten days of readings); the
  strongest gust. A warning has the colour of its level.
- "Weather at home" opens the weather now, the next 36 hours and the next five days. "Alerts" has one row for each zone,
  by colour: what is feared, where, until when.
- On the right a tile for each subject, with its figure and a small drawing. Colour says only how serious it is. A tile
  without data is left out; each opens its marks and its charts.
- "What changed" compares now with 1, 3, 12 or 24 hours ago within 200 km: what is new or worse, and what is over or
  better. It looks at roads, power cuts, late trains, rivers, temperature, wind, air, warnings, earthquakes, networks
  and situations (`/api/changes`). A measure with no reading from that time is
  left out, not guessed; a notice without a starting time counts from when it was first read, so just after a stop of
  the program it can look newer than it is.
- Below the map a strip of cameras; "Open the grid" shows them large. They are chosen by where they are: the whole
  north-west, what the map shows, the nearest to home, a town, or a motorway in order of kilometre. A place can be
  added by name. First come those next to an accident. The choice stays in the browser.
- At the top, how many seconds ago the page read its data.
- The card of an event starts with a box that has what matters most: what, where, since when, when it should end, how
  serious, who says so. Then the nearest camera and the weather, in the opposite order when the weather may be the cause;
  the proofs are at the end. A power cut also tells how it is going, with the customers counted every half hour (the last
  twelve hours). Wind and lightning count as a possible cause of a power cut only within 20 km of it and in
  the three hours before.
- A click on an event opens its card, and marks on the map the camera the card shows: why it is listed, the nearest camera on the same road, the weather measured near
  there, the other events close by, and what was already recorded at that place in the last thirty days (`/api/past`).
- A click anywhere on the map tells what is there, and leaves a sight on the chosen point; a click on the sight closes it.
  A click on the house tells the same of home.
- "Background", in the bar on the left, changes what lies under the marks: the dark map, the map of the Piedmont Region, or a picture
  from space. Meteosat gives one every ten minutes (visible, thermal, fog by night); NASA one a day (visible, snow,
  thermal by night, lights of the towns); Sentinel-2, Landsat and Sentinel-1 one every few days, with 10 to 100 m of
  detail (visible, infrared, strength of the plants, moisture and burns, temperature of the ground, radar). The label
  starts with the date, and says how much of the area around home was seen and how much of it under cloud. The page
  opens the best recent pass, not simply the last one; the others are one click away. Closing its window leaves the
  picture, with a small label that opens it again; "Dark map" takes it away. Pictures are never stored.
  "Compare" lays an earlier picture of the same kind on the left half: the line between the two is dragged, or moved
  with the arrows, and either date can be changed.
- The search (key `/`) understands plain words: "cameras A7", "late trains", "Genoa". The names of places are asked
  to OpenStreetMap only when Enter is pressed.
- The bars at the bottom say how many events the list had at each of the last 24 hours: a click shows that hour again.
- The traffic of TomTom, whose free readings are counted, is asked for only when the tile of the motorways is opened.

## The guided view

The home page, at `/`, shows the same data to people who do not want to choose layers; the map with every layer is
at `/expert`, the sources at `/status`. Nine paths (local news, energy, the Internet, travel, rain and
rivers, above us, the land, the sea, Europe today) have a few steps each. A step shows one thing
on a dark relief map, with the few events that matter and one button to go on. The page is in Italian or
English, after the language of the browser, and gets lighter by day and darker by night. The home page loads no live map: its background is drawn once and kept
in the browser, and its headlines are read again every five minutes.

![The guided view](images/percorsi.jpg)

It opens around the home of the settings; the sea path opens where the nearest ships are. When all the
sources of a step have stopped, the step says so and never calls the situation quiet. The relief comes
from [Terrain Tiles on AWS](https://registry.opendata.aws/terrain-tiles/), so the browser of the reader
asks `s3.amazonaws.com` for it.

"Play back the day" shows the last 24 hours in steps of ten minutes, for the steps whose past is recorded.
"Find a place" tells everything again around another place; sources that cover only the area of home say so
there. Road notices and camera names of the Italian sources are put in plainer words, and the card of a
notice keeps the original.

Trains are drawn as convoys lying on the rails: white at the front, coloured by their delay, keeping to the
left as Italian trains do. From afar they are longer than they are, or nobody would see them; from close by
they have the length of a real one. Their position is estimated. Both views share shapes and colours, in
`static/symbols.js`.

Charts and tables lie in a panel over the part of the map that is not needed; "Nascondi" folds it. On a phone they
stay in the list.

**Radar**, on the home page, keeps home still in the middle of the screen. The wheel, or two fingers, is its only
control: from far it shows what crosses Europe (military flights, jamming, air alerts, storms), then what threatens
the region (rain, rivers, fires, earthquakes), close by trains, roads, cameras and pumps. The list beside it counts
what lies within the distance you see. With "Find a place" the centre is that place.

On a phone, open the home page and choose "Add to Home Screen" from the browser menu. On an iPhone it then opens
like an app; Android does the same only over HTTPS, and over plain HTTP keeps a simple shortcut.

"Is it normal?" compares what is measured now with the same hour of the days before, up to eight weeks
back: working days with working days where that matters, and against the median, so one wild day changes
nothing. It judges only after 10 days (8 working days, or 6 weekend days, for what follows the week) and
says how far it has got until then.

## Situations

A source says one thing. Every minute the rules in `situations.py` put together the signals about the same
fact: a line stopped near Milan, ten trains late here and a headline are one situation, not three. They look
for earthquakes, storms, floods, fires, power cuts, Internet faults, trains, roads, smog, official warnings,
strain on the grid, disturbed GPS, space weather, rescue aircraft, disasters and military activity above the
usual. Each situation has:

- **proofs for and against**, with source, time and link. Two sources that repeat each other count once;
- **certainty**: to be confirmed, likely or confirmed, from those proofs;
- **gravity**, 0 to 4;
- **what it means for the house**, 0 to 3: nothing, watch, get ready, act. What is to be confirmed never goes
  over 1, what is likely never over 2. A river counts more if the home is in a flood zone, a fire if the wind
  blows the smoke this way.

A situation closes by itself when no signal comes for a while. If the source that follows it stops answering
it stays open, and says so. "No situation" means none in the data collected, never that all is well: sources
that do not answer are listed. Situations are kept for good, so that the rules can be judged later.

The guided view has a path for them ("Situations"); the "Alert" view of the map lists them in a box. The gravity of an
earthquake at home is a rough estimate from magnitude and distance (Musson, 2005).

## Alerts on the phone

A message when a [situation](#situations) begins, one if it gets worse, one when it is over. Never
for what is still to be confirmed, never more than six in an hour (what asks to act at once always
passes), and from 23 to 7 only what is serious. On `/settings` you choose among:

- **Few**, the default: only what asks something of the house, to get ready or to act.
- **More**: also serious situations nearby.
- **Off**.

Until an address is given, alerts are only written down on that page: look for some days at what
would have rung, then connect the phone. With Home Assistant:

1. Create an automation (Settings, Automations, three dots, *Edit in YAML*) and paste this, with
   the name of your phone and a long code of your own in place of `chainhome-CHANGE-ME`. The code
   is the only key: treat it as a password.

   ```yaml
   alias: Chainhome alerts
   mode: queued
   triggers:
     - trigger: webhook
       webhook_id: chainhome-CHANGE-ME
       allowed_methods: [POST]
       local_only: true
   actions:
     - action: notify.mobile_app_YOUR_PHONE
       data:
         title: "{{ trigger.json.title }}"
         message: "{{ trigger.json.message }}"
         data:
           tag: "{{ trigger.json.id }}"  # each situation keeps one notification
           channel: "{{ 'alarm_stream' if trigger.json.critical else 'Chainhome' }}"  # Android
           ttl: 0
           priority: high
           clickAction: http://CHAINHOME:8095/  # Android; on iPhone the name is "url"
   ```

2. Put `http://HOME-ASSISTANT:8123/api/webhook/chainhome-CHANGE-ME` in `CHAINHOME_ALERT_WEBHOOK`.
3. Press **Send a trial** on `/settings`. Home Assistant says yes to a wrong code too: what counts
   is the phone.

Any other program works: it gets a POST with `id`, `what` (`start`, `worse`, `over`, `test`),
`kind`, `house` (0 to 3), `level` (0 to 4), `title`, `message` and `critical`. If it does not
answer, the message is tried again every minute while the situation is open. These messages help;
they do not replace IT-alert, 112 or the notices of your town.

### Drills

In the settings, "Emergency drills" puts invented emergencies through the real rules and the real alerts: a power cut, an
earthquake, a flood of the river, a thunderstorm, a fire, and a false alarm that must ring nobody. Each is played in a
database of its own, in memory, so nothing touches the data and no message leaves. They also run among the tests, so a
change that breaks a rule for a rare fact is noticed before the fact happens.

## On the map of ATAK

With `CHAINHOME_TAK=true` Chainhome also behaves as a small TAK Server that only gives: open
situations, new heat sources and where their smoke would go, earthquakes, military and nearby
aircraft, ships of interest, within `CHAINHOME_TAK_REACH_KM` (300) of home, renewed every thirty
seconds. What is over leaves the map by itself.

In ATAK: Settings, Network Preferences, Network Connection Preferences, *Manage Server
Connections*, add. Address: the host of Chainhome. In the advanced options choose **TCP** and the
port of `CHAINHOME_TAK_PORT` (**8187**), and switch off authentication.

- There is no password and no encryption: home network or VPN only. Never open this port to the
  Internet. A situation such as "the line of the house is down" is drawn where the house is.
- What the phone sends, its own position included, is thrown away unread. Nothing is stored.
- Military aircraft and ships are marked *unknown*, civil ones *neutral*: ADS-B and AIS do not tell
  a friend from a foe.
- Positions of your mesh, webcams and TomTom data are never sent.

## The map

The panel lists the layers in groups. A folded group says in words what it shows and which source does not
answer. The arrow beside a layer explains it and shows its colours, which are also filters: switch one off to
hide, for example, only transport aircraft or rivers without thresholds. Filters change the map, not the counts.

Under each layer that is on you read how old its data are, in yellow when they are too old or the source is silent.
The arrow also gives, for each source, the time of the data, when it was last read and how often it is read.

The **Events** tab lists what happened in the layers that are on. In Home it reaches 150 km, which you can change;
serious events are listed from anywhere, except closed roads.

The **Changes** tab is the "What changed" of the desk. The buttons over the map open the same grid of cameras and the
same backgrounds, with the comparison of two pictures.

The presets choose the layers and the area together:

- **Alert** draws only what is out of the ordinary: rivers above guard level, new heat sources, accidents and queues,
  very slow roads, trains half an hour late, power cuts, networks and probes with trouble, warnings. An empty map is good
  news, as long as the sources answer.
- **Transport**: aircraft, trains, ships, road incidents, traffic speed and motorway cameras.
- **Weather**: radar, lightning, clouds, cities, rain gauges, rivers, warnings and weather webcams. Air pollution covers the
  whole map, so it is off until you want it.
- **Wind**: grains that move with the wind, and its strength in colours, hour by hour for the next twelve.
- **Energy**: electricity in Italy with its charts, power cuts and fuel prices.
- **Networks**: Internet and electricity.
- **Military**: aircraft, ships, jamming and air alerts over Europe.

A layer you switch on by hand in Alert shows everything it has. What you change by hand is kept with that preset; colours switched off count for all of them. "Undo changes" brings
back the original.

The bar at the bottom is one clock for every layer. Drag it, or press play, to see the last hour, 6 hours, day
or week again: aircraft and ships of interest with their paths, radar, GNSS quality, rivers, air alerts and events.
Other ships, weather in cities, air pollution and mesh nodes have no stored past, so they disappear while the
clock is moved back. Radar pictures, clouds and fires go back one day. Between two reports an aircraft is drawn as if it
had flown straight.

The home page shows the weather radar, aircraft, ships, earthquakes, alerts, outages, GNSS quality, river levels,
weather, fires, air alerts, air pollution and mesh nodes, with rings at 50, 150 and 300 km from home. The list of sources is at `/status`.

- The radar picture joins both Arpa Piemonte radars and shows the strongest echo at any height, every
  5 minutes. It is 5 to 20 minutes old. Echoes that do not look like rain are
  removed, but some can remain, and rain far away or behind a mountain can be missed. The two blue
  circles are the limit of what the radars see.
- A river gauge is coloured by its own alert thresholds (attention, guard, danger). The zero of a
  gauge is arbitrary, so two gauges cannot be compared, and grey means that no threshold is
  published. Open a gauge to see its last 24 hours against the thresholds.
- Air pollution is a model on a grid of about 11 km, sampled every 40 km: it shows the general
  situation, not your street. Colours follow the European Air Quality Index.
- Click an empty point, or "What happened around here?" in any card, to see everything recorded
  around it in time order, and the cables, pipelines and other fixed things nearby. Outages count for
  the whole country and space weather for everyone. Ships in the list are only the ones of interest.
- Named submarine cables follow **schematic** routes, sometimes tens of kilometres from the real
  ones, so no distance is given. Surveyed routes come from sea charts, mostly French, and often have no name.
  The card of a ship says when it is within 3 km of a surveyed cable, a pipeline or a military area.
- Road bulletins come in words. Junctions are placed exactly; a street is shown in the middle of its
  town, and a bulletin whose place is not found is left out. Within 250 km of home everything is kept,
  farther away only sudden closures. Nobody publishes the end of a queue or an accident, so a
  bulletin leaves the map after three hours, or at the end it states.
- The grid frequency makes an event when it leaves 50 Hz by 0.2 Hz, or stays 0.05 Hz away for 15 minutes or 0.1 Hz
  for 5, the "alert state" of the European rules. It does not say where the cause is.
- Railway notices give no coordinates. The stations they name are looked up in an open list; if only the line is
  named, the mark is halfway between its ends and the card says so. The boards of the stations
  come from RFI, not from ViaggiaTreno, which turns away programs that say who they are.
- Moving trains are an estimate: nobody publishes their position. Each is placed by the clock between two stops, along
  the tracks of OpenStreetMap, with the delay last read. Freight trains, and trains that stop at none of the stations
  you follow, do not appear.
- Three trains that stop within 30 km of home, cancelled or 30 minutes late, make one event, six a serious one. It stays
  the same event until an hour passes without such delays. The numbers are a first guess, to be tuned.
- A strike that leaves the calendar before it starts is taken as called off.
- Cameras are only those that an operator publishes on purpose. Opening one makes your browser load the clip
  from the operator. No terms of use were found for the clips of Autostrade per l'Italia: they are
  linked, not copied. Any card within 15 km of a camera offers the nearest one.
- Windy webcams need your own free key, which stays on the server and is never sent to the page. The
  picture opens from Windy when you ask, is never stored, and links back to Windy as its terms ask.
  Without a key the layer is hidden.
- From above fog and low clouds look the same: a bank is fog where the nearest airport under it, within 60 km, or a notice
  of fog on a road says so. Tried on ten days of December by hiding one airport at a time: of 33 times that the program
  said fog there was fog 27 times, mist 3, clear air 3.
- Water seen from space is a flood when at least 3 km² of it, and 60% of all that is seen, stands in the official flood
  zones. Tried on a year of maps and on two real floods: in those of November 2019 and October 2020 the share was 97% or
  more, in the rice fields of spring at most 46%.
- A storm seen by Meteosat is told when it has lightning and its outline, moved at its own speed, reaches home within two
  hours.
- A thunderstorm becomes an event when lightning is seen within 50 km of home, more serious within
  15 km. It is one event until 45 minutes pass without a flash. Do not use it to decide whether it is safe outdoors.
- A heat source is "familiar" when it was seen in the same place at least four days apart, as a
  steelworks is. A new one becomes an event within 150 km of home, or anywhere above 300 MW.
- Air alerts become events only for the regions of Ukraine next to NATO countries, or when at least
  15 regions are on alert at once. Regions on alert for over a month are drawn faintly and not counted.
- "Circling" means at least 15 minutes inside a circle of 10 km, judged from positions about 5 minutes
  apart. Lessons around an airfield, gliders and ultralights are left out. An owner who asked not to
  be followed is shown without a name.
- News of violence is off by default: a machine classifies it, and it is often wrong.
- An outage colours the whole country: where exactly is not known.
- A ship is "drifting" when it is large, says it is under way, moves at less than 4 knots for 40
  minutes, and is neither near its port nor among ships at anchor.
- A ship is "listed" by the IMO number it declares. That number can be false or mistyped, and being
  "of interest" to one country is not a sanction: open the source before drawing conclusions.
- Opening an aircraft asks planespotters.net for a photo, which your browser then loads from there.
- Every card gives the coordinates, the name of the place and links to other maps. The name comes from
  OpenStreetMap Nominatim, which therefore receives the points you open and the places you search
  for, at most one a second. Mesh nodes are never sent.
- The background can be a clear satellite mosaic (Sentinel-2 cloudless 2025 by EOX, 10 m, **non-commercial
  use only**, CC BY-NC-SA) or a real pass by day from NASA GIBS (30 m close up, 250 m from afar).
  Your browser loads both from there. A pass comes every few days and shows whatever clouds there were.
- Your browser loads the background map from [OpenFreeMap](https://openfreemap.org), which
  therefore sees the area you look at. Without it, the page still works with plain borders.

## Install

The image is `ghcr.io/mmesenasco/chainhome`, for x86-64 (`linux/amd64`).

**Swarm or Portainer:** use [`deploy/stack.yml`](../deploy/stack.yml).
**Plain Docker:** use [`deploy/compose.yml`](../deploy/compose.yml).

In Portainer, paste the stack file and set `CHAINHOME_NODE` to the hostname of the x86-64 node.
Data go to the Docker volume `chainhome_data`, so there is nothing to prepare on the host.

To keep the data in a folder instead, for example on a larger disk, create it first and set
`CHAINHOME_DATA` to its path. The container runs as user 10001, which must own the folder:

```bash
sudo install -d -o 10001 -g 10001 /srv/data/chainhome
```

Use a local disk either way: SQLite is not safe on a network share.

Then open `http://HOST:8095`. Every source should turn "ok" within a few minutes.

To check sources by hand:

```bash
docker exec CONTAINER chainhome once ingv ioda
```

> **There is no login.** Keep it on your LAN or VPN. Do not publish it through a reverse proxy
> without adding authentication.

## Using it elsewhere

Set `CHAINHOME_PROFILE` to `europe`, and `CHAINHOME_LAT` and `CHAINHOME_LON` to your own position.

| Profile | Sources |
|---|---|
| `tortona` (default) | All of them |
| `europe` | All except `arpa_radar`, `omirl`, `arpa_rivers`, `emilia_rivers`, `lombardy_rivers`, `roads`, `road_flow`, `rail`, `trains`, `strikes`, `local_news`, `networks`, `exchanges`, `cyber`, `dpc_bulletin` and `ingv`, which only make sense in Italy |

`CHAINHOME_ENABLED` turns single sources back on. From Rome, for example:
`CHAINHOME_ENABLED=ingv,dpc_bulletin`.

`openwaters_ais` watches seven fixed areas: the Ligurian Sea, the Sicily Channel, Gibraltar, the
Channel, the Baltic, the Aegean and the Black Sea.

### Contributing

New sources go where they help Tortona first, and there is no promise of support. Pull requests for
other areas are welcome when they:

- are one collector with `local = True`, tested against a saved response
- use a source whose terms allow it, with its attribution
- come from somebody who will fix it when the source changes

[Bring Chainhome to your area](your-area.md) goes from the settings to a whole collector, step by step.

A local source that breaks and that nobody fixes will be removed.

## Settings

All optional, as environment variables.

| Variable | Default | Meaning |
|---|---|---|
| `CHAINHOME_PROFILE` | `tortona` | `tortona` or `europe`, see [above](#using-it-elsewhere) |
| `CHAINHOME_LAT`, `CHAINHOME_LON` | Tortona town centre | Centre of the rings, required by the `europe` profile |
| `CHAINHOME_ENABLED` | | Local sources to turn on in the `europe` profile, comma separated |
| `CHAINHOME_DISABLED` | | Sources to turn off, comma separated. Always wins |
| `CHAINHOME_RADAR_RETENTION_DAYS` | `5` | Days of radar volumes to keep, about 2.5 GB each |
| `CHAINHOME_RADAR_MAX_GB` | `50` | Size limit of the radar archive, oldest deleted first |
| `CHAINHOME_MIN_FREE_GB` | `5` | Pause the radar archive below this free space |
| `CHAINHOME_RETENTION_DAYS` | `730` | Events and series |
| `CHAINHOME_TRACK_RETENTION_DAYS` | `180` | Positions and grid cells |
| `CHAINHOME_THEATRE_BBOX` | `34,-25,72,45` | South, west, north, east |
| `CHAINHOME_OMIRL_BBOX` | `44.35,8.6,44.95,9.4` | Same order |
| `CHAINHOME_CLOUDFLARE_TOKEN` or `..._TOKEN_FILE` | | Free Cloudflare API token with the single permission Account > Radar > Read, from [dash.cloudflare.com](https://dash.cloudflare.com/profile/api-tokens) |
| `CHAINHOME_OPERATORS` | Eolo, TIM, Fastweb, Vodafone, WindTre, Iliad, Tiscali | Networks to follow, as `Name\|AS number`, comma separated, at most 12 |
| `CHAINHOME_NEWS_FEEDS` | Seven papers around Tortona | RSS feeds as `Name\|https://address`, comma separated, at most 12. For none, add `local_news` to `CHAINHOME_DISABLED` |
| `CHAINHOME_MESHMONITOR_URL` | | For example `http://192.168.1.10:8080` |
| `CHAINHOME_MESHMONITOR_TOKEN` or `..._TOKEN_FILE` | | Token of a read-only MeshMonitor user (4.13 or later) |
| `CHAINHOME_MESHMONITOR_SOURCE` | `default` | MeshMonitor source id |
| `CHAINHOME_MY_WEBCAMS` | | Webcams of your own choice, separated by `;` and at most 40: `Name\|latitude\|longitude\|address of the picture\|owner\|page`. The picture opens in the browser from the owner's site and is never copied. Ask the owner first if others will see your map |
| `CHAINHOME_WINDY_KEY` or `..._KEY_FILE` | | Free key for the Webcams API, from [api.windy.com](https://api.windy.com/keys) |
| `CHAINHOME_FLYITALY_KEY` or `..._KEY_FILE` | | Free key for a second network of aircraft receivers, from [flyitalyadsb.com](https://flyitalyadsb.com/data/api/) |
| `CHAINHOME_WUNDERGROUND_KEY` or `..._KEY_FILE` | | Free for who sends a station to Weather Underground: [Member settings, API keys](https://www.wunderground.com/member/api-keys) |
| `CHAINHOME_WUNDERGROUND_STATION` | | The ID of your station there |
| `CHAINHOME_TOMTOM_KEY` or `..._KEY_FILE` | | Free key for traffic, from [my.tomtom.com](https://my.tomtom.com); the Traffic API and the Routing API are needed. Give it to nobody: with a key others can use up your readings |
| `CHAINHOME_TRIPS` | Milano, Genova, Alessandria, Piacenza | Where you usually drive to, for the travel times: `Name\|latitude\|longitude`, separated by commas, at most six |
| `CHAINHOME_TAK` | `false` | `true` opens the feed for [ATAK](#on-the-map-of-atak) |
| `CHAINHOME_TAK_PORT` | `8187` | Its port on the host |
| `CHAINHOME_TAK_REACH_KM` | `300` | How far from home it reaches |
| `CHAINHOME_ALERT_WEBHOOK` or `..._WEBHOOK_FILE` | | Where alerts are sent, see [Alerts on the phone](#alerts-on-the-phone) |
| `CHAINHOME_ALERTS` | `few` | `off`, `few` or `more`; also on the page |
| `CHAINHOME_ALERTS_NIGHT` | `true` | Silence from 23 to 7 except for what is serious; also on the page |
| `CHAINHOME_SETTINGS` | `true` | `false` closes the page of the settings to changes |
| `CHAINHOME_ENTSOE_TOKEN` or `..._TOKEN_FILE` | | Free token for electricity in Italy: register on [transparency.entsoe.eu](https://transparency.entsoe.eu), ask for API access by email, then make the token in your account |
| `CHAINHOME_SEISMIC_STATION` | `IV.SARZ` (Sarezzano) | Station of the seismograph, as network and code of [INGV](https://terremoti.ingv.it/instruments), with a broadband sensor (HHZ) |
| `CHAINHOME_STATIONS` | Eleven around Tortona, with Milan, Genoa and Piacenza | Italian stations whose departures are read, separated by commas, at most 16; empty in a `.env` file means the default |
| `CHAINHOME_EXPOSE_PRIVATE` | `false` | Serve mesh positions through the API |
| `CHAINHOME_GEOCODER` | `true` | Names of places and search, from OpenStreetMap Nominatim. `false` sends it nothing |
| `CHAINHOME_LOG_LEVEL` | `INFO` | |

## API

Read-only JSON. `since` is a Unix time and defaults to 24 hours ago.

| Path | Returns |
|---|---|
| `/api/status` | State of every source: `ok`, `stale` (old data), `blind` (no answer), `starting` |
| `/api/events?source=&since=&min_severity=` | Events as GeoJSON |
| `/api/ships` | Last position of every ship and why it is shown, GeoJSON |
| `/api/ships/MMSI` | All that is known about one ship, with its recent path |
| `/api/aircraft/HEX` | Operator, role and photo of an aircraft |
| `/api/trails?source=&since=` | Their paths in the last 24 hours at most, GeoJSON |
| `/api/cells?since=` | GNSS quality per 0.5° cell, GeoJSON |
| `/api/radar?hours=` | Radar pictures of the last hours (24 at most) and where to lay them |
| `/api/stations` | Latest value of each river and rain station, its thresholds and its change in an hour, GeoJSON |
| `/api/here?lat=&lon=&km=&hours=` | What happened around a point, newest first, and what stands there |
| `/api/changes?hours=` | What is new, worse, better or over against 1, 3, 12 or 24 hours ago |
| `/api/situations` | What is going on, with proofs, and what ended in the last seven days |
| `/api/normal` | What is measured now against the same hour of the days before |
| `/api/now/NAME` | Present state of `fires`, `sirens`, `easa_airspace`, `road_flow`, `cameras` or `webcams`, GeoJSON |
| `/api/replay?hours=` | Paths, GNSS quality, river levels and air alerts of the last hours, to play back |
| `/api/lightning?hours=` | Places with lightning: time, latitude, longitude, flashes in five minutes |
| `/api/fog` | Where fog lies, and the stretches of motorway inside it |
| `/api/space` | The ways to look at the ground from space, with the time, the cloud and the cover of each picture; `/api/space/{kind}/{look}/{z}/{x}/{y}.png` is a tile |
| `/api/flood_seen` | The water seen by the last passes of the radar satellite, with its pictures |
| `/api/clouds` | Satellite pictures of the clouds and where to lay them |
| `/api/webcams/ID` | Present picture of a Windy webcam |
| `/api/place?lat=&lon=` | Name of the place at a point |
| `/api/search?q=` | Places with a name |
| `/api/infrastructure` | Cables, pipelines, platforms, wind farms, military areas and nuclear plants, GeoJSON |
| `/api/cables/ID` | Owners, length and landing points of a submarine cable |
| `/api/cities` | Weather now in the cities around home, GeoJSON |
| `/api/records` | How this month, the rivers, the earthquakes and the dust compare with the archives |
| `/api/energy` | The last day of electricity, the prices already set, and a year of fuel around home |
| `/api/wind` | Hours of wind there are, and how to read their files |
| `/api/slides` | The same for landslides |
| `/api/flood` | Map of the zones that a flood can reach, where to lay it, and the level at home |
| `/api/air` | Pictures of air pollution, where to lay them and the values at home |
| `/api/tracks?source=&since=` | Last position of each aircraft or node, GeoJSON |
| `/api/samples?source=` | Series of a source; add `&series=` for its values |
| `/healthz` | Whether the program runs, for Docker. A dead source does not make it unhealthy |

## Backup

Back up `chainhome.db` with SQLite's own copy, which is safe while the program runs:

```bash
docker exec CONTAINER python -c "import sqlite3; \
s=sqlite3.connect('/data/chainhome.db'); d=sqlite3.connect('/data/backup.db'); s.backup(d)"
```

Then let your backup tool collect `backup.db`. The `radar/` folder is large; decide on purpose
whether to include it.

## Development

```bash
uv sync
uv run ruff check .
uv run pytest
CHAINHOME_DATA_DIR=./data uv run chainhome once
```

A collector is one class in `src/chainhome/collectors/`: set a name, an interval and how old its
data may get, and return a `Batch`. Add it to `ALL` in the package's `__init__.py`.

## License

The font of the guided view is [Archivo](https://github.com/Omnibus-Type/Archivo), SIL Open Font License 1.1.

Code: [Apache 2.0](../LICENSE). The navigation-quality rule in `adsb.py` is adapted from
[God's Eye View](https://github.com/bilawalsidhu/gods-eye-view), MIT; see [NOTICE](../NOTICE).
Data keep the terms of each provider, shown on the status page.
