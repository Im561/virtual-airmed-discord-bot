"""
Virtual Air Med Discord Mission Bot
Reads HEMS/air-med missions from Crew Hub (when CREWHUB_API_KEY is set) or from public Google Sheets,
and posts Discord mission cards.

Commands:
  /mission base:<airport> duration:<optional> aircraft:<optional>
  /dispatch base:<airport> duration:<optional> aircraft:<optional>
  /missions base:<airport>
  /missionid mission_id:<id>
  /ferries                       (Crew Hub Ferry Board)
  /stats year:<optional>         (Crew Hub mission totals)
  /sheetcheck
  /bases
  /reloadmissions

Made for Google Sheets that look like:
  # | Incident Type | Location | Coordinates (DMS) | Patients | Injuries / Complaints | Recommended Transport Destination | Clinical Rationale
or:
  # | Incident Type | Location | Coordinates (DMS) | Patients | Patient Injuries / Presentation | Transport Destination | Transport Rationale | Status
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import math
import os
import random
import re
import textwrap
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote_plus, urlencode

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
import requests

import crewhub

try:
    from staticmap import CircleMarker, Line, StaticMap
except Exception:  # pragma: no cover - handled at runtime
    StaticMap = None
    CircleMarker = None
    Line = None

BASE_DIR = Path(__file__).resolve().parent
CONFIG_DIR = BASE_DIR / "config"
load_dotenv(BASE_DIR / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("virtual-airmed-bot")

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
GUILD_ID = os.getenv("DISCORD_GUILD_ID", "").strip()
CACHE_SECONDS = int(os.getenv("CACHE_SECONDS", "300"))
BOT_BRAND_NAME = os.getenv("BOT_BRAND_NAME", "Virtual Air Med").strip()
ACARS_REMINDER = os.getenv("ACARS_REMINDER", "Don't forget to start your ACARS!").strip()
FLIGHT_PLAN_RMK = os.getenv("FLIGHT_PLAN_RMK", "Medical Evacuation, vSO - Virtual Air Med").strip()
DEFAULT_AIRCRAFT = os.getenv("DEFAULT_AIRCRAFT", "AirMed 1 AW139").strip()
CALLSIGN_PREFIX = os.getenv("CALLSIGN_PREFIX", "MEJ").strip().upper()
VATSIM_FLIGHT_RULES = os.getenv("VATSIM_FLIGHT_RULES", "V").strip().upper()
VATSIM_VOICE_RULES = os.getenv("VATSIM_VOICE_RULES", "V").strip().upper()
DEFAULT_CRUISE_ALTITUDE = os.getenv("DEFAULT_CRUISE_ALTITUDE", "3000").strip()
DEFAULT_CRUISE_TAS = os.getenv("DEFAULT_CRUISE_TAS", "130").strip()
DEFAULT_EET = os.getenv("DEFAULT_EET", "0100").strip()
DEFAULT_FUEL_TIME = os.getenv("DEFAULT_FUEL_TIME", "0200").strip()
MAP_ENABLED = os.getenv("MAP_ENABLED", "true").strip().lower() in {"1", "true", "yes", "y"}
MAX_BUTTON_URL_LEN = int(os.getenv("MAX_BUTTON_URL_LEN", "500"))
WX_CACHE_SECONDS = int(os.getenv("WX_CACHE_SECONDS", "60"))
WX_USER_AGENT = os.getenv("WX_USER_AGENT", "VirtualAirMedDiscordBot/1.0 contact=discord").strip()

PUBLIC_CSV_URL = "https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={tab}"
AVIATION_WEATHER_API = "https://aviationweather.gov/api/data"

# -----------------------------
# Config loading
# -----------------------------


def load_json(path: Path, default: Any) -> Any:
    try:
        if path.exists():
            with path.open("r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as exc:
        log.warning("Could not load %s: %s", path, exc)
    return default


SHEETS_CONFIG = load_json(CONFIG_DIR / "sheets.json", [])
BASES_CONFIG = load_json(CONFIG_DIR / "bases.json", {})
HOSPITALS_CONFIG = load_json(CONFIG_DIR / "hospitals.json", {})
AIRCRAFT_CHOICES = load_json(CONFIG_DIR / "aircraft.json", [
    "AirMed 1 AW139",
    "AirMed 2 H145",
    "AirMed 3 H135",
    "C6507 AS65",
    "C510 Cessna Citation Mustang",
])
WX_STATION_ALIASES = load_json(CONFIG_DIR / "wx_aliases.json", {
    "KBMQ": "KBMQ",
    "KCXO": "KCXO",
    "KAUS": "KAUS",
    "KGLS": "KGLS",
    "11R": "KCLL",
    "K11R": "KCLL",
    "BRENHAM": "KCLL",
    "XS85": "KSAT",
    "59XS": "KTPL",
    "3T5": "3T5",
})


# -----------------------------
# Data model and helpers
# -----------------------------

FIELD_ALIASES = {
    "number": ["#", "id", "mission", "missionid", "mission id", "number"],
    "incident_type": ["incident type", "type", "title", "scene type"],
    "location": ["location", "incident location", "scene", "scene location", "lz", "landing zone"],
    "coordinates": ["coordinates (dms)", "coordinates", "coord", "coords", "incident coords", "incident coordinates"],
    "patients": ["patients", "patient count", "pt count"],
    "injuries": ["patient injuries / presentation", "injuries / complaints", "injuries", "complaints", "patient presentation", "injury details"],
    "destination": ["transport destination", "recommended transport destination", "hospital", "destination", "receiving hospital"],
    "helipad": ["faa helipad id", "hospital pad", "helipad", "destination pad", "pad"],
    "rationale": ["transport rationale", "clinical rationale", "rationale", "why", "destination rationale"],
    "assigned_to": ["assigned to", "pilot", "crew", "assigned"],
    "discord_user_id": ["discord user id", "discord id", "user id"],
    "status": ["status", "mission status"],
    "priority": ["priority", "priority level"],
    "aircraft": ["aircraft", "assigned aircraft"],
    "base": ["base", "base airport", "departure", "takeoff airport", "departure airport"],
    "duration": ["duration", "length"],
    "return_airport": ["return airport", "return", "rtb", "rtb airport"],
}


def clean_header(value: str) -> str:
    value = (value or "").strip().lower()
    value = re.sub(r"\s+", " ", value)
    return value


def row_get(row: dict[str, str], canonical: str, default: str = "") -> str:
    aliases = FIELD_ALIASES.get(canonical, [canonical])
    normalized_map = {clean_header(k): v for k, v in row.items()}
    for alias in aliases:
        if clean_header(alias) in normalized_map:
            return str(normalized_map[clean_header(alias)] or "").strip()
    return default


def compact_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def short(text: str, limit: int) -> str:
    text = compact_spaces(text)
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def normalize_filter(text: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def value_matches_filter(value: str, needle: Optional[str]) -> bool:
    n = normalize_filter(needle)
    if not n or n in {"any", "all", "random", "none"}:
        return True
    v = normalize_filter(value)
    if not v:
        return False
    return n in v or v in n


# Friendly mission category matching. This lets users type/select broad terms like
# "MVA" even when the sheet row says "MVC", "Motor Vehicle Collision", or "Rollover".
MISSION_TYPE_CATEGORIES: dict[str, list[str]] = {
    "MVA / Crash": [
        "mva", "mvc", "motor vehicle", "vehicle collision", "collision", "rollover", "crash",
        "head on", "head-on", "t bone", "t-bone", "motorcycle", "atv", "bus crash", "18 wheeler", "semi"
    ],
    "Cardiac": [
        "cardiac", "stemi", "heart attack", "chest pain", "arrest", "rosc", "vf", "v fib",
        "cardiogenic", "heart failure", "decompensated hf"
    ],
    "Stroke": ["stroke", "cva", "lvo", "ischemic", "hemorrhagic", "thrombectomy", "aphasia"],
    "Drowning / Water Rescue": [
        "drowning", "near drowning", "submersion", "water rescue", "lake", "river", "boat", "boating", "jet ski", "offshore"
    ],
    "Burns / Explosion": [
        "burn", "burns", "inhalation", "smoke", "explosion", "refinery", "electrical", "electrocution", "blast"
    ],
    "Fall / Trauma": [
        "fall", "trauma", "gsw", "gunshot", "fracture", "amputation", "hemorrhage", "tbi", "head injury", "flail chest"
    ],
    "Industrial / Crush": [
        "industrial", "crush", "trench", "quarry", "construction", "machinery", "plant", "refinery", "entrapment"
    ],
    "Agricultural / Ranch": [
        "agricultural", "farm", "ranch", "tractor", "pto", "organophosphate", "livestock", "horse"
    ],
    "Pediatric": [
        "pediatric", "child", "infant", "toddler", "baby", "school", "youth", "7yo", "8f", "9m", "11m", "5f"
    ],
}


def mission_type_terms(needle: Optional[str]) -> list[str]:
    """Return normalized terms for an exact mission type or a friendly category."""
    n = normalize_filter(needle)
    if not n:
        return []
    terms = {n}
    for label, aliases in MISSION_TYPE_CATEGORIES.items():
        label_n = normalize_filter(label)
        alias_ns = [normalize_filter(a) for a in aliases]
        if n == label_n or n in label_n or label_n in n or n in alias_ns:
            terms.update(alias_ns)
            terms.add(label_n)
    return [t for t in terms if t]


def mission_type_matches(value: str, needle: Optional[str]) -> bool:
    """Match incident types with exact text, partial text, and friendly categories."""
    n = normalize_filter(needle)
    if not n or n in {"any", "all", "random", "none"}:
        return True
    v = normalize_filter(value)
    if not v:
        return False
    if n in v or v in n:
        return True
    return any(term in v or v in term for term in mission_type_terms(needle))


def categories_available_for_types(types: list[str]) -> list[str]:
    """Return friendly category labels that actually have missions in the current base."""
    labels: list[str] = []
    for label in MISSION_TYPE_CATEGORIES:
        if any(mission_type_matches(t, label) for t in types):
            labels.append(label)
    return labels


DMS_RE = re.compile(
    r"(?P<deg>-?\d+(?:\.\d+)?)\s*[°º]?\s*"
    r"(?:(?P<min>\d+(?:\.\d+)?)\s*['’′])?\s*"
    r"(?:(?P<sec>\d+(?:\.\d+)?)\s*(?:[\"”″]))?\s*"
    r"(?P<hem>[NSEW])",
    re.IGNORECASE,
)

DECIMAL_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")


def dms_to_decimal(deg: float, minutes: float, seconds: float, hem: str) -> float:
    val = abs(float(deg)) + float(minutes or 0) / 60.0 + float(seconds or 0) / 3600.0
    hem = hem.upper()
    if hem in {"S", "W"}:
        val *= -1
    return round(val, 6)


def parse_coords(text: str) -> tuple[Optional[float], Optional[float]]:
    """Return (lat, lon) from decimal or DMS text."""
    text = compact_spaces(text)
    if not text:
        return None, None

    dec = DECIMAL_RE.search(text)
    if dec:
        try:
            lat = float(dec.group(1))
            lon = float(dec.group(2))
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return round(lat, 6), round(lon, 6)
        except ValueError:
            pass

    matches = list(DMS_RE.finditer(text))
    lat = lon = None
    for m in matches:
        hem = m.group("hem").upper()
        value = dms_to_decimal(
            float(m.group("deg")),
            float(m.group("min") or 0),
            float(m.group("sec") or 0),
            hem,
        )
        if hem in {"N", "S"}:
            lat = value
        elif hem in {"E", "W"}:
            lon = value
    return lat, lon


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_nm = 3440.065
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return radius_nm * c


def duration_bucket(distance_nm: Optional[float]) -> str:
    if distance_nm is None:
        return "Medium"
    if distance_nm < 12:
        return "Short"
    if distance_nm <= 28:
        return "Medium"
    return "Long"


def priority_from_text(text: str, patient_count: str = "") -> str:
    combined = f"{text} {patient_count}".lower()
    emergency_terms = [
        "arrest", "rosc", "gcs 3", "gcs 4", "gcs 5", "gcs 6", "shock", "bp 72", "bp 78",
        "intubated", "amputation", "tension pneumo", "tourniquet", "hemorrhage", "burns", "drowning",
        "pediatric", "stroke", "stemi", "ejected", "open-book", "flail chest",
    ]
    high_terms = ["fracture", "tbi", "trauma", "rollover", "mva", "collision", "fall", "gsw", "crush"]
    if any(term in combined for term in emergency_terms):
        return "Emergency"
    if any(term in combined for term in high_terms):
        return "High"
    return "Routine"


def priority_color(priority: str) -> int:
    p = priority.lower()
    if "emergency" in p:
        return 0xED4245
    if "high" in p or "urgent" in p:
        return 0xFEE75C
    return 0x57F287


def priority_icon(priority: str) -> str:
    p = priority.lower()
    if "emergency" in p:
        return "🔴"
    if "high" in p or "urgent" in p:
        return "🟠"
    return "🟢"


def hospital_lookup(destination: str) -> tuple[Optional[float], Optional[float]]:
    key = normalize_filter(destination)
    if not key:
        return None, None
    best = None
    for name, coords in HOSPITALS_CONFIG.items():
        n = normalize_filter(name)
        if n and (n in key or key in n):
            best = coords
            break
    if not best:
        # More flexible partial matching for sheets that use en dashes, abbreviations, etc.
        for name, coords in HOSPITALS_CONFIG.items():
            words = [w for w in normalize_filter(name).split() if len(w) > 3]
            if words and sum(1 for w in words if w in key) >= max(1, len(words) // 2):
                best = coords
                break
    if isinstance(best, dict):
        return best.get("lat"), best.get("lon")
    return None, None


@dataclass
class Mission:
    mission_id: str
    source_name: str
    source_base: str
    base_name: str
    base_lat: Optional[float]
    base_lon: Optional[float]
    incident_type: str
    location: str
    coordinates_text: str
    incident_lat: Optional[float]
    incident_lon: Optional[float]
    patients: str
    injuries: str
    destination: str
    helipad: str
    rationale: str
    assigned_to: str
    discord_user_id: str
    status: str
    aircraft: str
    return_airport: str
    priority: str
    distance_nm: Optional[float]
    duration: str
    raw: dict[str, str] = field(default_factory=dict)

    @property
    def title(self) -> str:
        return self.incident_type or f"Mission {self.mission_id}"


# -----------------------------
# Google Sheets fetching
# -----------------------------


class MissionStore:
    def __init__(self) -> None:
        self._missions: list[Mission] = []
        self._last_fetch = 0.0
        self._lock = asyncio.Lock()
        self._last_error: Optional[str] = None

    @property
    def missions(self) -> list[Mission]:
        return self._missions

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    async def refresh_if_needed(self, force: bool = False) -> None:
        async with self._lock:
            now = time.time()
            if not force and self._missions and now - self._last_fetch < CACHE_SECONDS:
                return
            missions = await asyncio.to_thread(self._fetch_all)
            self._missions = missions
            self._last_fetch = time.time()
            log.info("Loaded %s missions", len(missions))

    @property
    def source(self) -> str:
        return "Crew Hub" if crewhub.uses_crewhub() else "Google Sheets"

    def _fetch_all(self) -> list[Mission]:
        if crewhub.uses_crewhub():
            return self._fetch_crewhub()
        missions: list[Mission] = []
        errors: list[str] = []
        for sheet in SHEETS_CONFIG:
            try:
                missions.extend(self._fetch_sheet(sheet))
            except Exception as exc:
                name = sheet.get("name", sheet.get("sheet_id", "unknown"))
                errors.append(f"{name}: {exc}")
                log.exception("Failed to fetch sheet %s", name)
        self._last_error = " | ".join(errors) if errors else None
        return missions

    def _fetch_crewhub(self) -> list[Mission]:
        """Open missions on the Crew Hub mission board (AirMedOps)."""
        try:
            board = crewhub.hub.board()
        except crewhub.CrewHubError as exc:
            self._last_error = f"Crew Hub: {exc}"
            log.warning("Crew Hub mission load failed: %s", exc)
            return self._missions  # Keep what was loaded last time.
        missions: list[Mission] = []
        for item in board.get("available") or []:
            try:
                f = crewhub.mission_fields(item, DEFAULT_AIRCRAFT)
            except Exception:
                log.exception("Skipping Crew Hub mission %s", item.get("id"))
                continue
            distance = None
            if all(v is not None for v in [f["base_lat"], f["base_lon"], f["incident_lat"], f["incident_lon"]]):
                distance = haversine_nm(f["base_lat"], f["base_lon"], f["incident_lat"], f["incident_lon"])
            f["distance_nm"] = distance
            f["duration"] = f["duration"] or duration_bucket(distance)
            missions.append(Mission(**f))
        self._last_error = None
        return missions

    def bases(self) -> list[tuple[str, str]]:
        """(code, name) of the bases missions leave from: Crew Hub's, or the configured ones."""
        if crewhub.uses_crewhub():
            seen: dict[str, str] = {}
            for m in self._missions:
                if m.source_base and m.source_base not in seen:
                    seen[m.source_base] = m.base_name
            return sorted(seen.items())
        return [(code, info.get("name", "")) for code, info in BASES_CONFIG.items()]

    def _fetch_sheet(self, sheet: dict[str, Any]) -> list[Mission]:
        sheet_id = sheet["sheet_id"]
        tab = sheet.get("tab", "Sheet1")
        url = PUBLIC_CSV_URL.format(sheet_id=sheet_id, tab=quote_plus(tab))
        headers = {"User-Agent": "VirtualAirMedDiscordBot/1.0"}
        response = requests.get(url, headers=headers, timeout=25)
        response.raise_for_status()
        text = response.text
        if "<!DOCTYPE html" in text[:200].lower() or "JavaScript isn't enabled" in text[:500]:
            raise RuntimeError("Google returned HTML instead of CSV. Make the sheet shared as 'Anyone with the link can view'.")

        reader = csv.DictReader(io.StringIO(text))
        parsed: list[Mission] = []
        for idx, row in enumerate(reader, start=2):
            if not row or all(not str(v or "").strip() for v in row.values()):
                continue
            mission = self._row_to_mission(sheet, row, idx)
            if mission:
                parsed.append(mission)
        return parsed

    def _row_to_mission(self, sheet: dict[str, Any], row: dict[str, str], row_number: int) -> Optional[Mission]:
        incident_type = row_get(row, "incident_type")
        location = row_get(row, "location")
        coords_text = row_get(row, "coordinates")
        if not incident_type and not location and not coords_text:
            return None

        mission_number = row_get(row, "number") or str(row_number - 1)
        base_code = row_get(row, "base") or sheet.get("base", "")
        base_key = sheet.get("base", base_code).upper()
        base_info = BASES_CONFIG.get(base_key, {})
        base_name = base_info.get("name") or sheet.get("base_name") or base_code or "Base"
        base_lat = base_info.get("lat") or sheet.get("base_lat")
        base_lon = base_info.get("lon") or sheet.get("base_lon")

        incident_lat, incident_lon = parse_coords(coords_text)
        distance = None
        if all(v is not None for v in [base_lat, base_lon, incident_lat, incident_lon]):
            distance = haversine_nm(float(base_lat), float(base_lon), float(incident_lat), float(incident_lon))

        injuries = row_get(row, "injuries")
        patients = row_get(row, "patients")
        destination = row_get(row, "destination")
        priority = row_get(row, "priority") or priority_from_text(f"{incident_type} {injuries}", patients)
        duration = row_get(row, "duration") or duration_bucket(distance)
        aircraft = row_get(row, "aircraft") or DEFAULT_AIRCRAFT
        return_airport = row_get(row, "return_airport") or base_code or sheet.get("base", "")

        return Mission(
            mission_id=f"{base_key}-{mission_number}",
            source_name=sheet.get("name", base_key),
            source_base=base_key,
            base_name=base_name,
            base_lat=float(base_lat) if base_lat is not None else None,
            base_lon=float(base_lon) if base_lon is not None else None,
            incident_type=incident_type,
            location=location,
            coordinates_text=coords_text,
            incident_lat=incident_lat,
            incident_lon=incident_lon,
            patients=patients,
            injuries=injuries,
            destination=destination,
            helipad=row_get(row, "helipad"),
            rationale=row_get(row, "rationale"),
            assigned_to=row_get(row, "assigned_to"),
            discord_user_id=row_get(row, "discord_user_id"),
            status=row_get(row, "status"),
            aircraft=aircraft,
            return_airport=return_airport,
            priority=priority,
            distance_nm=distance,
            duration=duration,
            raw=row,
        )

    async def find_by_id(self, mission_id: str) -> Optional[Mission]:
        await self.refresh_if_needed()
        key = normalize_filter(mission_id).replace(" ", "")
        for mission in self._missions:
            mid = normalize_filter(mission.mission_id).replace(" ", "")
            raw_num = normalize_filter(row_get(mission.raw, "number")).replace(" ", "")
            if mid == key or raw_num == key:
                return mission
        return None

    async def search(self, mission_type: Optional[str], base: Optional[str], aircraft: Optional[str], duration: Optional[str]) -> list[Mission]:
        await self.refresh_if_needed()
        results: list[Mission] = []
        for mission in self._missions:
            if not mission_type_matches(mission.incident_type, mission_type):
                continue
            if not self._base_matches(mission, base):
                continue
            if duration and not value_matches_filter(mission.duration, duration):
                continue
            # Aircraft is displayed. If your sheet has aircraft rows, this also filters them.
            if aircraft and row_get(mission.raw, "aircraft") and not value_matches_filter(mission.aircraft, aircraft):
                continue
            status = normalize_filter(mission.status)
            if status in {"complete", "completed", "closed", "cancelled", "canceled", "done"}:
                continue
            results.append(mission)
        return results

    def _base_matches(self, mission: Mission, base: Optional[str]) -> bool:
        needle = normalize_filter(base)
        if not needle or needle in {"any", "all", "random", "none"}:
            return True
        values = [mission.source_base, mission.base_name, mission.source_name]
        return any(value_matches_filter(v, needle) for v in values)

    async def missions_for_base(self, base: Optional[str]) -> list[Mission]:
        await self.refresh_if_needed()
        return [
            mission for mission in self._missions
            if self._base_matches(mission, base)
            and normalize_filter(mission.status) not in {"complete", "completed", "closed", "cancelled", "canceled", "done"}
        ]

    async def available_types(self, base: Optional[str]) -> list[str]:
        missions = await self.missions_for_base(base)
        return sorted({m.incident_type for m in missions if m.incident_type})

    async def available_durations(self, base: Optional[str]) -> list[str]:
        missions = await self.missions_for_base(base)
        order = {"short": 0, "medium": 1, "long": 2}
        durations = {compact_spaces(m.duration) for m in missions if compact_spaces(m.duration)}
        return sorted(durations, key=lambda d: order.get(d.lower(), 99))


store = MissionStore()


# -----------------------------
# Map rendering
# -----------------------------


def build_map_image(mission: Mission) -> Optional[discord.File]:
    if not MAP_ENABLED or StaticMap is None:
        return None
    if mission.base_lat is None or mission.base_lon is None or mission.incident_lat is None or mission.incident_lon is None:
        return None
    try:
        m = StaticMap(700, 420, url_template="https://a.tile.openstreetmap.org/{z}/{x}/{y}.png")
        base_point = (mission.base_lon, mission.base_lat)
        incident_point = (mission.incident_lon, mission.incident_lat)
        points = [base_point, incident_point]

        m.add_marker(CircleMarker(base_point, "#3498db", 12))
        m.add_marker(CircleMarker(incident_point, "#ed4245", 12))
        m.add_line(Line([base_point, incident_point], "#ffffff", 3))

        hospital_lat, hospital_lon = hospital_lookup(mission.destination)
        if hospital_lat is not None and hospital_lon is not None:
            hospital_point = (hospital_lon, hospital_lat)
            m.add_marker(CircleMarker(hospital_point, "#57f287", 12))
            m.add_line(Line([incident_point, hospital_point], "#ffffff", 3))
            # Return to base line for the full mission flow.
            m.add_line(Line([hospital_point, base_point], "#ffffff", 2))
            points.append(hospital_point)

        image = m.render(zoom=None)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        buffer.seek(0)
        return discord.File(buffer, filename="mission_map.png")
    except Exception as exc:
        log.warning("Could not render map for %s: %s", mission.mission_id, exc)
        return None



# -----------------------------
# Aviation weather / WX helpers
# -----------------------------

WX_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def normalize_icao(value: str) -> str:
    """Return a clean station code or configured alias for /wx."""
    raw = re.sub(r"[^A-Za-z0-9]", "", (value or "").upper())
    if not raw:
        return ""
    return str(WX_STATION_ALIASES.get(raw, raw)).upper()


def raw_report_from_item(item: Any, report_type: str) -> str:
    """Extract the raw METAR or TAF text from AWC JSON shapes."""
    if isinstance(item, str):
        return item.strip()
    if not isinstance(item, dict):
        return ""
    keys = ["rawOb", "rawTAF", "raw_text", "rawText", "raw", "metar", "taf", "report"]
    if report_type.lower() == "taf":
        keys = ["rawTAF", "raw_taf", "taf", "rawText", "raw_text", "raw", "report"] + keys
    for key in keys:
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def first_item(data: Any) -> Any:
    if isinstance(data, list):
        return data[0] if data else None
    if isinstance(data, dict):
        # GeoJSON-style responses sometimes place reports in features[].properties.
        features = data.get("features")
        if isinstance(features, list) and features:
            props = features[0].get("properties") if isinstance(features[0], dict) else None
            return props or features[0]
        return data
    return None


def wx_fetch_json(endpoint: str, station: str) -> Any:
    url = f"{AVIATION_WEATHER_API}/{endpoint}"
    headers = {"User-Agent": WX_USER_AGENT or "VirtualAirMedDiscordBot/1.0"}
    params = {"ids": station, "format": "json"}
    response = requests.get(url, params=params, headers=headers, timeout=15)
    if response.status_code == 204:
        return []
    response.raise_for_status()
    return response.json()


def fetch_wx(station: str) -> dict[str, Any]:
    """Fetch METAR and TAF for an ICAO/station code from NOAA/AviationWeather."""
    station = normalize_icao(station)
    if not station:
        raise ValueError("Missing ICAO/station code")

    now = time.time()
    cached = WX_CACHE.get(station)
    if cached and now - cached[0] < WX_CACHE_SECONDS:
        return cached[1]

    metar_data = wx_fetch_json("metar", station)
    taf_data = wx_fetch_json("taf", station)
    metar_item = first_item(metar_data)
    taf_item = first_item(taf_data)

    result = {
        "station": station,
        "metar_item": metar_item or {},
        "taf_item": taf_item or {},
        "metar_raw": raw_report_from_item(metar_item, "metar"),
        "taf_raw": raw_report_from_item(taf_item, "taf"),
    }
    WX_CACHE[station] = (now, result)
    return result


def wx_brief_from_metar(item: Any) -> str:
    """Build a short decoded-ish summary from the JSON values when available."""
    if not isinstance(item, dict):
        return ""
    bits: list[str] = []
    station = item.get("icaoId") or item.get("station_id") or item.get("id")
    obs_time = item.get("obsTime") or item.get("observation_time") or item.get("reportTime")
    flt_cat = item.get("fltCat") or item.get("flight_category")
    temp = item.get("temp") or item.get("temp_c")
    dewp = item.get("dewp") or item.get("dewpoint_c")
    wind_dir = item.get("wdir") or item.get("wind_dir_degrees")
    wind_spd = item.get("wspd") or item.get("wind_speed_kt")
    wind_gust = item.get("wgst") or item.get("wind_gust_kt")
    vis = item.get("visib") or item.get("visibility_statute_mi")
    altim = item.get("altim") or item.get("altimeter_in_hg")
    clouds = item.get("clouds")

    if station:
        bits.append(f"Station `{station}`")
    if obs_time:
        bits.append(f"Obs `{obs_time}`")
    if flt_cat:
        bits.append(f"Category `{flt_cat}`")
    if wind_dir is not None and wind_spd is not None:
        wind = f"Wind `{wind_dir}°/{wind_spd}kt"
        if wind_gust:
            wind += f"G{wind_gust}"
        wind += "`"
        bits.append(wind)
    if vis is not None:
        bits.append(f"Vis `{vis}SM`")
    if temp is not None:
        if dewp is not None:
            bits.append(f"Temp/Dew `{temp}/{dewp}°C`")
        else:
            bits.append(f"Temp `{temp}°C`")
    if altim is not None:
        bits.append(f"Altimeter `{altim}`")
    if isinstance(clouds, list) and clouds:
        cloud_parts = []
        for c in clouds[:4]:
            if isinstance(c, dict):
                cover = c.get("cover") or c.get("type") or ""
                base = c.get("base") or c.get("base_feet_agl") or ""
                if cover or base:
                    cloud_parts.append(f"{cover}{base}")
        if cloud_parts:
            bits.append("Clouds `" + ", ".join(cloud_parts) + "`")
    return "\n".join(bits)


def make_wx_embed(wx: dict[str, Any], requested: str) -> discord.Embed:
    station = wx.get("station") or normalize_icao(requested)
    embed = discord.Embed(
        title=f"🌦️ Aviation WX — {station}",
        description="METAR/TAF pulled from NOAA AviationWeather.",
        color=0x3498DB,
    )
    if requested and station != requested.upper():
        embed.add_field(name="Requested", value=f"`{requested.upper()}` → using nearest/configured station `{station}`", inline=False)

    brief = wx_brief_from_metar(wx.get("metar_item"))
    if brief:
        embed.add_field(name="Quick Read", value=brief[:1024], inline=False)

    metar_raw = wx.get("metar_raw") or "No current METAR returned for this station."
    taf_raw = wx.get("taf_raw") or "No TAF returned for this station. Some smaller airports only have METAR/AWOS."
    embed.add_field(name="METAR", value=f"```{short(metar_raw, 1000)}```", inline=False)
    embed.add_field(name="TAF", value=f"```{short(taf_raw, 1000)}```", inline=False)
    embed.set_footer(text="Use for simulation/briefing. Always review official weather before real-world flight.")
    return embed


async def wx_station_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    needle = normalize_filter(current)
    labels: list[tuple[str, str]] = []
    for code, info in BASES_CONFIG.items():
        wx_code = normalize_icao(code)
        label = f"{code} / WX {wx_code} - {info.get('name', '')}".strip(" -")
        labels.append((label, code))
    for alias, wx_code in WX_STATION_ALIASES.items():
        label = f"{alias} → {wx_code}"
        labels.append((label, alias))

    seen = set()
    choices = []
    for label, value in labels:
        key = (label, value)
        if key in seen:
            continue
        seen.add(key)
        if not needle or needle in normalize_filter(label) or needle in normalize_filter(value):
            choices.append(app_commands.Choice(name=label[:100], value=value[:100]))
    return choices[:25]

# -----------------------------
# Discord bot
# -----------------------------


intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready() -> None:
    log.info("Logged in as %s", bot.user)
    try:
        await store.refresh_if_needed(force=True)
    except Exception:
        log.exception("Initial mission load failed")


@bot.event
async def setup_hook() -> None:
    if GUILD_ID:
        guild = discord.Object(id=int(GUILD_ID))
        bot.tree.copy_global_to(guild=guild)
        synced = await bot.tree.sync(guild=guild)
        log.info("Synced %s guild slash commands to %s", len(synced), GUILD_ID)
    else:
        synced = await bot.tree.sync()
        log.info("Synced %s global slash commands", len(synced))


async def base_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    choices = []
    needle = normalize_filter(current)
    if crewhub.uses_crewhub():
        try:
            await store.refresh_if_needed()
        except Exception:
            log.exception("Mission load for base autocomplete failed")
    for code, name in store.bases():
        label = f"{code} - {name}".strip(" -")
        if not needle or needle in normalize_filter(label):
            choices.append(app_commands.Choice(name=label[:100], value=code))
    return choices[:25]


async def aircraft_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    needle = normalize_filter(current)
    choices = []
    for aircraft in AIRCRAFT_CHOICES:
        if not needle or needle in normalize_filter(aircraft):
            choices.append(app_commands.Choice(name=aircraft[:100], value=aircraft))
    return choices[:25]


async def duration_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    """Show only random/available duration buckets for the selected base."""
    selected_base = getattr(interaction.namespace, "base", None)
    try:
        known = await store.available_durations(selected_base)
    except Exception:
        known = ["Short", "Medium", "Long"]

    seen: list[str] = []
    for item in ["random"] + known:
        if item and item not in seen:
            seen.append(item)

    needle = normalize_filter(current)
    choices = []
    for item in seen:
        if not needle or needle in normalize_filter(item):
            choices.append(app_commands.Choice(name=item[:100], value=item))
    return choices[:25]


async def type_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    """Only show exact mission types that exist for the selected base.

    This keeps the Discord UI simple: pick base first, then the type dropdown
    only shows real missions from that base. Broad category matching still works
    if someone manually types MVA/Cardiac/etc., but categories are not shown
    in the dropdown anymore.
    """
    selected_base = getattr(interaction.namespace, "base", None)
    try:
        known = await store.available_types(selected_base)
    except Exception:
        known = []

    seen: list[str] = []
    for item in ["random"] + known:
        if item and item not in seen:
            seen.append(item)

    needle = normalize_filter(current)
    choices = []
    for item in seen:
        # If user types MVA, still show MVC rows because mission_type_matches knows aliases.
        if not needle or needle in normalize_filter(item) or mission_type_matches(item, current):
            choices.append(item)
    return [app_commands.Choice(name=item[:100], value=item[:100]) for item in choices[:25]]


def make_embed(mission: Mission, requested_aircraft: Optional[str] = None) -> discord.Embed:
    aircraft = requested_aircraft or mission.aircraft or DEFAULT_AIRCRAFT
    priority = mission.priority or "Emergency"
    embed = discord.Embed(
        title=f"🚨 Mission Assignment: {mission.mission_id}",
        color=priority_color(priority),
    )

    embed.add_field(name="Aircraft", value=short(aircraft, 100) or "TBD", inline=True)
    embed.add_field(name="Base", value=short(mission.source_base or mission.base_name, 100) or "TBD", inline=True)
    embed.add_field(name="Duration", value=short(mission.duration, 100) or "Medium", inline=True)

    distance_text = f"{mission.distance_nm:.1f} NM" if mission.distance_nm is not None else "Distance unavailable"
    embed.add_field(name="Priority Level", value=f"{priority_icon(priority)} {priority}", inline=True)
    if mission.source_name == "Crew Hub":
        embed.add_field(name="Mission Type", value=short(mission.raw.get("kind", ""), 100) or "Mission", inline=True)
    else:
        embed.add_field(name="Patients", value=short(mission.patients, 100) or "TBD", inline=True)
    embed.add_field(name="Scene Distance", value=distance_text, inline=True)

    objective_parts = [
        f"Depart **{mission.source_base or mission.base_name}**.",
        f"Proceed to **{mission.location or 'the incident location'}**.",
    ]
    if mission.coordinates_text:
        objective_parts.append(f"Incident coordinates: **{mission.coordinates_text}**.")
    if mission.destination:
        hospital = mission.destination
        if mission.helipad:
            hospital += f" ({mission.helipad})"
        objective_parts.append(f"Transport patient(s) to **{hospital}**.")
    if mission.return_airport:
        objective_parts.append(f"Return to **{mission.return_airport}** after patient transfer.")

    embed.add_field(name="Objective", value="\n".join(objective_parts)[:1024], inline=False)

    if mission.incident_type:
        embed.add_field(name="Incident Type", value=short(mission.incident_type, 1024), inline=False)
    if mission.injuries:
        embed.add_field(name="Patient Injuries / Presentation", value=short(mission.injuries, 1024), inline=False)
    if mission.rationale:
        embed.add_field(name="Transport Rationale", value=short(mission.rationale, 1024), inline=False)

    fp = build_flightplan_summary(mission, aircraft)
    embed.add_field(
        name="Quick Flight Plan",
        value=(
            f"**Callsign:** `{fp['callsign']}`\n"
            f"**Airline/Flight:** `{fp['airline']}{fp['fltnum']}`\n"
            f"**Aircraft:** `{fp['aircraft_type']}` | **Rules:** `{fp['flight_rules']}`\n"
            f"**DEP/DEST:** `{fp['origin']}` → `{fp['destination']}`\n"
            f"**Altitude/TAS:** `{fp['cruise_altitude']}` / `{fp['cruise_tas']}`\n"
            f"**Route:** `{short(fp['route'], 240)}`\n"
            f"**RMK:** `{short(fp['remarks'], 240)}`"
        ),
        inline=False,
    )
    embed.add_field(
        name="Map Legend",
        value="🟦 Blue Pin = Base / Return Airport\n🟥 Red Pin = Incident Location\n🟩 Green Pin = Hospital, when coordinates are known",
        inline=False,
    )
    if mission.source_name == "Crew Hub":
        notes = []
        if mission.raw.get("slots_left"):
            notes.append(f"Crews still needed: **{mission.raw['slots_left']}**")
        if mission.raw.get("closes_at"):
            notes.append(f"Closes: <t:{iso_to_unix(mission.raw['closes_at'])}:R>" if iso_to_unix(mission.raw["closes_at"]) else "")
        notes.append("Claim it on Crew Hub or in Flight Desk (Mission board) before you fly.")
        embed.add_field(name="Crew Hub", value="\n".join(n for n in notes if n)[:1024], inline=False)
        embed.set_footer(text=f"Mission from Crew Hub. Good luck, pilot. {ACARS_REMINDER}")
        return embed
    embed.set_footer(text=f"Good luck, pilot. {ACARS_REMINDER}")
    return embed


def iso_to_unix(value: str) -> Optional[int]:
    from datetime import datetime
    try:
        return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return None



def safe_code(value: str, fallback: str = "ZZZZ") -> str:
    """Return a VATSIM/SimBrief-friendly airport or helipad code."""
    raw = compact_spaces(value).upper()
    match = re.search(r"\b[A-Z0-9]{3,5}\b", raw)
    if match:
        return match.group(0)
    return fallback


def aircraft_identity(aircraft: Optional[str]) -> dict[str, str]:
    """Parse aircraft strings and build Virtual Air Med MEJxxx callsigns.

    Example aircraft string:
      AirMed 10 | H145 | N217TX | XS85 San Antonio

    Callsign result:
      MEJ010
    """
    text_value = compact_spaces(aircraft or DEFAULT_AIRCRAFT)
    parts = [compact_spaces(p) for p in text_value.split("|")]
    display_call = parts[0] if parts else "AirMed"
    aircraft_type = parts[1].upper().replace(" ", "") if len(parts) > 1 and parts[1] else "H145"

    registration = ""
    for part in parts:
        if re.fullmatch(r"N[0-9A-Z]{2,6}", part.strip().upper()):
            registration = part.strip().upper()
            break

    # Virtual Air Med uses MEJxxx. Pull the aircraft/unit number from AirMed 10, AirMed 12, etc.
    number_match = re.search(r"(?:AIR\s*MED|AIRMED|MEJ)?\s*([0-9]{1,3})", display_call.upper())
    if number_match:
        fltnum = number_match.group(1).zfill(3)[-3:]
    else:
        fltnum = "001"
    callsign = f"{CALLSIGN_PREFIX}{fltnum}"

    return {
        "display": text_value,
        "callsign": callsign[:12],
        "airline": CALLSIGN_PREFIX[:3],
        "fltnum": fltnum,
        "aircraft_type": aircraft_type[:10],
        "registration": registration,
    }


def estimated_cruise_tas(aircraft_type: str) -> str:
    """Return a practical helicopter TAS for flight-plan defaults."""
    a = normalize_filter(aircraft_type)
    if "h160" in a:
        return os.getenv("H160_CRUISE_TAS", "155").strip()
    if "h145" in a:
        return os.getenv("H145_CRUISE_TAS", "130").strip()
    if "h135" in a:
        return os.getenv("H135_CRUISE_TAS", "120").strip()
    if "aw139" in a:
        return os.getenv("AW139_CRUISE_TAS", "150").strip()
    return DEFAULT_CRUISE_TAS


def build_flightplan_summary(mission: Mission, requested_aircraft: Optional[str] = None) -> dict[str, str]:
    """Build copy-ready VATSIM/SimBrief flight plan details.

    This bot uses MEJxxx callsigns and a VFR HEMS-style round trip:
    base -> scene -> receiving hospital/helipad marker -> return base.
    """
    aircraft = aircraft_identity(requested_aircraft or mission.aircraft)
    origin = safe_code(mission.source_base or mission.base_name, "ZZZZ")
    destination = safe_code(mission.return_airport or mission.source_base or mission.base_name, origin)

    hospital_leg = ""
    if mission.helipad:
        hospital_leg = safe_code(mission.helipad, "")
    if not hospital_leg and mission.destination:
        hospital_leg = "HOSPITAL"

    scene = "SCENE"
    if mission.incident_lat is not None and mission.incident_lon is not None:
        # VATSIM route fields can handle short text; the exact coordinates remain in RMK.
        scene = f"SCENE({mission.incident_lat:.4f},{mission.incident_lon:.4f})"

    route_parts = ["DCT", scene]
    if hospital_leg:
        route_parts += ["DCT", hospital_leg]
    route_parts += ["DCT", destination]
    route = " ".join(route_parts)

    remarks_parts = [FLIGHT_PLAN_RMK]
    if mission.location:
        remarks_parts.append(f"SCENE {short(mission.location, 80)}")
    if mission.coordinates_text:
        remarks_parts.append(f"COORDS {mission.coordinates_text}")
    if mission.destination:
        remarks_parts.append(f"HOSP {short(mission.destination, 80)}")

    aircraft_type = aircraft["aircraft_type"] or "H145"
    return {
        "origin": origin,
        "destination": destination,
        "route": route,
        "remarks": " / ".join(p for p in remarks_parts if p),
        "callsign": aircraft["callsign"],
        "airline": aircraft.get("airline", CALLSIGN_PREFIX[:3]),
        "fltnum": aircraft.get("fltnum", "001"),
        "aircraft_type": aircraft_type,
        "registration": aircraft["registration"],
        "flight_rules": VATSIM_FLIGHT_RULES or "V",
        "voice_rules": VATSIM_VOICE_RULES or "V",
        "cruise_altitude": DEFAULT_CRUISE_ALTITUDE,
        "cruise_tas": estimated_cruise_tas(aircraft_type),
        "eet": DEFAULT_EET,
        "fuel_time": DEFAULT_FUEL_TIME,
    }


def url_route(route: str) -> str:
    """Keep button URLs small enough for Discord components."""
    route = re.sub(r"SCENE\([^)]*\)", "SCENE", route or "DCT SCENE")
    return short(route, 120)


def vatsim_remarks_for_url(fp: dict[str, str]) -> str:
    """Short remarks for URL prefill. Full remarks remain copy-ready in the Discord card."""
    return short(fp.get("remarks", "MEDEVAC TRAINING"), 120)


def build_url(base: str, params: dict[str, str], max_len: int = MAX_BUTTON_URL_LEN) -> str:
    """Build a URL, progressively trimming optional fields if Discord would reject it."""
    cleaned = {k: v for k, v in params.items() if v is not None and str(v) != ""}
    url = base + urlencode(cleaned)
    if len(url) <= max_len:
        return url

    # First shorten free-text fields.
    if "remarks" in cleaned:
        cleaned["remarks"] = short(str(cleaned["remarks"]), 80)
    if "route" in cleaned:
        cleaned["route"] = short(str(cleaned["route"]), 80)
    url = base + urlencode(cleaned)
    if len(url) <= max_len:
        return url

    # Then drop remarks; the Discord embed still shows copy-ready RMK text.
    cleaned.pop("remarks", None)
    url = base + urlencode(cleaned)
    if len(url) <= max_len:
        return url

    # Last resort: keep only the fields most likely to be accepted by the target site.
    essentials = {k: cleaned[k] for k in ["callsign", "flight_rules", "aircraft", "departure", "arrival", "altitude", "route", "orig", "dest", "type", "airline", "fltnum"] if k in cleaned}
    return base + urlencode(essentials)


def simbrief_dispatch_url(mission: Mission, requested_aircraft: Optional[str] = None) -> str:
    fp = build_flightplan_summary(mission, requested_aircraft)
    params = {
        "orig": fp["origin"],
        "dest": fp["destination"],
        "type": fp["aircraft_type"],
        "airline": fp["airline"],
        "fltnum": fp["fltnum"],
        "callsign": fp["callsign"],
        "route": url_route(fp["route"]),
        "fl": fp["cruise_altitude"],
        "units": "LBS",
    }
    if fp["registration"]:
        params["reg"] = fp["registration"]
    return build_url("https://dispatch.simbrief.com/options/custom?", params)


def vatsim_prefile_url(mission: Mission, requested_aircraft: Optional[str] = None) -> str:
    """Return a short VATSIM prefile URL with autofill-style query parameters."""
    fp = build_flightplan_summary(mission, requested_aircraft)
    params = {
        "callsign": fp["callsign"],
        "flight_rules": fp["flight_rules"],
        "aircraft": fp["aircraft_type"],
        "aircraft_faa": fp["aircraft_type"],
        "departure": fp["origin"],
        "arrival": fp["destination"],
        "cruise_tas": fp["cruise_tas"],
        "altitude": fp["cruise_altitude"],
        "route": url_route(fp["route"]),
        "remarks": vatsim_remarks_for_url(fp),
        "voice_rules": fp["voice_rules"],
    }
    return build_url("https://my.vatsim.net/pilots/flightplan?", params)


class MissionLinksView(discord.ui.View):
    def __init__(self, mission: Mission, requested_aircraft: Optional[str] = None):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Button(label="Open VATSIM Prefile (Auto-fill)", url=vatsim_prefile_url(mission, requested_aircraft), emoji="📝"))
        self.add_item(discord.ui.Button(label="Open SimBrief Dispatch", url=simbrief_dispatch_url(mission, requested_aircraft), emoji="🧭"))
        if mission.raw.get("crewhub_url"):
            self.add_item(discord.ui.Button(label="Claim on Crew Hub", url=mission.raw["crewhub_url"], emoji="🚑"))


def split_long_mission_text(mission: Mission) -> list[str]:
    """Discord embeds are limited. This provides overflow details as follow-up messages."""
    blocks = []
    for label, value in [
        ("Full Injuries / Presentation", mission.injuries),
        ("Full Transport Rationale", mission.rationale),
    ]:
        value = compact_spaces(value)
        if len(value) > 950:
            blocks.append(f"**{label} — {mission.mission_id}**\n" + value)
    messages: list[str] = []
    for block in blocks:
        wrapped = textwrap.wrap(block, width=1900, replace_whitespace=False, drop_whitespace=False)
        messages.extend(wrapped)
    return messages[:4]


async def send_mission(interaction: discord.Interaction, mission: Mission, requested_aircraft: Optional[str] = None) -> None:
    """Send a mission card and never leave Discord stuck on 'thinking'."""
    embed = make_embed(mission, requested_aircraft=requested_aircraft)
    try:
        view: Optional[discord.ui.View] = MissionLinksView(mission, requested_aircraft=requested_aircraft)
    except Exception as exc:
        log.exception("Could not build flight-plan buttons for %s", mission.mission_id)
        view = None

    async def _send_once(include_view: bool = True) -> None:
        map_file = await asyncio.to_thread(build_map_image, mission)
        if map_file:
            embed.set_image(url="attachment://mission_map.png")
            await interaction.followup.send(embed=embed, file=map_file, view=view if include_view else None)
        else:
            await interaction.followup.send(embed=embed, view=view if include_view else None)

    try:
        await _send_once(include_view=view is not None)
    except discord.HTTPException as exc:
        # Bad button URLs or component validation can make Discord reject the whole card.
        # Send the mission without buttons instead of leaving the command hanging.
        log.exception("Discord rejected the mission card with buttons for %s", mission.mission_id)
        try:
            await interaction.followup.send(
                "Mission generated, but Discord rejected the flight-plan buttons. Posting the card without buttons.",
                ephemeral=True,
            )
        except Exception:
            pass
        await _send_once(include_view=False)
    except Exception as exc:
        log.exception("Could not send mission %s", mission.mission_id)
        await interaction.followup.send(f"Mission generated but failed to send: `{type(exc).__name__}: {exc}`", ephemeral=True)
        return

    for msg in split_long_mission_text(mission):
        await interaction.followup.send(msg)


class MissionPickerSelect(discord.ui.Select):
    def __init__(self, missions: list[Mission], aircraft: Optional[str] = None):
        self.missions = missions
        self.aircraft = aircraft
        options: list[discord.SelectOption] = [
            discord.SelectOption(
                label="Random mission from this base",
                value="__random__",
                description="Let the bot pick one active mission from this airport/base.",
                emoji="🎲",
            )
        ]
        for mission in missions[:24]:
            label = f"{mission.mission_id} — {mission.incident_type}"
            description = mission.location or mission.destination or "Mission scene"
            options.append(
                discord.SelectOption(
                    label=short(label, 100),
                    value=mission.mission_id,
                    description=short(description, 100),
                )
            )
        super().__init__(
            placeholder="Pick an available mission for this base...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        selected = self.values[0]
        if selected == "__random__":
            mission = random.choice(self.missions)
        else:
            mission = next((m for m in self.missions if m.mission_id == selected), None)
            if mission is None:
                await interaction.response.send_message("That mission is no longer available. Run `/dispatch` again.", ephemeral=True)
                return
        await interaction.response.defer(thinking=True)
        await send_mission(interaction, mission, requested_aircraft=self.aircraft)


class MissionPickerView(discord.ui.View):
    def __init__(self, missions: list[Mission], aircraft: Optional[str] = None):
        super().__init__(timeout=180)
        self.add_item(MissionPickerSelect(missions, aircraft=aircraft))


@app_commands.command(name="dispatch", description="Generate a random active medevac mission from a selected base and optional duration")
@app_commands.describe(
    base="Base/airport: KBMQ, KCXO, KAUS, KGLS, or 11R",
    duration="Optional duration bucket: random, Short, Medium, or Long",
    aircraft="Optional aircraft to display on the selected mission card",
)
@app_commands.autocomplete(base=base_autocomplete, duration=duration_autocomplete, aircraft=aircraft_autocomplete)
async def dispatch_cmd(
    interaction: discord.Interaction,
    base: str,
    duration: Optional[str] = "random",
    aircraft: Optional[str] = None,
) -> None:
    await interaction.response.defer(thinking=True)
    try:
        missions = await store.search(None, base, aircraft=None, duration=duration)
    except Exception as exc:
        await interaction.followup.send(f"I couldn't load the missions yet: `{exc}`", ephemeral=True)
        return

    if not missions:
        available = await store.available_durations(base)
        extra = f" Available durations: {', '.join(available)}." if available else ""
        await interaction.followup.send(
            f"No active `{duration}` missions are loaded for `{base}`.{extra} Try `/dispatch base:{base} duration:random`.",
            ephemeral=True,
        )
        return

    chosen = random.choice(missions)
    await send_mission(interaction, chosen, requested_aircraft=aircraft)


@app_commands.command(name="mission", description="Generate a random active medevac mission from a selected base and optional duration")
@app_commands.describe(
    base="Base/airport: KBMQ, KCXO, KAUS, KGLS, or 11R",
    duration="Optional duration bucket: random, Short, Medium, or Long",
    aircraft="Optional aircraft to display on the mission card",
)
@app_commands.autocomplete(base=base_autocomplete, duration=duration_autocomplete, aircraft=aircraft_autocomplete)
async def mission_cmd(
    interaction: discord.Interaction,
    base: str,
    duration: Optional[str] = "random",
    aircraft: Optional[str] = None,
) -> None:
    await interaction.response.defer(thinking=True)
    try:
        matches = await store.search(None, base, aircraft=None, duration=duration)
    except Exception as exc:
        await interaction.followup.send(f"I couldn't load the missions yet: `{exc}`", ephemeral=True)
        return

    if not matches:
        available = await store.available_durations(base)
        extra = f" Available durations: {', '.join(available)}." if available else ""
        await interaction.followup.send(
            f"No active `{duration}` missions are loaded for `{base}`.{extra} Try `/mission base:{base} duration:random`.",
            ephemeral=True,
        )
        return

    chosen = random.choice(matches)
    await send_mission(interaction, chosen, requested_aircraft=aircraft)


@app_commands.command(name="missions", description="Show available missions for a selected base/airport")
@app_commands.describe(base="Base/airport to check: KBMQ, KCXO, KAUS, KGLS, or 11R")
@app_commands.autocomplete(base=base_autocomplete)
async def missions_cmd(interaction: discord.Interaction, base: str) -> None:
    await interaction.response.defer(thinking=True, ephemeral=True)
    try:
        missions = await store.missions_for_base(base)
    except Exception as exc:
        await interaction.followup.send(f"I couldn't load the missions yet: `{exc}`", ephemeral=True)
        return

    if not missions:
        await interaction.followup.send(f"No open missions found for `{base}`. Run `/sheetcheck` to see what loaded.", ephemeral=True)
        return

    lines = [f"**Available missions for `{base}`:**"]
    for mission in missions[:25]:
        lines.append(f"• `{mission.mission_id}` — {short(mission.incident_type, 60)} ({mission.duration})")
    if len(missions) > 25:
        lines.append(f"…and {len(missions) - 25} more. Use `/mission base:{base}` to generate a random one.")

    await interaction.followup.send("\n".join(lines), ephemeral=True)


@app_commands.command(name="missionid", description="Display one specific mission by mission ID, like KBMQ-1 or KCXO-3")
@app_commands.describe(mission_id="Mission ID shown by the bot, example KBMQ-1")
async def mission_id_cmd(interaction: discord.Interaction, mission_id: str) -> None:
    await interaction.response.defer(thinking=True)
    mission = await store.find_by_id(mission_id)
    if not mission:
        await interaction.followup.send("I couldn't find that mission ID. Run `/sheetcheck` and use one of the IDs shown there.")
        return
    await send_mission(interaction, mission)


@app_commands.command(name="sheetcheck", description="Check whether the bot can read its missions (Crew Hub or Google Sheets)")
async def sheetcheck_cmd(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True, ephemeral=True)
    try:
        await store.refresh_if_needed(force=True)
    except Exception as exc:
        await interaction.followup.send(f"Sheet load failed: `{exc}`", ephemeral=True)
        return

    by_base: dict[str, int] = {}
    examples: list[str] = []
    for m in store.missions:
        by_base[m.source_base] = by_base.get(m.source_base, 0) + 1
        if len(examples) < 10:
            examples.append(f"`{m.mission_id}` — {short(m.incident_type, 60)}")

    lines = [f"Source: **{store.source}**" + (f" ({crewhub.CREWHUB_URL})" if crewhub.uses_crewhub() else ""),
             f"Loaded **{len(store.missions)}** missions."]
    if by_base:
        lines.append("\n**By base:**")
        for base_code, count in sorted(by_base.items()):
            lines.append(f"• `{base_code}`: {count}")
    if examples:
        lines.append("\n**Example IDs:**")
        lines.extend(f"• {item}" for item in examples)
    if store.last_error:
        lines.append(f"\n⚠️ Load errors: `{store.last_error}`")
    await interaction.followup.send("\n".join(lines), ephemeral=True)


@app_commands.command(name="bases", description="Show the Air Med bases missions leave from")
async def bases_cmd(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True, ephemeral=True)
    try:
        await store.refresh_if_needed()
    except Exception:
        log.exception("Mission load for /bases failed")
    bases = store.bases()
    lines = ["**Bases with open Crew Hub missions:**" if crewhub.uses_crewhub() else "**Configured bases:**"]
    for code, name in bases:
        lines.append(f"• `{code}` — {name or 'Unnamed base'}")
    if len(lines) == 1:
        lines.append("None right now.")
    await interaction.followup.send("\n".join(lines)[:1900], ephemeral=True)


@app_commands.command(name="reloadmissions", description="Force-reload the missions from Crew Hub or the Google Sheets")
async def reload_cmd(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True, ephemeral=True)
    try:
        await store.refresh_if_needed(force=True)
        note = f"\n⚠️ `{store.last_error}`" if store.last_error else ""
        await interaction.followup.send(f"Reloaded **{len(store.missions)}** missions from {store.source}.{note}", ephemeral=True)
    except Exception as exc:
        await interaction.followup.send(f"Reload failed: `{exc}`", ephemeral=True)



@app_commands.command(name="wx", description="Get current aviation weather for an ICAO/station code")
@app_commands.describe(icao="Airport/station code, example KAUS, KCXO, KGLS, KBMQ, or 11R")
@app_commands.autocomplete(icao=wx_station_autocomplete)
async def wx_cmd(interaction: discord.Interaction, icao: str) -> None:
    await interaction.response.defer(thinking=True)
    requested = (icao or "").strip().upper()
    try:
        wx = await asyncio.to_thread(fetch_wx, requested)
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "HTTP"
        await interaction.followup.send(
            f"I couldn't pull aviation weather for `{requested}`. AviationWeather returned `{status}`. Try a nearby ICAO like `KAUS`, `KCXO`, `KGLS`, or `KBMQ`.",
            ephemeral=True,
        )
        return
    except Exception as exc:
        log.exception("WX lookup failed for %s", requested)
        await interaction.followup.send(f"WX lookup failed for `{requested}`: `{type(exc).__name__}: {exc}`", ephemeral=True)
        return
    await interaction.followup.send(embed=make_wx_embed(wx, requested))


@app_commands.command(name="ferries", description="Aircraft on the Crew Hub Ferry Board that need moving")
async def ferries_cmd(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    try:
        board = await asyncio.to_thread(crewhub.hub.board)
    except crewhub.CrewHubError as exc:
        await interaction.followup.send(f"I couldn't read the Ferry Board: {exc}", ephemeral=True)
        return
    ferries = board.get("ferries") or []
    embed = discord.Embed(title="🛩️ Ferry Board", color=0x3498DB, url=crewhub.page_url("ops/ferries"))
    if not ferries:
        embed.description = "No aircraft need ferrying right now."
    else:
        lines = [crewhub.ferry_line(f) for f in ferries[:12]]
        if len(ferries) > 12:
            lines.append(f"…and {len(ferries) - 12} more on Crew Hub.")
        embed.description = "\n".join(lines)[:4000]
    embed.set_footer(text="Claim a leg on Crew Hub (Ferry Board) or in Flight Desk (Mission board > Ferry Board). Fly as far as you like; the next pilot picks it up from there.")
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label="Open the Ferry Board", url=crewhub.page_url("ops/ferries"), emoji="🛩️"))
    await interaction.followup.send(embed=embed, view=view)


@app_commands.command(name="stats", description="vAirMed mission totals from Crew Hub")
@app_commands.describe(year="Year, for example 2026. Leave empty for this year.")
async def stats_cmd(interaction: discord.Interaction, year: Optional[int] = None) -> None:
    await interaction.response.defer(thinking=True)
    try:
        data = await asyncio.to_thread(crewhub.hub.stats, year)
    except crewhub.CrewHubError as exc:
        await interaction.followup.send(f"I couldn't read the stats: {exc}", ephemeral=True)
        return
    totals = data.get("totals") or {}
    names = {m.get("key"): m.get("name") for m in data.get("measures") or []}
    embed = discord.Embed(title=f"📊 vAirMed {data.get('year', year or '')} at a glance", color=0x57F287, url=crewhub.page_url("ops/stats"))
    embed.add_field(name="Flights", value=str(totals.get("flights", 0)), inline=True)
    embed.add_field(name="Hours", value=crewhub.hours(totals.get("minutes", 0)), inline=True)
    embed.add_field(name="Missions", value=str(totals.get("missions", 0)), inline=True)
    embed.add_field(name="Ferry legs", value=str(totals.get("ferry_legs", 0)), inline=True)
    for key, name in names.items():
        embed.add_field(name=short(name or key, 100), value=str(totals.get(key, 0)), inline=True)
    leaders = data.get("leaders") or {}
    top = []
    for key, rows in leaders.items():
        if rows:
            top.append(f"{names.get(key, key)}: **{rows[0].get('ident')}** ({rows[0].get('total')})")
    if top:
        embed.add_field(name="Leaders", value="\n".join(top)[:1024], inline=False)
    landings = data.get("landings") or {}
    best = (landings.get("best") or [None])[0]
    if best:
        embed.add_field(name="Smoothest landing", value=f"**{best.get('ident')}** · {best.get('rate')} fpm at {best.get('airport')}", inline=False)
    airports = data.get("airports") or []
    if airports:
        embed.add_field(name="Busiest airports", value=", ".join(f"{a.get('airport')} ({a.get('flights')})" for a in airports[:5]), inline=False)
    embed.set_footer(text="Counted from accepted Crew Hub reports.")
    await interaction.followup.send(embed=embed)


bot.tree.add_command(dispatch_cmd)
bot.tree.add_command(mission_cmd)
bot.tree.add_command(missions_cmd)
bot.tree.add_command(mission_id_cmd)
bot.tree.add_command(sheetcheck_cmd)
bot.tree.add_command(bases_cmd)
bot.tree.add_command(reload_cmd)
bot.tree.add_command(wx_cmd)
bot.tree.add_command(ferries_cmd)
bot.tree.add_command(stats_cmd)


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise SystemExit("Missing DISCORD_TOKEN. Copy .env.example to .env and paste your bot token.")
    bot.run(DISCORD_TOKEN)
