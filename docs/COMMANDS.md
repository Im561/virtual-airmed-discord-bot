# Discord Commands

## /mission

Pick the base/airport first, then the `type` field will autocomplete mission types from that base.

Examples:

```text
/mission base:KCXO type:random
/mission base:KCXO type:Motor Vehicle Collision — High-Speed Rollover aircraft:AirMed 12 | H145 | N218TX | KCXO Conroe duration:Medium
/mission base:KGLS type:Drowning / Near-Drowning
/mission base:KAUS type:Stroke
```

Parameters:

- `base` — Required. Examples: `KBMQ`, `KCXO`, `KAUS`, `KGLS`, `11R`.
- `type` — Optional. Use `random` or choose one of the mission types shown after selecting a base.
- `aircraft` — Optional. Overrides the aircraft shown on the card.
- `duration` — Optional. Short, Medium, or Long.

## /missions

Shows available mission IDs/types for one base.

```text
/missions base:KCXO
```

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
