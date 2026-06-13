# Virtual Air Med Discord Bot

This bot reads HEMS/air-med missions from your Google Sheets and posts realistic Discord mission cards for Virtual Air Med.

The simplified flow is now random-only by base, with an optional duration filter:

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

## Setup

1. Upload these files to GitHub.
2. Deploy the repo on Railway.
3. Add Railway variables:

```env
DISCORD_TOKEN=your_new_discord_bot_token
DISCORD_GUILD_ID=your_server_id
CALLSIGN_PREFIX=MEJ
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

## Callsigns

The bot now uses `MEJxxx` callsigns.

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
- Departure / destination
- Route
- Remarks

It also includes buttons:

- **Open VATSIM Prefile**
- **Open SimBrief Dispatch**

VATSIM's prefile page still requires the pilot to copy/review/submit the values manually. The bot cannot force-fill the VATSIM page reliably. SimBrief receives the supported URL fields, including origin, destination, aircraft type, MEJ airline/flight number, registration when available, and route text.

## Google Sheets

Adding rows to the existing Google Sheets does not require a GitHub or Railway update. Use:

```text
/reloadmissions
```

after editing the sheets.

You only need to update files if you add a brand-new sheet/base or change the column format heavily.
