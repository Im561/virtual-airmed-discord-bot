# Virtual Air Med Bot Commands

## Simplest dispatch flow

Use this when you want to avoid typing mission types entirely:

```text
/dispatch base:KAUS
/dispatch base:KCXO
/dispatch base:KGLS
```

The bot will show a dropdown containing only missions that actually exist for that selected base. Pick a mission from the dropdown or choose random.

## Base-first mission command

```text
/mission base:KAUS type:random
/mission base:KAUS type:MVC – Rollover
/mission base:KCXO type:STEMI — Cardiac Arrest
```

Pick the base/airport first. Then the `type` autocomplete will only show exact mission types from that base, plus `random`.

Broad words like `MVA`, `Cardiac`, or `Drowning` still work if typed manually, but the dropdown stays clean and only shows actual mission names from the selected airport.

## Show missions for a base

```text
/missions base:KAUS
```

Shows the missions currently loaded for that base.

## Specific mission

```text
/missionid mission_id:KAUS-1
```

## Sheet check

```text
/sheetcheck
```

Checks how many missions loaded from each Google Sheet.

## Reload after editing Google Sheets

```text
/reloadmissions
```

Use this after adding/editing rows in the Google Sheets if you do not want to wait for the cache to refresh.
