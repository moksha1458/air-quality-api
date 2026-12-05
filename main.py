
# BLOCK 1: Import libraries

import pickle
import pandas as pd
import numpy as np
import logging

from datetime import date
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel

from sqlalchemy.orm import Session
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from database import Base, engine, get_db
from models import Prediction

logger = logging.getLogger(__name__)


# BLOCK 2: Initialize MySQL

@asynccontextmanager
async def lifespan(app: FastAPI):

    Base.metadata.create_all(bind=engine)

    yield

    engine.dispose()


# BLOCK 3: Initialize FastAPI

app = FastAPI(
    title="Air Quality Prediction API",
    description="Six pollutant prediction system with MySQL storage",
    version="2.0",
    lifespan=lifespan
)


# BLOCK 4: CORS configuration

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)


# BLOCK 5: Load existing ML models

with open("air_quality_models.pkl", "rb") as f:
    model_data = pickle.load(f)

models = model_data["models"]
cities = model_data["cities"]
pollutants = model_data["pollutants"]


# BLOCK 6: Prediction input format

class PredictionRequest(BaseModel):

    city: str
    date: str
    pollutant: str


# BLOCK 7: Original prediction logic

def predict_selected(city, date, pollutant):

    pollutant = pollutant.strip().upper()

    if pollutant not in models:
        raise ValueError("Invalid pollutant")

    city = cities.get(city.strip().casefold())

    if city is None:
        raise ValueError("City not found")

    day = pd.to_datetime(date, format="%d-%m-%Y")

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

    row = pd.DataFrame(
        0.0,
        index=[0],
        columns=info["columns"]
    )

    row.at[0, "month"] = day.month
    row.at[0, "last_year"] = previous
    row.at[0, "city_" + city] = 1.0

    predicted = max(
        0.0,
        float(info["model"].predict(row)[0])
    )

    result = {
        "city": city,
        "date": str(day.date()),
        "pollutant": pollutant,
        "predicted_amount": round(predicted, 2)
    }

    actual = info["history"].get(
        (city.casefold(), day.strftime("%Y-%m-%d"))
    )

    if actual is not None:

        difference = actual - predicted
        threshold = info["threshold"]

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


# BLOCK 8: Enhanced prediction logic

def predict_enhanced(city, date, pollutant):

    result = predict_selected(city, date, pollutant)

    predicted = result["predicted_amount"]
    info = models[result["pollutant"]]

    # Pollution risk classification

    history_values = [
        value
        for (name, day), value in info["history"].items()
        if name == result["city"].casefold()
        and day < "2026-01-01"
    ]

    if history_values:

        historical = pd.Series(history_values)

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

    # Pollution trend

    previous_date = (
        pd.to_datetime(date, format="%d-%m-%Y")
        - pd.Timedelta(days=1)
    ).strftime("%d-%m-%Y")

    try:

        previous = predict_selected(
            city, previous_date, pollutant
        )

        previous_amount = previous["predicted_amount"]

        change = round(
            predicted - previous_amount, 2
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

    # Explainable alerts

    episode = result["episode_detection"]

    if episode["status"] == "checked":

        if episode["possible_pollution_episode"]:

            explanation = (
                "Possible pollution episode detected."
            )

        elif episode["difference"] < -info["threshold"]:

            explanation = (
                "Actual reading is unusually lower than predicted."
            )

        else:

            explanation = (
                "No significant anomaly detected."
            )

    else:

        explanation = (
            "Actual reading unavailable for anomaly checking."
        )

    result["explanation"] = explanation

    # High-risk flag

    if risk == "High":
        result["high_risk_flag"] = True

    elif risk in ["Typical", "Elevated"]:
        result["high_risk_flag"] = False

    else:
        result["high_risk_flag"] = None

    return result


# BLOCK 9: Convert NumPy values into JSON-compatible values

def make_json_safe(value):

    if isinstance(value, np.generic):
        return make_json_safe(value.item())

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

    if isinstance(value, float) and not np.isfinite(value):
        return None

    return value


# BLOCK 10: Home endpoint

@app.get("/")
def home():

    return {
        "message": "Air Quality API is running",
        "pollutants": list(models.keys()),
        "total_models": len(models),
        "database": "MySQL"
    }


# BLOCK 11: Check database connection

@app.get("/health")
def health(db: Session = Depends(get_db)):

    try:

        db.execute(text("SELECT 1"))

        return {
            "status": "healthy",
            "models_loaded": len(models),
            "database": "connected",
            "database_type": engine.dialect.name
        }

    except SQLAlchemyError:

        logger.exception("Database connection failed")

        raise HTTPException(
            status_code=503,
            detail="Database connection failed"
        )


# BLOCK 12: Available cities

@app.get("/cities")
def get_cities():

    return {
        "cities": sorted(set(cities.values()))
    }


# BLOCK 13: Available pollutants

@app.get("/pollutants")
def get_pollutants():

    return {
        "pollutants": list(models.keys())
    }


# BLOCK 14: Generate and save predictions

@app.post("/predict")
def predict(
    request: PredictionRequest,
    db: Session = Depends(get_db)
):

    try:

        result = predict_enhanced(
            request.city,
            request.date,
            request.pollutant
        )

        result = jsonable_encoder(
            make_json_safe(result)
        )

        prediction_date = date.fromisoformat(
            result["date"]
        )

    except (ValueError, KeyError) as e:

        raise HTTPException(
            status_code=400,
            detail=str(e)
        )

    # Prepare MySQL database record

    record = Prediction(
        city=result["city"],
        date=prediction_date,
        pollutant=result["pollutant"],
        predicted_amount=result["predicted_amount"],
        pollution_risk=result.get("pollution_risk"),
        pollution_trend=result.get("pollution_trend"),
        result=result
    )

    # Save prediction into MySQL

    try:

        db.add(record)
        db.flush()

        prediction_id = record.id

        db.commit()

    except SQLAlchemyError:

        db.rollback()

        logger.exception("Unable to save prediction")

        raise HTTPException(
            status_code=503,
            detail="Unable to save prediction to MySQL"
        )

    return {
        **result,
        "prediction_id": prediction_id,
        "database_status": "Saved successfully"
    }


# BLOCK 15: Retrieve saved predictions

@app.get("/history")
def get_history(db: Session = Depends(get_db)):

    records = (
        db.query(Prediction)
        .order_by(Prediction.id.desc())
        .limit(100)
        .all()
    )

    return [
        {
            **record.result,
            "prediction_id": record.id,
            "created_at": record.created_at
        }
        for record in records
    ]


# BLOCK 16: Retrieve prediction by ID

@app.get("/history/{prediction_id}")
def get_prediction(
    prediction_id: int,
    db: Session = Depends(get_db)
):

    record = (
        db.query(Prediction)
        .filter(Prediction.id == prediction_id)
        .first()
    )

    if record is None:

        raise HTTPException(
            status_code=404,
            detail="Prediction not found"
        )

    return {
        **record.result,
        "prediction_id": record.id,
        "created_at": record.created_at
    }
