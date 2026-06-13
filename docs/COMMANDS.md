# Discord Commands

## /mission

Generates a random matching mission from the Google Sheets.

Examples:

```text
/mission type:random
/mission type:MVA base:KCXO aircraft:AirMed 1 AW139 duration:Medium
/mission type:Drowning base:KGLS aircraft:H145 Medevac
/mission type:Stroke base:KAUS
```

Parameters:

- `type` — Required. Use `random` for any mission, or type part of the incident name.
- `base` — Optional. Examples: `KBMQ`, `KCXO`, `KAUS`, `KGLS`, `11R`.
- `aircraft` — Optional. Overrides the aircraft shown on the card.
- `duration` — Optional. Short, Medium, or Long.

## /missionid

Displays one exact mission.

```text
/missionid mission_id:KBMQ-1
```

## /sheetcheck

Shows how many missions loaded and example mission IDs.

## /bases

Shows configured bases.

## /reloadmissions

Forces the bot to reload the sheets immediately.
