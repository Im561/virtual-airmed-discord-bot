# Virtual Air Med Bot Commands

## Main command

```text
/mission base:KAUS
```

This generates one random active mission from the selected base. No mission-type selection is needed anymore.

You can optionally select an aircraft:

```text
/mission base:KAUS aircraft:"AirMed 16 | H145 | N555AM | KAUS Austin"
```

## Alternate dispatch command

```text
/dispatch base:KCXO
```

This does the same thing as `/mission`: it generates a random mission from that base.

## Show available missions

```text
/missions base:KAUS
```

Shows active mission IDs for that base.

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

## Flight plan links

Every mission card now includes:

- **Open VATSIM Prefile**
- **Open SimBrief Dispatch**

The mission card also shows copy-ready values for callsign, aircraft, DEP/DEST, route, and remarks. VATSIM still requires pilot review/submission. SimBrief opens with the mission details prefilled where supported.
