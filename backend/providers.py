"""External data adapters for PranaSense India.

All providers are accessed server-side. Results include source and retrieval
metadata. Missing provider coverage is returned as unavailable, never as zero.
"""
from __future__ import annotations

import logging
import math
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from aqi import finite, pollutant_average, timestamp

logger = logging.getLogger(__name__)

OPENAQ_BASE = "https://api.openaq.org/v3"
OPEN_METEO_BASE = "https://api.open-meteo.com/v1/forecast"
NOMINATIM_BASE = "https://nominatim.openstreetmap.org/reverse"
OVERPASS_URL = os.getenv("OVERPASS_URL", "https://overpass-api.de/api/interpreter")

_cache: dict[str, tuple[float, Any]] = {}
_cache_lock = threading.Lock()
_session = requests.Session()
_session.headers.update({"User-Agent": os.getenv("PRANASENSE_USER_AGENT", "PranaSenseIndia/1.0 (local environmental dashboard)"), "Accept": "application/json"})


def _cached(key: str, ttl: int, fetch):
    now = time.monotonic()
    with _cache_lock:
        item = _cache.get(key)
        if item and item[0] > now:
            return item[1]
    value = fetch()
    with _cache_lock:
        _cache[key] = (now + ttl, value)
        # Keep the process cache bounded.
        if len(_cache) > 400:
            expired = [k for k, (expires, _) in _cache.items() if expires <= now]
            for old in expired:
                _cache.pop(old, None)
    return value


def _get_json(url: str, *, params=None, headers=None, timeout=15):
    response = _session.get(url, params=params, headers=headers, timeout=timeout)
    if response.status_code == 429:
        raise ProviderError("The external provider rate limit has been reached. Retry later.", 503)
    if response.status_code >= 400:
        raise ProviderError(f"External provider returned HTTP {response.status_code}.", 502)
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError("External provider returned invalid JSON.", 502) from exc


class ProviderError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _coord(lat: float, lon: float):
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ProviderError("Latitude or longitude is out of range.", 422)


def reverse_geocode(lat: float, lon: float):
    _coord(lat, lon)
    key = f"reverse:{lat:.3f}:{lon:.3f}"
    def fetch():
        data = _get_json(NOMINATIM_BASE, params={"lat": lat, "lon": lon, "format": "jsonv2", "addressdetails": 1, "zoom": 10}, headers={"User-Agent": os.getenv("NOMINATIM_USER_AGENT", "PranaSenseIndia/1.0 (configure NOMINATIM_USER_AGENT) ")}, timeout=12)
        address = data.get("address") or {}
        city = address.get("city") or address.get("town") or address.get("village") or address.get("municipality") or address.get("county")
        return {"latitude": lat, "longitude": lon, "city": city, "state": address.get("state"), "country": address.get("country"), "country_code": address.get("country_code"), "display_name": data.get("display_name"), "source": "OpenStreetMap Nominatim", "retrieved_at": datetime.now(timezone.utc).isoformat()}
    try:
        return _cached(key, 86400, fetch)
    except ProviderError:
        raise
    except requests.RequestException as exc:
        logger.warning("Nominatim request failed: %s", exc)
        raise ProviderError("Reverse geocoding is temporarily unavailable.", 502) from exc


def current_weather(lat: float, lon: float):
    _coord(lat, lon)
    key = f"weather:{lat:.2f}:{lon:.2f}"
    def fetch():
        params = {"latitude": lat, "longitude": lon, "current": "temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m,wind_direction_10m,weather_code", "timezone": "auto"}
        data = _get_json(OPEN_METEO_BASE, params=params, timeout=15)
        current = data.get("current") or {}
        if not current:
            raise ProviderError("Open-Meteo did not return current weather fields.", 502)
        return {"latitude": data.get("latitude", lat), "longitude": data.get("longitude", lon), "current": current, "units": data.get("current_units", {}), "source": "Open-Meteo forecast model (current-condition estimate; not a ground weather-station observation)", "data_kind": "model_estimate", "retrieved_at": datetime.now(timezone.utc).isoformat()}
    try:
        return _cached(key, 600, fetch)
    except ProviderError:
        raise
    except requests.RequestException as exc:
        logger.warning("Open-Meteo weather failed: %s", exc)
        raise ProviderError("Weather provider is temporarily unavailable.", 502) from exc


def _openaq_headers():
    key = os.getenv("OPENAQ_API_KEY", "").strip()
    if not key:
        raise ProviderError("Ground-monitoring observations are unavailable: configure OPENAQ_API_KEY in the backend .env file.", 503)
    return {"X-API-Key": key, "Accept": "application/json"}


def _openaq_get(path: str, params=None):
    return _get_json(f"{OPENAQ_BASE}{path}", params=params, headers=_openaq_headers(), timeout=20)


def _distance_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _find_locations(lat: float, lon: float, radius_km: float = 25, limit: int = 30):
    radius_m = min(max(int(radius_km * 1000), 1000), 100000)
    data = _openaq_get("/locations", {"coordinates": f"{lat},{lon}", "radius": radius_m, "iso": "IN", "limit": limit, "page": 1})
    return data.get("results") or []


def _sensor_parameter(sensor):
    param = sensor.get("parameter") or {}
    name = (param.get("name") or param.get("displayName") or "").strip().lower().replace("₂", "2").replace("₃", "3")
    aliases = {"pm25": "PM2.5", "pm2.5": "PM2.5", "pm10": "PM10", "no2": "NO2", "so2": "SO2", "o3": "O3", "co": "CO"}
    return aliases.get(name.replace("_", "").replace("-", "")) or aliases.get(name)


def _measurement_records(lat: float, lon: float, radius_km: float = 25):
    locations = _find_locations(lat, lon, radius_km)
    desired = {"PM2.5", "PM10", "NO2", "SO2", "O3", "CO"}
    candidates = []
    for location in locations:
        sensors = location.get("sensors") or []
        available = {_sensor_parameter(s) for s in sensors}
        count = len(available & desired)
        if count:
            loc_coords = location.get("coordinates") or {}
            slat, slon = loc_coords.get("latitude"), loc_coords.get("longitude")
            if slat is None or slon is None:
                continue
            candidates.append((count, _distance_km(lat, lon, slat, slon), location))
    if not candidates:
        return None, [], "No OpenAQ monitoring station with the requested pollutant sensors was found within the search radius."
    # Prefer the station with most requested parameters, then the closest one.
    _, dist, location = sorted(candidates, key=lambda x: (-x[0], x[1]))[0]
    location_id = location.get("id")
    latest_payload = _openaq_get(f"/locations/{location_id}/latest", {"limit": 100})
    latest_by_sensor = {r.get("sensorsId"): r for r in (latest_payload.get("results") or [])}
    now = datetime.now(timezone.utc)
    start = (now - timedelta(hours=24)).isoformat(timespec="seconds").replace("+00:00", "Z")
    end = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    output = []
    for sensor in (location.get("sensors") or []):
        pollutant = _sensor_parameter(sensor)
        if pollutant not in desired:
            continue
        sensor_id = sensor.get("id")
        latest = latest_by_sensor.get(sensor_id) or {}
        param = sensor.get("parameter") or {}
        unit = param.get("units") or latest.get("parameter", {}).get("units")
        latest_value = latest.get("value")
        latest_dt = latest.get("datetime") or {}
        latest_time = latest_dt.get("utc") if isinstance(latest_dt, dict) else latest_dt
        # Hourly aggregates are used for CPCB averaging-period validation.
        hourly_values = []
        try:
            hours_payload = _openaq_get(f"/sensors/{sensor_id}/hours", {"datetime_from": start, "datetime_to": end, "limit": 100, "page": 1})
            for point in (hours_payload.get("results") or []):
                value = point.get("value")
                # OpenAQ v3 nests aggregation times inside period; end time
                # identifies the completed hour. Legacy flat fields are tolerated.
                period = point.get("period") or {}
                dtt = period.get("datetimeTo") or point.get("datetimeTo") or {}
                dtf = period.get("datetimeFrom") or point.get("datetimeFrom") or {}
                stamp = dtt.get("utc") if isinstance(dtt, dict) else dtt
                if not stamp:
                    beginning = timestamp(dtf.get("utc") if isinstance(dtf, dict) else dtf)
                    stamp = (beginning + timedelta(hours=1)).isoformat() if beginning else None
                value = finite(value)
                if value is not None and timestamp(stamp) is not None:
                    hourly_values.append({"value": value, "timestamp": stamp, "observed_count": (point.get("coverage") or {}).get("observedCount")})
        except ProviderError as exc:
            logger.info("OpenAQ hourly data unavailable for sensor %s: %s", sensor_id, exc)
        output.append({"pollutant": pollutant, "sensor_id": sensor_id, "value": latest_value, "unit": unit, "timestamp": latest_time, "hourly_values": hourly_values})
    coords = location.get("coordinates") or {}
    return {"id": location_id, "name": location.get("name"), "city": location.get("locality"), "country": location.get("country", {}).get("name") if isinstance(location.get("country"), dict) else "India", "latitude": coords.get("latitude"), "longitude": coords.get("longitude"), "distance_km": round(dist, 2), "source": "OpenAQ community data platform; upstream monitoring providers vary"}, output, None


def current_observations(lat: float, lon: float, radius_km: float = 25):
    _coord(lat, lon)
    key = f"observations:{lat:.2f}:{lon:.2f}:{radius_km:.0f}"
    def fetch():
        station, readings, note = _measurement_records(lat, lon, radius_km)
        if station is None:
            return {"status": "unavailable", "reason": note, "station": None, "measurements": [], "source": "OpenAQ", "retrieved_at": datetime.now(timezone.utc).isoformat()}
        results = []
        reference = datetime.now(timezone.utc)
        for r in readings:
            hourly = sorted(r["hourly_values"], key=lambda x: x["timestamp"])
            average = pollutant_average(r, reference)
            results.append({"pollutant": r["pollutant"], "value": finite(r.get("value")),
                            "unit": r.get("unit"), "timestamp": r.get("timestamp"), "source": "OpenAQ",
                            "sensor_id": r.get("sensor_id"), "data_kind": "ground_monitor_observation",
                            "hourly_values": hourly, "averaging_period_hours": average["averagingPeriodHours"],
                            "valid_hour_count": average["validHourCount"], "minimum_valid_hours": 16,
                            "cpcb_average": average.get("concentration"), "cpcb_average_unit": average.get("unit"),
                            "valid_for_cpcb_subindex": average["valid"]})
        return {"status": "available" if results else "unavailable", "reason": None if results else "No pollutant sensors returned readings at the selected station.", "station": station, "measurements": results, "source": "OpenAQ", "retrieved_at": reference.isoformat()}
    try:
        return _cached(key, 300, fetch)
    except ProviderError:
        raise
    except requests.RequestException as exc:
        logger.warning("OpenAQ observations failed: %s", exc)
        raise ProviderError("OpenAQ observations are temporarily unavailable.", 502) from exc


def station_list(lat: float, lon: float, radius_km: float = 50, limit: int = 40):
    _coord(lat, lon)
    key = f"stations:{lat:.2f}:{lon:.2f}:{radius_km:.0f}:{limit}"
    def fetch():
        locations = _find_locations(lat, lon, radius_km, limit)
        out = []
        for location in locations:
            coords = location.get("coordinates") or {}
            slat, slon = coords.get("latitude"), coords.get("longitude")
            if slat is None or slon is None:
                continue
            params = sorted({p for p in (_sensor_parameter(s) for s in (location.get("sensors") or [])) if p})
            out.append({"id": location.get("id"), "name": location.get("name") or "Unnamed monitoring location", "city": location.get("locality"), "latitude": slat, "longitude": slon, "distance_km": round(_distance_km(lat, lon, slat, slon), 2), "parameters": params, "provider": "OpenAQ", "source": "OpenAQ location metadata", "last_updated": location.get("datetimeLast") or location.get("datetimeFirst")})
        return {"stations": sorted(out, key=lambda s: s["distance_km"]), "source": "OpenAQ", "retrieved_at": datetime.now(timezone.utc).isoformat()}
    try:
        return _cached(key, 900, fetch)
    except ProviderError:
        raise
    except requests.RequestException as exc:
        logger.warning("OpenAQ station search failed: %s", exc)
        raise ProviderError("OpenAQ station metadata is temporarily unavailable.", 502) from exc


def _overpass_query(lat: float, lon: float, radius_m: int, kind: str):
    if kind == "tourism":
        selectors = '["name"]["tourism"~"attraction|museum|viewpoint|zoo|theme_park|aquarium|gallery|artwork|information"]'
        historic = '["name"]["historic"~"monument|castle|archaeological_site|memorial|ruins"]'
        leisure = '["name"]["leisure"~"park|garden|nature_reserve"]'
        body = f'node(around:{radius_m},{lat},{lon}){selectors};way(around:{radius_m},{lat},{lon}){selectors};relation(around:{radius_m},{lat},{lon}){selectors};node(around:{radius_m},{lat},{lon}){historic};way(around:{radius_m},{lat},{lon}){historic};relation(around:{radius_m},{lat},{lon}){historic};node(around:{radius_m},{lat},{lon}){leisure};way(around:{radius_m},{lat},{lon}){leisure};relation(around:{radius_m},{lat},{lon}){leisure};'
    else:
        amenities = '["name"]["amenity"~"hospital|clinic|doctors|dentist|pharmacy|emergency"]'
        green = '["name"]["leisure"~"park|garden|nature_reserve"]'
        recreation = '["name"]["landuse"="recreation_ground"]'
        body = f'node(around:{radius_m},{lat},{lon}){amenities};way(around:{radius_m},{lat},{lon}){amenities};relation(around:{radius_m},{lat},{lon}){amenities};node(around:{radius_m},{lat},{lon}){green};way(around:{radius_m},{lat},{lon}){green};relation(around:{radius_m},{lat},{lon}){green};node(around:{radius_m},{lat},{lon}){recreation};way(around:{radius_m},{lat},{lon}){recreation};relation(around:{radius_m},{lat},{lon}){recreation};'
    return f"[out:json][timeout:25];({body});out center tags 100;"


def _osm_records(element, lat, lon, kind):
    tags = element.get("tags") or {}
    point = element.get("center") or element
    y, x = point.get("lat"), point.get("lon")
    if y is None or x is None or not tags.get("name"):
        return None
    address_parts = [tags.get(k) for k in ("addr:housenumber", "addr:street", "addr:suburb", "addr:city", "addr:state", "addr:postcode") if tags.get(k)]
    if kind == "tourism":
        category = tags.get("tourism") or tags.get("historic") or tags.get("leisure") or tags.get("natural") or "attraction"
        label = "Tourism / heritage listing"
    else:
        amenity = tags.get("amenity")
        if amenity in {"hospital", "clinic", "doctors", "dentist", "pharmacy", "emergency"}:
            category, label = amenity, "Healthcare facility"
        else:
            category = tags.get("leisure") or tags.get("landuse") or "green_space"
            label = "Mapped green space (not a medical safety certification)"
    return {"id": f"{element.get('type')}:{element.get('id')}", "name": tags["name"], "category": category, "category_label": label, "latitude": y, "longitude": x, "distance_km": round(_distance_km(lat, lon, y, x), 2), "address": ", ".join(address_parts) if address_parts else None, "state": tags.get("addr:state"), "description": tags.get("description") or tags.get("description:en"), "website": tags.get("website") or tags.get("contact:website"), "phone": tags.get("phone") or tags.get("contact:phone"), "opening_hours": tags.get("opening_hours"), "source": "OpenStreetMap community-mapped data", "source_url": f"https://www.openstreetmap.org/{element.get('type')}/{element.get('id')}", "retrieved_at": datetime.now(timezone.utc).isoformat()}


def nearby_places(lat: float, lon: float, radius_m: int = 50000, kind: str = "tourism", limit: int = 80):
    _coord(lat, lon)
    radius_m = min(max(int(radius_m), 1000), 100000)
    limit = min(max(int(limit), 1), 100)
    key = f"osm:{kind}:{lat:.2f}:{lon:.2f}:{radius_m}:{limit}"
    def fetch():
        query = _overpass_query(lat, lon, radius_m, kind)
        response = _session.post(OVERPASS_URL, data={"data": query}, timeout=35, headers={"User-Agent": _session.headers["User-Agent"]})
        if response.status_code == 429:
            raise ProviderError("OpenStreetMap Overpass rate limit reached. Retry later.", 503)
        if response.status_code >= 400:
            raise ProviderError(f"OpenStreetMap Overpass returned HTTP {response.status_code}.", 502)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError("OpenStreetMap returned invalid data.", 502) from exc
        records = []
        seen = set()
        for element in payload.get("elements", []):
            item = _osm_records(element, lat, lon, kind)
            if item and item["id"] not in seen:
                records.append(item); seen.add(item["id"])
        records.sort(key=lambda x: x["distance_km"])
        return {"results": records[:limit], "total_returned": min(len(records), limit), "source": "OpenStreetMap / Overpass API", "data_kind": "community_mapped_geographic_records", "retrieved_at": datetime.now(timezone.utc).isoformat(), "notice": "Community-mapped records; completeness and current operating status are not guaranteed."}
    try:
        return _cached(key, 3600, fetch)
    except ProviderError:
        raise
    except requests.RequestException as exc:
        logger.warning("Overpass request failed: %s", exc)
        raise ProviderError("OpenStreetMap geographic search is temporarily unavailable.", 502) from exc
