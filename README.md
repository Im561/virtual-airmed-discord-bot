# Virtual Air Med Discord Mission Bot

This bot creates Discord air-med mission cards from your Google Sheets. The simplest flow is `/dispatch base:KAUS`, which shows a dropdown containing only missions that actually exist for that selected base.

It is already configured for these five sheets:

- HEMS Missions — Within 30 Miles of Burnet, TX
- HEMS Missions — Within 30 Miles of KCXO / Conroe-North Houston
- HEMS Missions — Within 40 Miles of KAUS
- HEMS Missions — Within 30 Miles of KGLS / Galveston
- HEMS Missions — Within 40 Miles of 11R / Brenham Municipal

The bot reads each row as a mission and posts a dispatch card like:

- Aircraft
- Base
- Duration
- Priority level
- Objective
- Incident location
- Coordinates
- Patient injuries/presentation
- Hospital / transport destination
- Return airport
- VATSIM RMK line
- Map image with pins

---

## 1. Make the Discord bot

1. Go to the Discord Developer Portal.
2. Create a new application.
3. Open **Bot**.
4. Click **Add Bot**.
5. Copy the bot token.
6. Turn on these bot permissions/intents if shown:
   - Send Messages
   - Use Slash Commands / Applications Commands
   - Embed Links
   - Attach Files

## 2. Invite it to your server

In the Developer Portal:

1. Open **OAuth2 > URL Generator**.
2. Select scopes:
   - `bot`
   - `applications.commands`
3. Bot permissions:
   - Send Messages
   - Embed Links
   - Attach Files
   - Use Slash Commands
4. Open the generated invite URL and add the bot to your server.

## 3. Put your token in `.env`

Copy `.env.example` and rename the copy to `.env`.

Paste your token:

```env
DISCORD_TOKEN=your_token_here
```

Optional but recommended while testing:

```env
DISCORD_GUILD_ID=your_server_id_here
```

Using a guild ID makes slash commands appear almost instantly in that server. Without it, global slash commands can take longer to show up.

## 4. Run it on Windows

Double-click:

```text
run_windows.bat
```

The first time, it installs the required packages. If it creates `.env`, open `.env`, paste the bot token, save, then run the BAT file again.

## 5. Run it on Mac/Linux

```bash
cd virtual-airmed-ready-bot
cp .env.example .env
# edit .env and paste your Discord token
./start.sh
```

## 6. Test in Discord

Run:

```text
/sheetcheck
```

That should show how many missions loaded from each sheet.

Then try:

```text
/mission base:KCXO type:random
/mission base:KCXO type:Motor Vehicle Collision — High-Speed Rollover
/missions base:KCXO
/missionid mission_id:KBMQ-1
```

## 7. How your Google Sheets need to be shared

The bot uses public CSV export, so the sheets need to be viewable by link.

Set each sheet to:

```text
Share > General access > Anyone with the link > Viewer
```

You do **not** need a Google service account for this version.

## 8. Sheet columns the bot understands

It supports your current columns, including:

```text
#
Incident Type
Location
Coordinates (DMS)
Patients
Patient Injuries / Presentation
Injuries / Complaints
Transport Destination
Recommended Transport Destination
FAA Helipad ID
Transport Rationale
Clinical Rationale
Assigned To
Discord User ID
Status
```

You can also add optional columns later:

```text
Aircraft
Base
Duration
Priority
Return Airport
```

## 9. Add or change sheets

Edit:

```text
config/sheets.json
```

Example:

```json
{
  "name": "My New HEMS Sheet",
  "sheet_id": "PASTE_GOOGLE_SHEET_ID_HERE",
  "tab": "Sheet1",
  "base": "KXYZ"
}
```

Then add the base to:

```text
config/bases.json
```

Example:

```json
"KXYZ": {
  "name": "My Base Airport",
  "lat": 27.1234,
  "lon": -80.1234
}
```

## 10. Hospital map pins

The bot always maps:

- Blue = base / return airport
- Red = incident location

It can also map:

- Green = hospital

Hospital pins work when the hospital exists in:

```text
config/hospitals.json
```

If a hospital does not show up on the map, add its name and coordinates there. The mission card will still display the hospital text even without a hospital map pin.

## 11. Troubleshooting

### Slash command is not showing

Add your server ID to `.env`:

```env
DISCORD_GUILD_ID=your_server_id_here
```

Restart the bot.

### `/sheetcheck` says Google returned HTML instead of CSV

The sheet is not public enough for the bot. Change sharing to:

```text
Anyone with the link > Viewer
```

### Map does not show

Make sure the bot has **Attach Files** permission. If you do not want maps, set:

```env
MAP_ENABLED=false
```

### The bot picked the wrong base coordinate

Edit:

```text
config/bases.json
```

### The mission is too long

Discord embeds have limits. The bot automatically puts the main briefing in the embed and sends overflow injury/rationale text as follow-up messages.


## Airport-first mission flow

The cleanest command is:

```text
/dispatch base:KAUS
```

That opens a dropdown showing only active missions from KAUS. It will not show mission types from other bases.

The normal `/mission` command also works base-first:

```text
/mission base:KAUS type:random
/mission base:KAUS type:MVC – Rollover
```

The `type` autocomplete now stays simple: it shows `random` plus exact mission types from the selected base. Broad words like `MVA`, `Cardiac`, or `Drowning` still work if manually typed, but the dropdown itself only shows real mission rows from the selected base.

After editing Google Sheets, run:

```text
/reloadmissions
```
