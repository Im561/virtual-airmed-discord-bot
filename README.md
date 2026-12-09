# Virtual Air Med Discord Bot

This bot reads HEMS/air-med missions from Crew Hub (crew.vairmedintl.com) or from your Google Sheets and posts realistic Discord mission cards for Virtual Air Med.

## Crew Hub

With `CREWHUB_API_KEY` set, the bot takes its missions from the Crew Hub mission board instead of the sheets, and two more commands work:

- `/ferries` lists the aircraft on the Crew Hub Ferry Board: where each one is, where it has to go, fly or airlift, priority, deadline, and whether its next leg is open or held.
- `/stats` (optional `year:`) shows vAirMed's totals from accepted Crew Hub reports: flights, hours, missions, ferry legs, patients transported and the other mission numbers, the leaders, the smoothest landing and the busiest airports.

Mission cards from Crew Hub show the mission type, crews still needed and closing time, and add a **Claim on Crew Hub** button. Pilots claim the mission on Crew Hub or in Flight Desk before they fly. `/mission`, `/dispatch`, `/missions`, `/missionid` and `/bases` work as before, with the bases taken from the open Crew Hub missions.

Crew Hub needs AirMedOps 1.3. Railway variables:

```env
CREWHUB_URL=https://crew.vairmedintl.com
CREWHUB_API_KEY=the API key from the Crew Hub profile of the account the bot reads as
# Optional. auto (default): Crew Hub when the key is set. sheets: always the sheets. crewhub: always Crew Hub.
MISSION_SOURCE=auto
```

Any active Crew Hub pilot account works; a separate account for the bot keeps its key apart from anyone's own. Without the key the bot keeps using the Google Sheets exactly as before, and `/ferries` and `/stats` say Crew Hub isn't connected. `/sheetcheck` shows which source is in use and any load error.

Tests for the Crew Hub side run against a local Crew Hub: see `tests/test_crewhub_bot.py`.

The current flow is random-only by base, with an optional duration filter:

```text
/mission base:KAUS duration:random
/mission base:KAUS duration:Short
/mission base:KAUS duration:Medium
/mission base:KAUS duration:Long
```

or:

```text
/dispatch base:KCXO duration:Medium
```

There is no mission-type selection anymore, so users cannot choose a mission type that the base does not offer.

## Main features

- Pulls missions live from your connected Google Sheets
- Generates a random active medevac mission from the selected base
- Optional duration filter: `random`, `Short`, `Medium`, or `Long`
- Shows departure/base, scene, patient info, hospital destination, and return airport
- Adds a map when coordinates are available
- Uses Virtual Air Med callsigns in `MEJxxx` format
- Adds copy-ready VATSIM flight plan details
- Adds quick buttons for VATSIM Prefile and SimBrief Dispatch
- VATSIM button now passes prefill fields in the URL instead of opening a blank page
- Adds `/wx` aviation weather checks using NOAA AviationWeather METAR/TAF data

## Setup

1. Upload these files to GitHub.
2. Deploy the repo on Railway.
3. Add Railway variables:

```env
DISCORD_TOKEN=your_new_discord_bot_token
DISCORD_GUILD_ID=your_server_id
CALLSIGN_PREFIX=MEJ
VATSIM_FLIGHT_RULES=V
VATSIM_VOICE_RULES=V
DEFAULT_CRUISE_ALTITUDE=3000
WX_CACHE_SECONDS=60
```

4. Set Railway Start Command:

```bash
python bot.py
```

5. Redeploy.

## Commands

### Generate a random mission from a base

```text
/mission base:KAUS
```

Optional duration:

```text
/mission base:KAUS duration:Short
/mission base:KAUS duration:Medium
/mission base:KAUS duration:Long
```

Optional aircraft:

```text
/mission base:KAUS duration:Medium aircraft:"AirMed 16 | H145 | N555AM | KAUS Austin"
```

### Alternate dispatch command

```text
/dispatch base:KCXO duration:random
```

### Show missions loaded for a base

```text
/missions base:KAUS
```

### Show one exact mission

```text
/missionid mission_id:KAUS-1
```

### Check Google Sheets

```text
/sheetcheck
```

### Force reload after editing sheets

```text
/reloadmissions
```

### Aviation weather check

```text
/wx icao:KAUS
/wx icao:KCXO
/wx icao:KGLS
/wx icao:KBMQ
/wx icao:11R
```

The `/wx` command pulls the current METAR and TAF from NOAA AviationWeather. Some smaller bases may not have their own TAF/METAR station, so the bot can use configured nearby stations from `config/wx_aliases.json`.


## Callsigns

The bot uses `MEJxxx` callsigns.

Example aircraft option:

```text
AirMed 16 | H145 | N555AM | KAUS Austin
```

Flight plan callsign generated:

```text
MEJ016
```

You can change the prefix in Railway with:

```env
CALLSIGN_PREFIX=MEJ
```

## Flight planning

Every generated mission includes a **Quick Flight Plan** section with:

- Callsign
- Airline/flight number
- Aircraft type
- Flight rules
- Departure / destination
- Altitude / TAS
- Route
- Remarks

It also includes buttons:

- **Open VATSIM Prefile (Auto-fill)**
- **Open SimBrief Dispatch**

The VATSIM button now appends flight plan query parameters such as callsign, flight rules, aircraft, departure, arrival, altitude, TAS, route, remarks, and voice rules. The pilot still has to review and submit the flight plan on VATSIM.

## Google Sheets

Adding rows to the existing Google Sheets does not require a GitHub or Railway update. Use:

```text
/reloadmissions
```

after editing the sheets.

You only need to update files if you add a brand-new sheet/base or change the column format heavily.
