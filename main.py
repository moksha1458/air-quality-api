
import pickle
import pandas as pd

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(
    title="Air Quality Prediction API",
    description="Six pollutant prediction system"
)

# Allow requests during initial development.
# We will restrict this to your frontend URL later.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)

# Load all six models once when the server starts
with open("air_quality_models.pkl", "rb") as f:
    model_data = pickle.load(f)

models = model_data["models"]
cities = model_data["cities"]
pollutants = model_data["pollutants"]


class PredictionRequest(BaseModel):
    city: str
    date: str
    pollutant: str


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


def predict_enhanced(city, date, pollutant):

    result = predict_selected(city, date, pollutant)

    predicted = result["predicted_amount"]
    info = models[result["pollutant"]]

    # 1. Pollution risk classification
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

    # 2. Pollution trend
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

    # 3. Explainable alerts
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

    # 4. High-risk flag
    if risk == "High":
        result["high_risk_flag"] = True
    elif risk in ["Typical", "Elevated"]:
        result["high_risk_flag"] = False
    else:
        result["high_risk_flag"] = None

    return result


@app.get("/")
def home():

    return {
        "message": "Air Quality API is running",
        "pollutants": list(models.keys()),
        "total_models": len(models)
    }


@app.get("/health")
def health():

    return {
        "status": "healthy",
        "models_loaded": len(models)
    }


@app.post("/predict")
def predict(request: PredictionRequest):

    try:

        return predict_enhanced(
            request.city,
            request.date,
            request.pollutant
        )

    except (ValueError, KeyError) as e:

        raise HTTPException(
            status_code=400,
            detail=str(e)
        )
