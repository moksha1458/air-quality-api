
# =====================================================
# AIR QUALITY PREDICTION API
# FASTAPI + MACHINE LEARNING + MYSQL
# =====================================================

import os
import pickle
import logging
import secrets
import math

import pandas as pd
import numpy as np

from datetime import date
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import (
    FastAPI,
    HTTPException,
    Depends,
    Header
)

from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from sqlalchemy import text
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import SQLAlchemyError

from database import Base, engine, get_db, SessionLocal

from models import (
    City,
    Pollutant,
    Prediction,
    PollutionAnalysis,
    EpisodeDetection,
    PredictionAlert
)


# =====================================================
# LOGGING
# =====================================================

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger(__name__)


# =====================================================
# LOAD MACHINE LEARNING MODELS
# =====================================================

MODEL_PATH = (
    Path(__file__).resolve().parent
    / "air_quality_models.pkl"
)

with open(MODEL_PATH, "rb") as f:

    model_data = pickle.load(f)

models = model_data["models"]
cities = model_data["cities"]
pollutants = model_data["pollutants"]


# =====================================================
# APPLICATION STARTUP
# =====================================================

@asynccontextmanager
async def lifespan(app: FastAPI):

    logger.info("Initializing database")

    # Prevent accidental startup with the old schema.

    from sqlalchemy import inspect

    inspector = inspect(engine)

    if inspector.has_table("predictions"):

        columns = {
            column["name"]
            for column in inspector.get_columns(
                "predictions"
            )
        }

        if "prediction_id" not in columns:

            raise RuntimeError(
                "Old database schema detected. "
                "Back up the database and run "
                "migrate_database.py before deployment."
            )

    # Create missing database tables.

    Base.metadata.create_all(bind=engine)

    db = SessionLocal()

    try:

        # Populate cities table.

        for city_name in sorted(set(cities.values())):

            existing = db.query(City).filter_by(
                city_name=city_name
            ).first()

            if existing is None:

                db.add(
                    City(city_name=city_name)
                )

        # Populate pollutants table.

        for pollutant_name in models.keys():

            existing = db.query(Pollutant).filter_by(
                pollutant_name=pollutant_name
            ).first()

            if existing is None:

                db.add(
                    Pollutant(
                        pollutant_name=pollutant_name
                    )
                )

        db.commit()

        logger.info(
            "Database initialized successfully"
        )

        logger.info(
            "Loaded %s machine learning models",
            len(models)
        )

    except Exception:

        db.rollback()

        logger.exception(
            "Database initialization failed"
        )

        raise

    finally:

        db.close()

    try:

        yield

    finally:

        engine.dispose()


# =====================================================
# FASTAPI APPLICATION
# =====================================================

app = FastAPI(
    title="Air Quality Prediction API",
    description=(
        "Machine learning based air quality prediction, "
        "pollution episode detection, risk analysis "
        "and normalized MySQL database storage."
    ),
    version="2.0.0",
    lifespan=lifespan
)


# =====================================================
# CORS CONFIGURATION
# =====================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)


# =====================================================
# REQUEST SCHEMA
# =====================================================

class PredictionRequest(BaseModel):

    city: str
    date: str
    pollutant: str


# =====================================================
# JSON SERIALIZATION
# =====================================================

def make_json_safe(value):

    if isinstance(value, np.generic):

        return make_json_safe(value.item())

    if isinstance(value, np.ndarray):

        return make_json_safe(value.tolist())

    if isinstance(value, dict):

        return {
            key: make_json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):

        return [
            make_json_safe(item)
            for item in value
        ]

    if isinstance(value, float):

        if not math.isfinite(value):

            raise ValueError(
                "Prediction contains an invalid numeric value"
            )

    return value


# =====================================================
# BASIC POLLUTANT PREDICTION
# =====================================================

def predict_selected(city, date, pollutant):

    pollutant = pollutant.strip().upper()

    if pollutant not in models:

        raise ValueError("Invalid pollutant")

    city = cities.get(
        city.strip().casefold()
    )

    if city is None:

        raise ValueError("City not found")

    day = pd.to_datetime(
        date,
        format="%d-%m-%Y",
        errors="raise"
    )

    if pd.isna(day):

        raise ValueError("Invalid prediction date")

    info = models[pollutant]

    lag_date = (
        day - pd.DateOffset(years=1)
    ).strftime("%Y-%m-%d")

    previous = info["history"].get(
        (city.casefold(), lag_date)
    )

    if previous is None:

        raise ValueError(
            "Previous year data unavailable"
        )

    if not math.isfinite(float(previous)):

        raise ValueError(
            "Previous year data is invalid"
        )

    row = pd.DataFrame(
        0.0,
        index=[0],
        columns=info["columns"]
    )

    row.at[0, "month"] = day.month

    row.at[0, "last_year"] = previous

    row.at[0, "city_" + city] = 1.0

    raw_prediction = float(
        info["model"].predict(row)[0]
    )

    if not math.isfinite(raw_prediction):

        raise ValueError(
            "Model returned an invalid prediction"
        )

    predicted = max(
        0.0,
        raw_prediction
    )

    result = {
        "city": city,
        "date": str(day.date()),
        "pollutant": pollutant,
        "predicted_amount": round(predicted, 2)
    }

    actual = info["history"].get(
        (
            city.casefold(),
            day.strftime("%Y-%m-%d")
        )
    )

    if actual is not None:

        actual = float(actual)

        if not math.isfinite(actual) or actual < 0:

            actual = None

    if actual is not None:

        difference = actual - predicted

        threshold = float(info["threshold"])

        if not math.isfinite(threshold) or threshold < 0:

            raise ValueError(
                "Invalid anomaly detection threshold"
            )

        result["episode_detection"] = {

            "status": "checked",

            "actual_amount": round(actual, 2),

            "difference": round(difference, 2),

            "possible_pollution_episode": bool(
                difference > threshold
            ),

            "anomaly_flag": bool(
                abs(difference) > threshold
            )
        }

    else:

        result["episode_detection"] = {

            "status": "not_checked",

            "possible_pollution_episode": None,

            "anomaly_flag": None
        }

    return result


# =====================================================
# ENHANCED PREDICTION
# =====================================================

def predict_enhanced(city, date, pollutant):

    result = predict_selected(
        city,
        date,
        pollutant
    )

    predicted = result["predicted_amount"]

    info = models[result["pollutant"]]


    # -------------------------------------------------
    # 1. POLLUTION RISK CLASSIFICATION
    # -------------------------------------------------

    history_values = [

        value

        for (name, day), value
        in info["history"].items()

        if name == result["city"].casefold()

        and day < "2026-01-01"

        and value is not None

        and math.isfinite(float(value))
    ]

    if history_values:

        historical = pd.Series(
            history_values,
            dtype=float
        )

        p75 = historical.quantile(0.75)

        p90 = historical.quantile(0.90)

        if predicted >= p90:

            risk = "High"

        elif predicted >= p75:

            risk = "Elevated"

        else:

            risk = "Typical"

    else:

        risk = "Unavailable"

    result["pollution_risk"] = risk


    # -------------------------------------------------
    # 2. POLLUTION TREND ANALYSIS
    # -------------------------------------------------

    previous_date = (

        pd.to_datetime(
            date,
            format="%d-%m-%Y"
        )

        - pd.Timedelta(days=1)

    ).strftime("%d-%m-%Y")

    try:

        previous = predict_selected(
            city,
            previous_date,
            pollutant
        )

        previous_amount = previous[
            "predicted_amount"
        ]

        change = round(
            predicted - previous_amount,
            2
        )

        tolerance = max(
            0.01,
            abs(previous_amount) * 0.05
        )

        if change > tolerance:

            trend = "Increasing"

        elif change < -tolerance:

            trend = "Decreasing"

        else:

            trend = "Stable"

    except ValueError:

        change = None

        trend = "Unavailable"

    result["pollution_trend"] = trend

    result["daily_change"] = change


    # -------------------------------------------------
    # 3. EXPLAINABLE ALERTS
    # -------------------------------------------------

    episode = result["episode_detection"]

    if episode["status"] == "checked":

        if episode["possible_pollution_episode"]:

            explanation = (
                "Possible pollution episode detected."
            )

        elif episode["anomaly_flag"]:

            explanation = (
                "Actual reading is unusually lower "
                "than predicted."
            )

        else:

            explanation = (
                "No significant anomaly detected."
            )

    else:

        explanation = (
            "Actual reading unavailable "
            "for anomaly checking."
        )

    result["explanation"] = explanation


    # -------------------------------------------------
    # 4. HIGH RISK FLAG
    # -------------------------------------------------

    if risk == "High":

        result["high_risk_flag"] = True

    elif risk in ["Typical", "Elevated"]:

        result["high_risk_flag"] = False

    else:

        result["high_risk_flag"] = None

    return make_json_safe(result)


# =====================================================
# ADMIN AUTHENTICATION
# =====================================================

def verify_admin(
    x_admin_key: str = Header(default="")
):

    expected = os.getenv("ADMIN_API_KEY")

    if not expected:

        raise HTTPException(
            status_code=503,
            detail="Admin key is not configured"
        )

    if not secrets.compare_digest(
        x_admin_key.encode(),
        expected.encode()
    ):

        raise HTTPException(
            status_code=403,
            detail="Invalid admin key"
        )


# =====================================================
# VALIDATE AND GENERATE PREDICTION
# =====================================================

def generate_result(request):

    try:

        return predict_enhanced(
            request.city,
            request.date,
            request.pollutant
        )

    except (ValueError, KeyError) as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        )


# =====================================================
# DATABASE RESPONSE SERIALIZATION
# =====================================================

def serialize_prediction(record):

    episode = record.episode

    episode_result = {

        "status": episode.status,

        "possible_pollution_episode":
            episode.possible_pollution_episode,

        "anomaly_flag": episode.anomaly_flag
    }

    if episode.status == "checked":

        episode_result["actual_amount"] = round(
            episode.actual_amount,
            2
        )

        episode_result["difference"] = round(
            episode.difference,
            2
        )

    return {

        "prediction_id": record.prediction_id,

        "city": record.city.city_name,

        "date": str(record.prediction_date),

        "pollutant": record.pollutant.pollutant_name,

        "predicted_amount": round(
            record.predicted_amount,
            2
        ),

        "pollution_risk":
            record.analysis.risk_level,

        "pollution_trend":
            record.analysis.pollution_trend,

        "daily_change": (

            round(record.analysis.daily_change, 2)

            if record.analysis.daily_change is not None

            else None
        ),

        "episode_detection": episode_result,

        "explanation": record.alert.explanation,

        "high_risk_flag":
            record.alert.high_risk_flag,

        "created_at": record.created_at,

        "updated_at": record.updated_at
    }


# =====================================================
# SAVE DATA INTO RELATED TABLES
# =====================================================

def apply_prediction(record, result, db):

    # Retrieve city from cities table.

    city = db.query(City).filter_by(
        city_name=result["city"]
    ).first()

    # Retrieve pollutant from pollutants table.

    pollutant = db.query(Pollutant).filter_by(
        pollutant_name=result["pollutant"]
    ).first()

    if city is None or pollutant is None:

        raise HTTPException(
            status_code=400,
            detail="Invalid city or pollutant"
        )


    # -------------------------------------------------
    # TABLE 3: PREDICTIONS
    # -------------------------------------------------

    record.city = city

    record.pollutant = pollutant

    record.prediction_date = date.fromisoformat(
        result["date"]
    )

    record.predicted_amount = result[
        "predicted_amount"
    ]


    # -------------------------------------------------
    # TABLE 4: POLLUTION ANALYSIS
    # -------------------------------------------------

    if record.analysis is None:

        record.analysis = PollutionAnalysis()

    record.analysis.risk_level = result[
        "pollution_risk"
    ]

    record.analysis.pollution_trend = result[
        "pollution_trend"
    ]

    record.analysis.daily_change = result.get(
        "daily_change"
    )


    # -------------------------------------------------
    # TABLE 5: EPISODE DETECTION
    # -------------------------------------------------

    if record.episode is None:

        record.episode = EpisodeDetection()

    episode = result["episode_detection"]

    record.episode.status = episode["status"]

    record.episode.actual_amount = episode.get(
        "actual_amount"
    )

    record.episode.difference = episode.get(
        "difference"
    )

    record.episode.possible_pollution_episode = (
        episode.get("possible_pollution_episode")
    )

    record.episode.anomaly_flag = episode.get(
        "anomaly_flag"
    )


    # -------------------------------------------------
    # TABLE 6: PREDICTION ALERTS
    # -------------------------------------------------

    if record.alert is None:

        record.alert = PredictionAlert()

    record.alert.explanation = result[
        "explanation"
    ]


# =====================================================
# DATABASE QUERY HELPER
# =====================================================

def prediction_query(db):

    return db.query(Prediction).options(

        joinedload(Prediction.city),

        joinedload(Prediction.pollutant),

        joinedload(Prediction.analysis),

        joinedload(Prediction.episode),

        joinedload(Prediction.alert)
    )


# =====================================================
# ENDPOINT 1: HOME
# =====================================================

@app.get("/")
def home():

    return {

        "message": "Air Quality API is running",

        "backend": "FastAPI",

        "database": "MySQL",

        "database_design": "Normalized relational schema",

        "pollutants": list(models.keys()),

        "total_models": len(models),

        "application_tables": 6,

        "crud_operations": [

            "Create",

            "Read",

            "Update",

            "Delete"
        ],

        "documentation": "/docs"
    }


# =====================================================
# ENDPOINT 2: HEALTH CHECK
# =====================================================

@app.get("/health")
def health(
    db: Session = Depends(get_db)
):

    try:

        db.execute(text("SELECT 1"))

        return {

            "status": "healthy",

            "api": "running",

            "models_loaded": len(models),

            "database": "connected",

            "database_type": engine.dialect.name
        }

    except SQLAlchemyError:

        raise HTTPException(
            status_code=503,
            detail="Database connection failed"
        )


# =====================================================
# ENDPOINT 3: GET SUPPORTED CITIES
# =====================================================

@app.get("/cities")
def get_cities():

    return {

        "cities": sorted(
            set(cities.values())
        )
    }


# =====================================================
# ENDPOINT 4: GET SUPPORTED POLLUTANTS
# =====================================================

@app.get("/pollutants")
def get_pollutants():

    return {

        "pollutants": list(models.keys())
    }


# =====================================================
# ENDPOINT 5: CREATE PREDICTION
# CRUD: CREATE
# =====================================================

@app.post("/predict")
def predict(

    request: PredictionRequest,

    db: Session = Depends(get_db)
):

    result = generate_result(request)

    try:

        record = Prediction()

        apply_prediction(
            record,
            result,
            db
        )

        db.add(record)

        db.flush()

        response = serialize_prediction(record)

        db.commit()

    except SQLAlchemyError:

        db.rollback()

        logger.exception(
            "Prediction storage failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Unable to save prediction"
        )

    return {

        **response,

        "database_status": "Saved successfully"
    }


# =====================================================
# ENDPOINT 6: GET ALL PREDICTIONS
# CRUD: READ
# =====================================================

@app.get("/history")
def get_history(
    db: Session = Depends(get_db)
):

    try:

        records = (

            prediction_query(db)

            .order_by(
                Prediction.prediction_id.desc()
            )

            .limit(100)

            .all()
        )

        return [

            serialize_prediction(record)

            for record in records
        ]

    except SQLAlchemyError:

        logger.exception(
            "Prediction retrieval failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve predictions"
        )


# =====================================================
# ENDPOINT 7: GET SINGLE PREDICTION
# CRUD: READ
# =====================================================

@app.get("/history/{prediction_id}")
def get_prediction(

    prediction_id: int,

    db: Session = Depends(get_db)
):

    record = (

        prediction_query(db)

        .filter(
            Prediction.prediction_id == prediction_id
        )

        .first()
    )

    if record is None:

        raise HTTPException(
            status_code=404,
            detail="Prediction not found"
        )

    return serialize_prediction(record)


# =====================================================
# ENDPOINT 8: UPDATE PREDICTION
# CRUD: UPDATE
# =====================================================

@app.put("/history/{prediction_id}")
def update_prediction(

    prediction_id: int,

    request: PredictionRequest,

    db: Session = Depends(get_db),

    admin: None = Depends(verify_admin)
):

    result = generate_result(request)

    try:

        record = (

            db.query(Prediction)

            .filter_by(
                prediction_id=prediction_id
            )

            .with_for_update()

            .first()
        )

        if record is None:

            raise HTTPException(
                status_code=404,
                detail="Prediction not found"
            )

        # Recalculate all prediction-related data.

        apply_prediction(
            record,
            result,
            db
        )

        record.updated_at = text(
            "CURRENT_TIMESTAMP"
        )

        db.flush()

        db.refresh(record)

        response = serialize_prediction(record)

        db.commit()

    except SQLAlchemyError:

        db.rollback()

        logger.exception(
            "Prediction update failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Unable to update prediction"
        )

    return {

        **response,

        "database_status": "Updated successfully"
    }


# =====================================================
# ENDPOINT 9: DELETE PREDICTION
# CRUD: DELETE
# =====================================================

@app.delete("/history/{prediction_id}")
def delete_prediction(

    prediction_id: int,

    db: Session = Depends(get_db),

    admin: None = Depends(verify_admin)
):

    try:

        record = (

            db.query(Prediction)

            .filter_by(
                prediction_id=prediction_id
            )

            .with_for_update()

            .first()
        )

        if record is None:

            raise HTTPException(
                status_code=404,
                detail="Prediction not found"
            )

        # Related child records are deleted
        # through cascading foreign keys.

        db.delete(record)

        db.commit()

    except SQLAlchemyError:

        db.rollback()

        logger.exception(
            "Prediction deletion failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Unable to delete prediction"
        )

    return {

        "prediction_id": prediction_id,

        "database_status": "Deleted successfully"
    }


# =====================================================
# ENDPOINT 10: DATABASE STATISTICS
# =====================================================

@app.get("/statistics")
def get_statistics(
    db: Session = Depends(get_db)
):

    try:

        result = db.execute(text("""

            SELECT

                (SELECT COUNT(*) FROM cities)
                    AS total_cities,

                (SELECT COUNT(*) FROM pollutants)
                    AS total_pollutants,

                (SELECT COUNT(*) FROM predictions)
                    AS total_predictions,

                (SELECT COUNT(*) FROM pollution_analysis)
                    AS analysis_records,

                (SELECT COUNT(*) FROM episode_detection)
                    AS episode_records,

                (SELECT COUNT(*) FROM prediction_alerts)
                    AS alert_records,

                (SELECT COUNT(*)
                 FROM predictions p

                 LEFT JOIN pollution_analysis a
                    ON p.prediction_id = a.prediction_id

                 LEFT JOIN episode_detection e
                    ON p.prediction_id = e.prediction_id

                 LEFT JOIN prediction_alerts al
                    ON p.prediction_id = al.prediction_id

                 WHERE a.prediction_id IS NULL
                    OR e.prediction_id IS NULL
                    OR al.prediction_id IS NULL
                ) AS incomplete_predictions

        """)).mappings().one()

        statistics = dict(result)

        statistics["data_consistency"] = (

            "Consistent"

            if (

                statistics["total_predictions"]

                == statistics["analysis_records"]

                == statistics["episode_records"]

                == statistics["alert_records"]

                and statistics["incomplete_predictions"] == 0
            )

            else "Inconsistent"
        )

        return statistics

    except SQLAlchemyError:

        logger.exception(
            "Database statistics failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve database statistics"
        )


# =====================================================
# END OF MAIN.PY
# =====================================================
