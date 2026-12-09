"""
Crew Hub (crew.vairmedintl.com, phpVMS 7 + AirMedOps 1.3) for the Discord bot.

Set CREWHUB_API_KEY (a Crew Hub pilot's API key, from that pilot's Crew Hub profile) and the bot takes its
missions from Crew Hub instead of the Google Sheets, and /ferries and /stats come alive.
Leave it empty and the bot keeps using the sheets exactly as before.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Optional

import requests

log = logging.getLogger("virtual-airmed-bot.crewhub")

CREWHUB_URL = os.getenv("CREWHUB_URL", "https://crew.vairmedintl.com").strip().rstrip("/")
CREWHUB_API_KEY = os.getenv("CREWHUB_API_KEY", "").strip()
# auto: Crew Hub when CREWHUB_API_KEY is set, otherwise the sheets. crewhub / sheets force one.
MISSION_SOURCE = os.getenv("MISSION_SOURCE", "auto").strip().lower()
USER_AGENT = "VirtualAirMedDiscordBot/1.1 (+Crew Hub)"

PRIORITY_NAMES = {"emergent": "Emergency", "urgent": "High", "routine": "Routine"}
SCENE_ROLES = ("scene", "pickup")
DESTINATION_ROLES = ("receiving", "drop")


class CrewHubError(RuntimeError):
    pass


def uses_crewhub() -> bool:
    if MISSION_SOURCE == "sheets":
        return False
    if MISSION_SOURCE == "crewhub":
        return True
    return bool(CREWHUB_API_KEY)


def page_url(path: str) -> str:
    return f"{CREWHUB_URL}/{path.lstrip('/')}"


class CrewHub:
    def __init__(self, base_url: str = CREWHUB_URL, api_key: str = CREWHUB_API_KEY) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._airports: dict[str, Optional[dict[str, Any]]] = {}
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def get(self, path: str, params: Optional[dict[str, Any]] = None, auth: bool = True) -> Any:
        if auth and not self.api_key:
            raise CrewHubError("CREWHUB_API_KEY is not set, so the bot can't read Crew Hub.")
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        if auth:
            headers["X-API-Key"] = self.api_key
        url = f"{self.base_url}/api/{path.lstrip('/')}"
        try:
            r = requests.get(url, params=params, headers=headers, timeout=25)
        except requests.RequestException as exc:
            raise CrewHubError(f"Crew Hub didn't answer: {type(exc).__name__}") from exc
        if r.status_code == 401:
            raise CrewHubError("Crew Hub refused the API key (401). Check CREWHUB_API_KEY.")
        if r.status_code == 404 and path.startswith("airmed/ops"):
            raise CrewHubError("Crew Hub doesn't have AirMedOps 1.3 yet (404). Update the module first.")
        if r.status_code >= 400:
            raise CrewHubError(f"Crew Hub returned HTTP {r.status_code} for {path}.")
        try:
            return r.json()
        except ValueError as exc:
            raise CrewHubError("Crew Hub sent something that isn't JSON.") from exc

    # -- Data -------------------------------------------------------------------------------------------

    def board(self) -> dict[str, Any]:
        return (self.get("airmed/ops/board") or {}).get("data") or {}

    def stats(self, year: Optional[int] = None) -> dict[str, Any]:
        params: dict[str, Any] = {"scope": "all"}
        if year:
            params["year"] = int(year)
        return (self.get("airmed/ops/stats", params) or {}).get("data") or {}

    def airport(self, icao: str) -> Optional[dict[str, Any]]:
        """Name and position of a Crew Hub airport, cached for the life of the bot."""
        key = (icao or "").strip().upper()
        if not key:
            return None
        with self._lock:
            if key in self._airports:
                return self._airports[key]
        info: Optional[dict[str, Any]] = None
        try:
            data = (self.get(f"airports/{key}") or {}).get("data") or {}
            lat, lon = data.get("lat"), data.get("lon")
            info = {"icao": key, "name": str(data.get("name") or key),
                    "lat": float(lat) if lat not in (None, "") else None, "lon": float(lon) if lon not in (None, "") else None}
        except CrewHubError as exc:
            log.info("No airport details for %s: %s", key, exc)
        with self._lock:
            self._airports[key] = info
        return info


hub = CrewHub()


# -- Missions -------------------------------------------------------------------------------------------


def _first(stops: list[dict[str, Any]], roles: tuple[str, ...]) -> Optional[dict[str, Any]]:
    return next((s for s in stops if s.get("role") in roles), None)


def _last(stops: list[dict[str, Any]], roles: tuple[str, ...]) -> Optional[dict[str, Any]]:
    return next((s for s in reversed(stops) if s.get("role") in roles), None)


def _stop_name(stop: Optional[dict[str, Any]], airport: Optional[dict[str, Any]], with_code: bool = True) -> str:
    if not stop:
        return ""
    name = (stop.get("name") or "").strip() or (airport or {}).get("name") or ""
    code = (stop.get("airport") or "").strip().upper()
    if not with_code:
        return name or code
    if name and code and code not in name.upper():
        return f"{name} ({code})"
    return name or code


def duration_from_minutes(minutes: Any) -> Optional[str]:
    try:
        m = int(minutes)
    except (TypeError, ValueError):
        return None
    if m <= 0:
        return None
    if m <= 30:
        return "Short"
    if m <= 60:
        return "Medium"
    return "Long"


def aircraft_text(mission: dict[str, Any], default: str) -> str:
    """Bot aircraft string ("display | type | registration") from the Crew Hub mission."""
    a = mission.get("aircraft") or None
    if a:
        kind = (a.get("icao") or a.get("subfleet") or "").strip()
        parts = ["AirMed", kind, (a.get("registration") or "").strip()]
        return " | ".join(p for p in parts if p)
    subfleets = mission.get("subfleets") or []
    if subfleets:
        return f"AirMed | {subfleets[0]}"
    return default


def mission_fields(m: dict[str, Any], default_aircraft: str) -> dict[str, Any]:
    """Everything the bot's Mission card needs from one Crew Hub mission (see bot.Mission)."""
    stops = list(m.get("stops") or [])
    base = _first(stops, ("base",)) or (stops[0] if stops else None)
    scene = _first(stops, SCENE_ROLES)
    dest = _first(stops, DESTINATION_ROLES)
    back = _last(stops, ("return",))
    if scene is None and dest is not None:
        scene = dest  # A straight transfer: the "incident" on the map is the receiving end.

    base_ap = hub.airport(base.get("airport")) if base else None
    scene_ap = hub.airport(scene.get("airport")) if scene else None
    dest_ap = hub.airport(dest.get("airport")) if dest else None

    scene_lat = (scene_ap or {}).get("lat")
    scene_lon = (scene_ap or {}).get("lon")
    briefing = " ".join(x for x in [(m.get("briefing") or "").strip(), (m.get("remarks") or "").strip()] if x)
    code = (m.get("code") or f"M{m.get('id')}").strip()
    return {
        "mission_id": code,
        "source_name": "Crew Hub",
        "source_base": ((base or {}).get("airport") or "").upper(),
        "base_name": _stop_name(base, base_ap) or ((base or {}).get("airport") or "Base"),
        "base_lat": (base_ap or {}).get("lat"),
        "base_lon": (base_ap or {}).get("lon"),
        "incident_type": (m.get("title") or m.get("kind_label") or "").strip(),
        "location": _stop_name(scene, scene_ap) or (scene or {}).get("notes", ""),
        "coordinates_text": f"{scene_lat:.4f}, {scene_lon:.4f}" if scene_lat is not None and scene_lon is not None else "",
        "incident_lat": scene_lat,
        "incident_lon": scene_lon,
        "patients": "",
        "injuries": (m.get("patient") or "").strip(),
        "destination": _stop_name(dest, dest_ap, with_code=False),  # The card adds the code (helipad) itself.
        "helipad": ((dest or {}).get("airport") or "").upper(),
        "rationale": briefing,
        "assigned_to": "",
        "discord_user_id": "",
        "status": "open",
        "aircraft": aircraft_text(m, default_aircraft),
        "return_airport": ((back or base or {}).get("airport") or "").upper(),
        "priority": PRIORITY_NAMES.get((m.get("priority") or "").lower(), "Routine"),
        "duration": duration_from_minutes(m.get("est_minutes")),
        "raw": {
            "number": code,
            "crewhub_id": str(m.get("id") or ""),
            "crewhub_url": page_url(f"ops/missions/{m.get('id')}"),
            "kind": (m.get("kind_label") or "").strip(),
            "slots_left": str(m.get("slots_left") if m.get("slots_left") is not None else ""),
            "closes_at": (m.get("closes_at") or ""),
            "est_minutes": str(m.get("est_minutes") or ""),
        },
    }


# -- Ferries and stats ----------------------------------------------------------------------------------


def ferry_line(f: dict[str, Any]) -> str:
    a = f.get("aircraft") or {}
    reg = a.get("registration") or "?"
    kind = a.get("icao") or a.get("subfleet") or ""
    where = a.get("location") or f.get("from") or "?"
    mode = "Airlift" if f.get("mode") == "airlift" else "Fly"
    if f.get("mode") == "airlift":
        carrier = (f.get("carrier") or {}).get("registration")
        mode += f" in {carrier}" if carrier else (" (" + ", ".join(f.get("carrier_subfleets") or []) + ")" if f.get("carrier_subfleets") else "")
    priority = PRIORITY_NAMES.get((f.get("priority") or "").lower(), "Routine")
    holder = f.get("holder") or None
    who = f"leg held by {holder.get('ident')}" if holder and holder.get("ident") else "next leg open"
    due = f" · due {str(f.get('deadline'))[:10]}" if f.get("deadline") else ""
    legs = f" · {f.get('legs_done')} leg(s) flown" if f.get("legs_done") else ""
    return f"`{f.get('code')}` **{reg}**{f' ({kind})' if kind else ''} · {where} → **{f.get('to')}** · {mode} · {priority}{due}{legs} · {who}"


def hours(minutes: Any) -> str:
    try:
        return f"{int(minutes) / 60:.1f}"
    except (TypeError, ValueError):
        return "0.0"
