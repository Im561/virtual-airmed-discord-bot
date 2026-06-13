# Virtual Air Med Discord Bot

This bot reads HEMS/air-med missions from your Google Sheets and posts realistic Discord mission cards for Virtual Air Med.

The simplified flow is now:

```text
/mission base:KAUS
```

or:

```text
/dispatch base:KAUS
```

The bot picks a **random active mission** from that base. There is no mission-type filter anymore, so users cannot choose a mission type that the base does not offer.

## Main features

- Pulls missions live from your connected Google Sheets
- Generates a full medevac mission card
- Shows departure/base, scene, patient info, hospital destination, and return airport
- Adds a map when coordinates are available
- Adds copy-ready VATSIM flight plan details
- Adds quick buttons for VATSIM Prefile and SimBrief Dispatch

## Setup

1. Upload these files to GitHub.
2. Deploy the repo on Railway.
3. Add Railway variables:

```env
DISCORD_TOKEN=your_new_discord_bot_token
DISCORD_GUILD_ID=your_server_id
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

Optional aircraft:

```text
/mission base:KAUS aircraft:"AirMed 16 | H145 | N555AM | KAUS Austin"
```

### Alternate dispatch command

```text
/dispatch base:KCXO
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

## Google Sheets

Adding rows to the existing Google Sheets does not require a GitHub or Railway update. Use:

```text
/reloadmissions
```

after editing the sheets.

You only need to update files if you add a brand-new sheet/base or change the column format heavily.

## Flight planning

Every generated mission includes a **Quick Flight Plan** section with:

- Callsign
- Aircraft type
- Departure / destination
- Route
- Remarks

It also includes buttons:

- **Open VATSIM Prefile**
- **Open SimBrief Dispatch**

VATSIM still requires manual review and submission by the pilot. SimBrief opens a dispatch page with the mission details prefilled where supported.
