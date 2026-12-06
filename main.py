"""AirCheck API: dashboard snapshots and normalized MySQL prediction CRUD."""
import logging
import math
import os
import secrets
from contextlib import asynccontextmanager
from datetime import date as Date, datetime
from typing import Optional

import numpy as np
from fastapi import FastAPI, Depends, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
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

FORECAST_VERSION = forecast_engine.FORECAST_VERSION

logger = logging.getLogger(__name__)


# 1. Startup: preserve existing normalized tables and seed lookup data.
@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        inspector = inspect(engine)
        if inspector.has_table("predictions"):
            columns = {c["name"] for c in inspector.get_columns("predictions")}
            required = {"prediction_id", "city_id", "pollutant_id", "prediction_date"}
            if not required.issubset(columns):
                raise RuntimeError("Old predictions schema detected. Back up and review migration before starting.")
        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            existing_cities = {v for (v,) in db.query(City.city_name).all()}
            existing_pollutants = {v for (v,) in db.query(Pollutant.pollutant_name).all()}
            db.add_all([City(city_name=n) for n in sorted(set(cities.values()) - existing_cities)])
            db.add_all([Pollutant(pollutant_name=n) for n in sorted(set(ml_models) - existing_pollutants)])
            db.commit()
        logger.info("Database initialized; %s models loaded", len(ml_models))
        logger.info("Forecast engine %s loaded from %s", FORECAST_VERSION, forecast_engine.__file__)
        yield
    finally:
        engine.dispose()


app = FastAPI(title="Air Quality Prediction API", version=FORECAST_VERSION, lifespan=lifespan,
              description="Air quality snapshots and prediction CRUD with normalized MySQL storage")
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
    city: str
    date: str
    pollutant: str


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
    return {"message": "Air Quality API is running", "version": app.version,
            "backend": "FastAPI", "database": "MySQL",
            "forecast_version": FORECAST_VERSION, "preview": "/predict/preview", "forecast_coverage": "/forecast/coverage",
            "database_design": "Normalized relational schema", "pollutants": list(ml_models),
            "total_models": len(ml_models), "application_tables": 6,
            "crud_operations": ["Create", "Read", "Update", "Delete"],
            "snapshot": "/snapshot", "documentation": "/docs"}


@app.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "healthy", "api": "running", "models_loaded": len(ml_models),
                "database": "connected", "database_type": engine.dialect.name, "forecast_version": FORECAST_VERSION}
    except SQLAlchemyError as exc:
        raise db_failure(db, "Database connection failed") from exc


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
