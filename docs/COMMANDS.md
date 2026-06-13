# Virtual Air Med Bot Commands

## Main dispatch command

Pick the base/airport first, then pick a mission type.

```text
/mission base:KAUS type:random
/mission base:KCXO type:MVA / Crash
/mission base:KGLS type:Drowning / Water Rescue
/mission base:11R type:Agricultural / Ranch
```

The `type` field supports both exact sheet mission names and broad categories.

## Broad type categories

```text
MVA / Crash
Cardiac
Stroke
Drowning / Water Rescue
Burns / Explosion
Fall / Trauma
Industrial / Crush
Agricultural / Ranch
Pediatric
```

These categories match sheet wording such as MVC, Motor Vehicle Collision, rollover, STEMI, ROSC, near-drowning, industrial crush, PTO entanglement, pediatric, etc.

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
