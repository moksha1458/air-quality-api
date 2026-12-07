"""AirCheck API: dashboard snapshots and normalized MySQL prediction CRUD."""
import logging
import math
import os
import secrets
import json
import time
from functools import lru_cache

import requests
from dotenv import load_dotenv
load_dotenv()
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request as URLRequest, urlopen
from contextlib import asynccontextmanager
from datetime import date as Date, datetime, timezone
from typing import Optional

import numpy as np
from fastapi import FastAPI, Depends, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from aqi import AQI_VERSION, calculate_observed, calculate_concentrations, period_hours, convert_units
from sqlalchemy import func, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from database import Base, engine, get_db, SessionLocal
from models import (
    City, Pollutant, Prediction, PollutionAnalysis,
    EpisodeDetection, PredictionAlert,
)
import prediction as forecast_engine
from prediction import cities, models as ml_models, predict_enhanced, predict_snapshot
from providers import (ProviderError, current_observations, current_weather, reverse_geocode,
                       station_list, nearby_places)

FORECAST_VERSION = forecast_engine.FORECAST_VERSION

logger = logging.getLogger(__name__)


# 1. Startup: preserve existing normalized tables and seed lookup data.
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db_status = "not_configured" if engine is None else "disconnected"
    if engine is not None and SessionLocal is not None:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            inspector = inspect(engine)
            if inspector.has_table("predictions"):
                columns = {c["name"] for c in inspector.get_columns("predictions")}
                required = {"prediction_id", "city_id", "pollutant_id", "prediction_date"}
                if not required.issubset(columns):
                    raise RuntimeError("Existing predictions schema is incompatible. Back up and review it before changing the schema.")
            # create_all only creates missing tables; it never drops/rewrites existing tables.
            Base.metadata.create_all(bind=engine)
            with SessionLocal() as db:
                existing_cities = {v for (v,) in db.query(City.city_name).all()}
                existing_pollutants = {v for (v,) in db.query(Pollutant.pollutant_name).all()}
                db.add_all([City(city_name=n) for n in sorted(set(cities.values()) - existing_cities)])
                db.add_all([Pollutant(pollutant_name=n) for n in sorted(set(ml_models) - existing_pollutants)])
                db.commit()
            app.state.db_status = "connected"
            logger.info("MySQL initialized; %s existing trained models loaded", len(ml_models))
        except Exception:
            app.state.db_status = "disconnected"
            logger.exception("MySQL is unavailable; application will start in degraded mode")
    logger.info("Forecast engine %s loaded from %s", FORECAST_VERSION, forecast_engine.__file__)
    try:
        yield
    finally:
        if engine is not None:
            engine.dispose()


app = FastAPI(title="PranaSense India API", version=FORECAST_VERSION, lifespan=lifespan,
              description="Indian environmental intelligence, actual observation adapters, trained forecasts and normalized MySQL storage")
origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:8080,http://127.0.0.1:8080,http://localhost:5500,http://127.0.0.1:5500").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins,
                   allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Forecast-Version"])


@app.middleware("http")
async def mark_forecast_version(request, call_next):
    response = await call_next(request)
    response.headers["X-Forecast-Version"] = FORECAST_VERSION
    return response


# 2. Request validation and shared helpers.
class PredictionRequest(BaseModel):
    city: str = Field(min_length=1, max_length=100)
    date: str = Field(min_length=8, max_length=10)
    pollutant: str = Field(min_length=2, max_length=20)


def normalize_date(value: Optional[str]) -> str:
    if value is None:
        return datetime.now().strftime("%d-%m-%Y")
    for fmt in ("%d-%m-%Y", "%Y-%m-%d"):
        try:
            day = datetime.strptime(value, fmt)
            if day.year < 1000:
                raise HTTPException(400, "Choose a year from 1000 onwards (MySQL DATE range)")
            return day.date().isoformat()
        except ValueError:
            pass
    raise HTTPException(400, "Use DD-MM-YYYY or YYYY-MM-DD")


def json_safe(value):
    if isinstance(value, np.generic):
        return json_safe(value.item())
    if isinstance(value, np.ndarray):
        return json_safe(value.tolist())
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Model returned a non-finite number")
    return value


def generate_result(request: PredictionRequest):
    day = normalize_date(request.date)
    try:
        return json_safe(predict_enhanced(request.city, day, request.pollutant))
    except (ValueError, KeyError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        logger.exception("Prediction failed")
        raise HTTPException(500, "Model prediction failed") from exc


def verify_admin(x_admin_key: str = Header(default="")):
    expected = os.getenv("ADMIN_API_KEY")
    if not expected:
        raise HTTPException(503, "Admin key is not configured")
    if not secrets.compare_digest(x_admin_key.encode(), expected.encode()):
        raise HTTPException(403, "Invalid admin key")


def db_failure(db, message):
    db.rollback()
    logger.exception(message)
    return HTTPException(503, message)


# 3. Map ML output onto the actual six-table schema.
def apply_prediction(db, record, result):
    city = db.query(City).filter_by(city_name=result["city"]).one_or_none()
    pollutant = db.query(Pollutant).filter_by(pollutant_name=result["pollutant"]).one_or_none()
    if city is None or pollutant is None:
        raise HTTPException(400, "Unsupported city or pollutant")
    record.city = city
    record.pollutant = pollutant
    record.prediction_date = Date.fromisoformat(result["date"])
    record.predicted_amount = result["predicted_amount"]
    if record.analysis is None:
        record.analysis = PollutionAnalysis()
    record.analysis.risk_level = result["pollution_risk"]
    record.analysis.pollution_trend = result["pollution_trend"]
    record.analysis.daily_change = result.get("daily_change")
    if record.episode is None:
        record.episode = EpisodeDetection()
    episode = result["episode_detection"]
    for field in ("status", "actual_amount", "difference", "possible_pollution_episode", "anomaly_flag"):
        setattr(record.episode, field, episode.get(field))
    if record.alert is None:
        record.alert = PredictionAlert()
    record.alert.explanation = result["explanation"]


def serialize_prediction(record):
    if any(child is None for child in (record.analysis, record.episode, record.alert)):
        raise HTTPException(500, "Prediction has missing related records")
    analysis, episode = record.analysis, record.episode
    risk = analysis.risk_level
    episode_data = {"status": episode.status,
                    "possible_pollution_episode": episode.possible_pollution_episode,
                    "anomaly_flag": episode.anomaly_flag}
    if episode.status == "checked":
        episode_data.update(actual_amount=round(episode.actual_amount, 2),
                            difference=round(episode.difference, 2))
    return {
        "prediction_id": record.prediction_id, "city": record.city.city_name,
        "date": record.prediction_date.isoformat(), "pollutant": record.pollutant.pollutant_name,
        "predicted_amount": round(record.predicted_amount, 2),
        "pollution_risk": risk, "pollution_trend": analysis.pollution_trend,
        "daily_change": None if analysis.daily_change is None else round(analysis.daily_change, 2),
        "episode_detection": episode_data, "explanation": record.alert.explanation,
        # Derived from risk_level; no nonexistent alert.high_risk_flag column.
        "high_risk_flag": None if risk == "Unavailable" else risk == "High",
        "created_at": record.created_at, "updated_at": record.updated_at,
    }


def prediction_query(db):
    return db.query(Prediction).options(
        joinedload(Prediction.city), joinedload(Prediction.pollutant),
        joinedload(Prediction.analysis), joinedload(Prediction.episode),
        joinedload(Prediction.alert))


# 4. Information and health endpoints.
@app.get("/")
def home():
    return {"message": "PranaSense India API is running", "version": app.version,
            "backend": "FastAPI", "database": "MySQL (optional for read-only features)",
            "forecast_version": FORECAST_VERSION, "preview": "/predict/preview", "forecast_coverage": "/forecast/coverage",
            "database_design": "Existing normalized relational schema is preserved", "pollutants": list(ml_models),
            "total_models": len(ml_models), "application_tables": 6,
            "crud_operations": ["Create", "Read", "Update", "Delete"],
            "snapshot": "/snapshot", "aqi_version": AQI_VERSION, "aqi_current": "/aqi/current",
            "aqi_calculate": "/aqi/calculate", "aqi_forecast": "/aqi/forecast", "documentation": "/docs"}


@app.get("/health")
def health():
    database_status = "not_configured" if engine is None else "disconnected"
    database_type = "mysql" if engine is not None else None
    if engine is not None:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            database_status = "connected"
            database_type = engine.dialect.name
        except SQLAlchemyError:
            database_status = "disconnected"
    provider_config = {"openaq": bool(os.getenv("OPENAQ_API_KEY")), "gnews": bool(os.getenv("GNEWS_API_KEY")),
                       "gemini": bool(os.getenv("GEMINI_API_KEY")), "maptiler": bool(os.getenv("MAPTILER_API_KEY"))}
    return {"status": "healthy" if database_status == "connected" else "degraded", "api": "running",
            "models_loaded": len(ml_models), "database": database_status, "database_type": database_type,
            "providers_configured": provider_config, "forecast_version": FORECAST_VERSION}


@app.get("/cities")
def get_cities():
    return {"cities": sorted(set(cities.values()))}


@app.get("/pollutants")
def get_pollutants():
    return {"pollutants": list(ml_models)}


@app.get("/forecast/coverage")
def get_forecast_coverage(city: str, pollutant: str):
    try:
        return forecast_engine.forecast_coverage(city, pollutant)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/predict/preview")
def preview_prediction(request: PredictionRequest):
    """Run model inference without creating or changing a database record."""
    return {**generate_result(request), "database_status": "Not saved (preview)"}


def forecast_metadata(result):
    return {key: result[key] for key in (
        "forecast_method", "forecast_steps", "lag_source", "anchor_date",
        "anchor_month", "reference_start", "reference_end", "forecast_version"
    ) if key in result}


# 5. Read-only dashboard endpoint. Preserve the existing prediction.py format.
@app.get("/snapshot")
def snapshot(date: Optional[str] = Query(None), before: int = Query(7, ge=0, le=30),
             after: int = Query(7, ge=0, le=30)):
    day = normalize_date(date)
    try:
        result = json_safe(predict_snapshot(day, before, after))
        if not isinstance(result, dict) or not result.get("cities") or not isinstance(result.get("dates"), list):
            raise RuntimeError("Unexpected snapshot structure")
        return result
    except (ValueError, KeyError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        logger.exception("Snapshot generation failed")
        raise HTTPException(500, "Unable to generate dashboard snapshot") from exc


# 6. CREATE: write the prediction and three child records in one transaction.
@app.post("/predict")
def predict(request: PredictionRequest, db: Session = Depends(get_db)):
    result = generate_result(request)
    try:
        record = Prediction()
        apply_prediction(db, record, result)
        db.add(record)
        db.flush()
        response = serialize_prediction(record)
        db.commit()
        return {**response, **forecast_metadata(result), "database_status": "Saved successfully", "database": "MySQL"}
    except SQLAlchemyError as exc:
        raise db_failure(db, "Unable to save prediction") from exc


# 7. READ.

# GNews proxy. API keys remain on the backend; results are cached briefly.
_news_cache = {}

@app.get("/blogs")
def get_environment_blogs(limit: int = Query(default=10, ge=1, le=10),
                         q: str = Query(default="", max_length=120),
                         category: str = Query(default="all", max_length=30)):
    api_key = os.getenv("GNEWS_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(503, "Blog feed is unavailable: configure GNEWS_API_KEY on the backend")
    category_terms = {"science": "air pollution climate science research", "health": "air pollution public health respiratory", "policy": "India environmental policy CPCB climate", "energy": "renewable energy sustainability India"}
    search = q.strip() or category_terms.get(category.lower(), '"air pollution" OR "air quality" OR environment')
    cache_key = (search.lower(), category.lower(), limit)
    cached = _news_cache.get(cache_key)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    params = urlencode({"q": search, "lang": "en", "max": limit, "sortby": "publishedAt"})
    req = URLRequest(f"https://gnews.io/api/v4/search?{params}",
                     headers={"X-Api-Key": api_key, "Accept": "application/json", "User-Agent": "PranaSenseIndia/1.0"}, method="GET")
    try:
        with urlopen(req, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        logger.warning("GNews returned HTTP %s", exc.code)
        raise HTTPException(502, f"News provider returned HTTP {exc.code}") from exc
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        logger.warning("GNews request failed: %s", exc)
        raise HTTPException(502, "News provider is temporarily unavailable") from exc
    articles, seen = [], set()
    for item in payload.get("articles", []):
        source = item.get("source") or {}
        url = item.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        articles.append({"title": item.get("title"), "description": item.get("description"),
                         "image": item.get("image"), "publishedAt": item.get("publishedAt"),
                         "source": source.get("name"), "url": url, "provider": "GNews"})
    result = {"articles": articles, "totalArticles": payload.get("totalArticles", len(articles)),
              "provider": "GNews", "query": search, "retrieved_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
    _news_cache[cache_key] = (time.monotonic() + 300, result)
    return result

@app.get("/history")
def get_history(db: Session = Depends(get_db)):
    try:
        records = prediction_query(db).order_by(Prediction.prediction_id.desc()).limit(100).all()
        return [serialize_prediction(record) for record in records]
    except SQLAlchemyError as exc:
        raise db_failure(db, "Unable to retrieve predictions") from exc


@app.get("/history/{prediction_id}")
def get_prediction(prediction_id: int, db: Session = Depends(get_db)):
    try:
        record = prediction_query(db).filter_by(prediction_id=prediction_id).one_or_none()
        if record is None:
            raise HTTPException(404, "Prediction not found")
        return serialize_prediction(record)
    except SQLAlchemyError as exc:
        raise db_failure(db, "Unable to retrieve prediction") from exc


# 8. UPDATE and DELETE: retain existing admin-key protection.
@app.put("/history/{prediction_id}")
def update_prediction(prediction_id: int, request: PredictionRequest,
                      db: Session = Depends(get_db), admin: None = Depends(verify_admin)):
    result = generate_result(request)
    try:
        record = db.query(Prediction).filter_by(prediction_id=prediction_id).with_for_update().one_or_none()
        if record is None:
            raise HTTPException(404, "Prediction not found")
        apply_prediction(db, record, result)
        record.updated_at = func.now()
        db.flush()
        db.refresh(record)
        response = serialize_prediction(record)
        db.commit()
        return {**response, **forecast_metadata(result), "database_status": "Updated successfully"}
    except SQLAlchemyError as exc:
        raise db_failure(db, "Unable to update prediction") from exc


@app.delete("/history/{prediction_id}")
def delete_prediction(prediction_id: int, db: Session = Depends(get_db),
                      admin: None = Depends(verify_admin)):
    try:
        record = db.query(Prediction).filter_by(prediction_id=prediction_id).with_for_update().one_or_none()
        if record is None:
            raise HTTPException(404, "Prediction not found")
        db.delete(record)
        db.commit()
        return {"prediction_id": prediction_id, "database_status": "Deleted successfully"}
    except SQLAlchemyError as exc:
        raise db_failure(db, "Unable to delete prediction") from exc


# 9. Environmental intelligence and local geographic data adapters.
class AiraChatRequest(BaseModel):
    messages: list[dict] = Field(min_length=1, max_length=20)
    system_prompt: str = Field(default="You are Aira, the PranaSense India environmental information assistant. Never invent live readings.", max_length=4000)
    provider: str = "gemini"


@app.get("/location/reverse-geocode")
def location_reverse_geocode(lat: float, lon: float):
    try:
        return reverse_geocode(lat, lon)
    except ProviderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@app.get("/weather/current")
def weather_current(lat: float, lon: float):
    try:
        return current_weather(lat, lon)
    except ProviderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@app.get("/environment/current")
def environment_current(lat: float, lon: float, radius_km: float = Query(25, ge=1, le=100)):
    try:
        observations = current_observations(lat, lon, radius_km)
        return {**observations, "aqi": calculate_observed(observations)}
    except ProviderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@app.get("/environment/observations")
def environment_observations(lat: float, lon: float, radius_km: float = Query(25, ge=1, le=100)):
    try:
        observations = current_observations(lat, lon, radius_km)
        return {**observations, "aqi": calculate_observed(observations)}
    except ProviderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


class AQIConcentration(BaseModel):
    pollutant: str = Field(min_length=2, max_length=20)
    concentration: float = Field(ge=0, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=40)
    averaging_period_hours: int


class AQICalculateRequest(BaseModel):
    concentrations: list[AQIConcentration] = Field(min_length=1, max_length=6)


@app.post("/aqi/calculate")
def aqi_calculate(request: AQICalculateRequest):
    """Read-only calculator for user-supplied averaged concentrations; no API key needed."""
    rows = [row.model_dump() for row in request.concentrations]
    names = [row['pollutant'].strip().upper() for row in rows]
    if len(set(names)) != len(names):
        raise HTTPException(400, "Supply each pollutant only once")
    return calculate_concentrations(rows)


@app.get("/aqi/current")
def aqi_current(lat: float, lon: float, radius_km: float = Query(25, ge=1, le=100)):
    """AQI calculated from nearby monitoring-station hourly observations."""
    return environment_current(lat, lon, radius_km)["aqi"]


@app.get("/map/stations")
def map_stations(lat: float, lon: float, radius_km: float = Query(50, ge=1, le=100), limit: int = Query(40, ge=1, le=100)):
    try:
        return station_list(lat, lon, radius_km, limit)
    except ProviderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@app.get("/tourism/destinations")
def tourism_destinations(lat: float, lon: float, radius_m: int = Query(50000, ge=1000, le=100000), limit: int = Query(60, ge=1, le=100)):
    try:
        return nearby_places(lat, lon, radius_m, "tourism", limit)
    except ProviderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@app.get("/health-zones")
def health_zones(lat: float, lon: float, radius_m: int = Query(15000, ge=1000, le=50000), limit: int = Query(80, ge=1, le=100)):
    try:
        return nearby_places(lat, lon, radius_m, "health", limit)
    except ProviderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


_dashboard_prediction_cache = {}

def forecast_aqi_from_predictions(results):
    other_unit = os.getenv("MODEL_AQI_OTHER_UNIT", "").strip()
    co_unit = os.getenv("MODEL_AQI_CO_UNIT", "").strip()
    if (os.getenv("MODEL_AQI_UNITS_VERIFIED", "").lower() != "true"
            or convert_units("PM2.5", 1, other_unit) is None
            or convert_units("CO", 1, co_unit) is None):
        return {"available": False, "value": None, "category": None, "dominantPollutant": None,
                "data_kind": "derived_model_aqi_estimate", "official_cpcb_feed": False,
                "reason": "Training-data units and averaging periods must be verified before enabling model-derived AQI.",
                "subIndices": [], "aqi_version": AQI_VERSION}
    rows = [{"pollutant": p["pollutant"], "concentration": p.get("predicted_amount"),
             "unit": co_unit if p["pollutant"] == "CO" else other_unit,
             "averaging_period_hours": period_hours(p["pollutant"])}
            for p in results if p.get("status") == "available" and p.get("forecast_method") != "retrospective_scenario"]
    return calculate_concentrations(rows, kind="derived_model_aqi_estimate")


@app.get("/dashboard/predictions")
def dashboard_predictions(city: str, date: Optional[str] = Query(None)):
    day = normalize_date(date)
    if city not in set(cities.values()):
        raise HTTPException(400, "Selected city is not supported by the supplied trained models")
    key = (city, day)
    cached = _dashboard_prediction_cache.get(key)
    if cached and cached[0] > time.monotonic():
        return {**cached[1], "forecast_aqi": forecast_aqi_from_predictions(cached[1]["predictions"])}
    results = []
    for pollutant in ml_models:
        try:
            prediction_result = json_safe(predict_enhanced(city, day, pollutant))
            results.append({"pollutant": pollutant, "status": "available", "predicted_amount": prediction_result.get("predicted_amount"),
                            "unit": prediction_result.get("unit"), "date": prediction_result.get("date"),
                            "pollution_risk": prediction_result.get("pollution_risk"), "pollution_trend": prediction_result.get("pollution_trend"),
                            "daily_change": prediction_result.get("daily_change"), "explanation": prediction_result.get("explanation"),
                            "forecast_method": prediction_result.get("forecast_method"), "forecast_version": prediction_result.get("forecast_version"),
                            "data_kind": "trained_model_prediction"})
        except Exception as exc:
            logger.warning("Dashboard forecast unavailable for %s/%s: %s", city, pollutant, exc)
            results.append({"pollutant": pollutant, "status": "unavailable", "reason": str(exc)[:220], "data_kind": "trained_model_prediction"})
    payload = {"city": city, "date": day, "forecast_kind": "trained_model_predictions_not_current_measurements",
               "forecast_version": FORECAST_VERSION, "predictions": results, "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
    _dashboard_prediction_cache[key] = (time.monotonic() + 900, payload)
    return {**payload, "forecast_aqi": forecast_aqi_from_predictions(results)}


@app.get("/aqi/forecast")
def aqi_forecast(city: str, date: Optional[str] = Query(None)):
    """Optional unvalidated model-derived AQI estimate, not a current observation."""
    payload = dashboard_predictions(city, date)
    return {"city": payload["city"], "date": payload["date"], **payload["forecast_aqi"]}


@app.get("/settings/providers")
def provider_status():
    return {"database_configured": bool(os.getenv("DATABASE_URL")),
            "openaq_configured": bool(os.getenv("OPENAQ_API_KEY")),
            "gnews_configured": bool(os.getenv("GNEWS_API_KEY")),
            "gemini_configured": bool(os.getenv("GEMINI_API_KEY")),
            "maptiler_configured": bool(os.getenv("MAPTILER_API_KEY")),
            "nominatim_user_agent_configured": bool(os.getenv("NOMINATIM_USER_AGENT")),
            "secrets_returned": False}


@app.post("/aira/chat")
def aira_chat(request: AiraChatRequest):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(503, "Aira AI is not configured. Add GEMINI_API_KEY to the backend .env file; the local guidance mode remains available.")
    if not request.messages or len(request.messages) > 20:
        raise HTTPException(422, "Provide between 1 and 20 chat messages")
    contents = []
    for message in request.messages[-20:]:
        role = "model" if message.get("role") in ("assistant", "model") else "user"
        content = str(message.get("content", message.get("text", "")))[:6000]
        if content.strip():
            contents.append({"role": role, "parts": [{"text": content}]})
    if not contents:
        raise HTTPException(422, "No usable message content was provided")
    body = {"systemInstruction": {"parts": [{"text": request.system_prompt[:4000]}]}, "contents": contents,
            "generationConfig": {"temperature": 0.35, "maxOutputTokens": 900}}
    try:
        response = requests.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
                                 params={"key": api_key}, json=body, timeout=25)
        if response.status_code in (400, 401, 403):
            raise HTTPException(502, "Gemini rejected the configured backend key. Check its validity and API permissions.")
        if response.status_code == 429:
            raise HTTPException(503, "Gemini quota or rate limit reached. Try again later.")
        response.raise_for_status()
        payload = response.json()
        parts = payload.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        answer = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not answer:
            raise HTTPException(502, "Gemini returned an empty response")
        return {"answer": answer, "provider": "Gemini", "model": "gemini-2.5-flash"}
    except HTTPException:
        raise
    except requests.RequestException as exc:
        logger.warning("Aira Gemini request failed: %s", exc)
        raise HTTPException(502, "Aira could not reach Gemini right now") from exc


# 9. Statistics: check all six tables and the prediction relationships.
@app.get("/statistics")
def get_statistics(db: Session = Depends(get_db)):
    try:
        tables = {"total_cities": City, "total_pollutants": Pollutant,
                  "total_predictions": Prediction, "analysis_records": PollutionAnalysis,
                  "episode_records": EpisodeDetection, "alert_records": PredictionAlert}
        counts = {name: db.query(func.count()).select_from(table).scalar() for name, table in tables.items()}
        counts["incomplete_predictions"] = db.query(Prediction).filter(
            (~Prediction.analysis.has()) | (~Prediction.episode.has()) | (~Prediction.alert.has())).count()
        counts["data_consistency"] = "Consistent" if (
            counts["total_predictions"] == counts["analysis_records"] == counts["episode_records"]
            == counts["alert_records"] and counts["incomplete_predictions"] == 0) else "Inconsistent"
        return counts
    except SQLAlchemyError as exc:
        raise db_failure(db, "Unable to retrieve database statistics") from exc
