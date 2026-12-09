# Virtual Air Med Bot Commands

## Main command

```text
/mission base:KAUS
```

This generates one random active mission from the selected base. No mission-type selection is used anymore.

## Duration option

You can still filter by duration:

```text
/mission base:KAUS duration:Short
/mission base:KAUS duration:Medium
/mission base:KAUS duration:Long
/mission base:KAUS duration:random
```

The duration dropdown only shows normal duration buckets and `random`.

## Aircraft option

You can optionally select an aircraft:

```text
/mission base:KAUS duration:Medium aircraft:"AirMed 16 | H145 | N555AM | KAUS Austin"
```

The bot converts the AirMed unit number into a VATSIM-style callsign:

```text
AirMed 16 → MEJ016
AirMed 10 → MEJ010
AirMed 17 → MEJ017
```

## Alternate dispatch command

```text
/dispatch base:KCXO duration:Medium
```

This does the same thing as `/mission`.

## Show available missions

```text
/missions base:KAUS
```

Shows active mission IDs for that base and their duration bucket.

## Load one exact mission

```text
/missionid mission_id:KAUS-4
```

Displays a specific mission by ID.

## Sheet test

```text
/sheetcheck
```

Checks whether the bot can read the connected Google Sheets.

## Reload missions after editing sheets

```text
/reloadmissions
```

Forces the bot to refresh mission rows from Google Sheets immediately.


## Aviation weather check

```text
/wx icao:KAUS
/wx icao:KCXO
/wx icao:KGLS
/wx icao:KBMQ
/wx icao:11R
```

Returns a Discord embed with current METAR, TAF, and a quick decoded summary when the data includes wind, visibility, flight category, temperature/dewpoint, altimeter, and clouds.

For airports without their own station, edit `config/wx_aliases.json` to point the base to a nearby METAR station.

## Flight plan links

Every mission card includes:

- **Open VATSIM Prefile (Auto-fill)**
- **Open SimBrief Dispatch**

The mission card also shows copy-ready values for callsign, aircraft, flight rules, DEP/DEST, altitude/TAS, route, and remarks.

The VATSIM button sends query parameters with the URL. The pilot still reviews and submits the form.

## Crew Hub commands

These need `CREWHUB_API_KEY` (see README).

```text
/ferries
```

Aircraft on the Crew Hub Ferry Board that need moving, with a button to open the board. Claim a leg on Crew Hub or in Flight Desk.

```text
/stats
/stats year:2026
```

vAirMed mission totals from accepted Crew Hub reports.

When Crew Hub is connected, `/mission`, `/dispatch`, `/missions` and `/missionid` use the open Crew Hub missions (IDs like `AM-0012`), and each card has a **Claim on Crew Hub** button.
