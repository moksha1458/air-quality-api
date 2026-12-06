import pickle
import pandas as pd
from pathlib import Path

MODEL_PATH = (
    Path(__file__).resolve().parent
    / "air_quality_models.pkl"
)

with open(MODEL_PATH, "rb") as file:
    model_data = pickle.load(file)

models = model_data["models"]
cities = model_data["cities"]
POLLUTANTS = model_data["pollutants"]


def predict_selected(city, date, pollutant):

    pollutant = pollutant.strip().upper()

    if pollutant not in models:
        raise ValueError(
            "Choose PM2.5, PM10, NO2, SO2, O3 or CO"
        )

    city = cities.get(city.strip().casefold())

    if city is None:
        raise ValueError("Unknown city")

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
            "No previous-year reading for this pollutant"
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

    # Automatically check actual readings on historical dates
    actual = info["history"].get(
        (city.casefold(), day.strftime("%Y-%m-%d"))
    )

   
    # Pollution episode and anomaly flags
    if actual is not None:
        difference = actual - predicted
        threshold = info["threshold"]

        # True when actual pollution is unusually high
        episode_flag = difference > threshold

        # True when actual differs significantly in either direction
        anomaly_flag = abs(difference) > threshold

        result["episode_detection"] = {
            "status": "checked",
            "actual_amount": round(actual, 2),
            "difference": round(difference, 2),
            "threshold": round(threshold, 2),
            "possible_pollution_episode": bool(episode_flag),
            "anomaly_flag": bool(anomaly_flag)
        }

    else:
        result["episode_detection"] = {
            "status": "not_checked",
            "possible_pollution_episode": None,
            "anomaly_flag": None,
            "reason": "Actual measurement unavailable"
        }

    return result




# EXTRA FEATURES: Risk, Trend and Explainable Alerts
# Works for all 6 pollutants

def predict_enhanced(city, date, pollutant):

    # Get selected pollutant prediction
    result = predict_selected(city, date, pollutant)

    predicted = result["predicted_amount"]
    selected = result["pollutant"]
    info = models[selected]

    # FEATURE 1: Pollution Risk
    # Compare with selected pollutant's historical values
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
            result["pollution_risk"] = "High"
        elif predicted >= p75:
            result["pollution_risk"] = "Elevated"
        else:
            result["pollution_risk"] = "Typical"
    else:
        result["pollution_risk"] = "Unavailable"

    # FEATURE 2: Pollution Trend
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

        # 5% tolerance works across different pollutants
        tolerance = max(0.01, abs(previous_amount) * 0.05)

        if change > tolerance:
            trend = "Increasing"
        elif change < -tolerance:
            trend = "Decreasing"
        else:
            trend = "Stable"

        result["pollution_trend"] = trend
        result["daily_change"] = change

    except ValueError:
        result["pollution_trend"] = "Unavailable"
        result["daily_change"] = None

    # FEATURE 3: Explainable Alerts
    episode = result["episode_detection"]

    if episode["status"] == "checked":

        if episode["possible_pollution_episode"]:
            explanation = (
                f"Possible {selected} pollution episode. "
                f"Actual reading exceeds prediction by "
                f"{episode['difference']:.2f}."
            )

        elif episode["difference"] < -episode["threshold"]:
            explanation = (
                f"Actual {selected} reading is unusually "
                "lower than predicted."
            )

        else:
            explanation = (
                f"No significant {selected} prediction "
                "anomaly detected."
            )

    else:
        explanation = (
            f"Forecast risk estimated for {selected}. "
            "Actual reading unavailable for anomaly detection."
        )

   
    result["explanation"] = explanation

    # FEATURE 4: High Pollution Risk Flag
    if result["pollution_risk"] == "High":
        result["high_risk_flag"] = True

    elif result["pollution_risk"] in ["Typical", "Elevated"]:
        result["high_risk_flag"] = False

    else:
        result["high_risk_flag"] = None

    return result



# BULK SNAPSHOT: every city x every pollutant for a window of days.
# Used by the dashboard so the whole map / rankings / charts run on model output.
# Read-only: nothing is saved to MySQL here.

from functools import lru_cache
import numpy as np


@lru_cache(maxsize=32)
def _snapshot_cached(center_iso, before, after):

    center = pd.Timestamp(center_iso)
    days = [
        center + pd.Timedelta(days=offset)
        for offset in range(-before, after + 1)
    ]

    result = {
        "center_date": str(center.date()),
        "dates": [str(day.date()) for day in days],
        "pollutants": list(models.keys()),
        "cities": {name: {} for name in cities.values()}
    }

    for pollutant, info in models.items():

        columns = info["columns"]
        column_index = {name: i for i, name in enumerate(columns)}

        values = {
            name: [None] * len(days)
            for name in cities.values()
        }

        rows = []
        targets = []

        for day_pos, day in enumerate(days):

            lag_date = (
                day - pd.DateOffset(years=1)
            ).strftime("%Y-%m-%d")

            for key, name in cities.items():

                previous = info["history"].get((key, lag_date))

                if previous is None:
                    continue

                row = np.zeros(len(columns))
                row[column_index["month"]] = day.month
                row[column_index["last_year"]] = previous
                row[column_index["city_" + name]] = 1.0

                rows.append(row)
                targets.append((name, day_pos))

        if rows:
            frame = pd.DataFrame(np.vstack(rows), columns=columns)
            predicted = info["model"].predict(frame)

            for (name, day_pos), value in zip(targets, predicted):
                values[name][day_pos] = round(max(0.0, float(value)), 2)

        for name in values:
            result["cities"][name][pollutant] = values[name]

    return result


def predict_snapshot(date, before=7, after=7):

    center = pd.to_datetime(date, format="%d-%m-%Y")

    return _snapshot_cached(
        center.strftime("%Y-%m-%d"),
        int(before),
        int(after)
    )
