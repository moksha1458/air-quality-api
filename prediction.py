"""Existing PranaSense model with extended, recursive annual forecasting.

Only load the original trusted air_quality_models.pkl. No retraining or DB
changes. Estimated lag inputs are never stored as actual observations.
"""
import math
import os
import pickle
from collections import defaultdict
from datetime import date as Date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

FORECAST_VERSION = "3.0.0-forecast"

MODEL_PATH = Path(__file__).resolve().parent / "air_quality_models.pkl"
with MODEL_PATH.open("rb") as file:
    model_data = pickle.load(file)

models = model_data["models"]
cities = model_data["cities"]
POLLUTANTS = model_data["pollutants"]

# Computational limit, NOT a scientifically validated forecast horizon.
# Set in the backend environment, then restart to change it.
MAX_FORECAST_YEARS = int(os.getenv("MAX_FORECAST_YEARS", "50"))
if not 1 <= MAX_FORECAST_YEARS <= 200:
    raise ValueError("MAX_FORECAST_YEARS must be between 1 and 200")
# Optional seasonal fallback: median of observed values for the lag month.
ALLOW_MONTHLY_LAG = os.getenv("ALLOW_MONTHLY_LAG", "true").lower() == "true"
# Opt-in only: earlier dates with no preceding observation can receive a
# seasonal scenario estimated from the available history, NOT a past reading.
ALLOW_RETROSPECTIVE_ESTIMATES = os.getenv(
    "ALLOW_RETROSPECTIVE_ESTIMATES", "false"
).lower() == "true"


def _parse_date(value):
    for fmt in ("%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except (TypeError, ValueError):
            pass
    raise ValueError("Use DD-MM-YYYY or YYYY-MM-DD")


def _year_before(day):
    try:
        return day.replace(year=day.year - 1)
    except ValueError:
        if day.year <= 1:
            raise ValueError("No earlier calendar year available") from None
        # Match the original pandas DateOffset behaviour for leap days.
        return day.replace(year=day.year - 1, day=28)


def _finite(value):
    if value is None:
        return None
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (ValueError, TypeError):
        return None


@lru_cache(maxsize=None)
def _history_index(pollutant):
    """Index actual observations only. The loaded history is read-only."""
    monthly = defaultdict(list)
    by_city = defaultdict(list)
    earliest = {}
    for (city_key, iso), raw in models[pollutant]["history"].items():
        value = _finite(raw)
        if value is None or value < 0:
            continue
        day = Date.fromisoformat(iso)
        monthly[(city_key, day.year, day.month)].append(value)
        by_city[city_key].append((day, value))
        earliest[city_key] = min(day.year, earliest.get(city_key, day.year))
    medians = {key: float(np.median(values)) for key, values in monthly.items()}
    return medians, by_city, earliest


@lru_cache(maxsize=None)
def _seasonal_index(pollutant):
    """Median of actual same-month observations, used only in opt-in scenarios."""
    _, history, _ = _history_index(pollutant)
    medians = {}
    coverage = {}
    for key, observations in history.items():
        monthly = defaultdict(list)
        for day, value in observations:
            monthly[day.month].append(value)
        for month, values in monthly.items():
            medians[(key, month)] = float(np.median(values))
        coverage[key] = (min(d for d, _ in observations),
                         max(d for d, _ in observations), len(observations))
    return medians, coverage


def forecast_coverage(city, pollutant):
    pollutant = pollutant.strip().upper()
    if pollutant not in models:
        raise ValueError("Choose a supported pollutant: " + ", ".join(models))
    city = cities.get(city.strip().casefold())
    if city is None:
        raise ValueError("Unknown city")
    seasonal, coverage = _seasonal_index(pollutant)
    key = city.casefold()
    if key not in coverage:
        raise ValueError(f"No historical observations for {city}, {pollutant}")
    first, last, count = coverage[key]
    return {
        "city": city, "pollutant": pollutant,
        "first_observation": first.isoformat(), "last_observation": last.isoformat(),
        "observation_count": count,
        "months_with_observations": [m for m in range(1, 13) if (key, m) in seasonal],
        "max_forecast_years": MAX_FORECAST_YEARS,
        "allow_monthly_lag": ALLOW_MONTHLY_LAG,
        "allow_retrospective_estimates": ALLOW_RETROSPECTIVE_ESTIMATES,
        "forecast_version": FORECAST_VERSION,
        "note": "The step limit is computational, not a validated accuracy horizon. Exact availability depends on the requested date and observation anchors."
    }


def _forecast_plan(pollutant, city, target):
    """Find a genuine observation anchor, then build forward model steps."""
    info = models[pollutant]
    medians, _, earliest = _history_index(pollutant)
    key = city.casefold()
    first_year = earliest.get(key)
    if first_year is None:
        raise ValueError(f"No historical observations for {city}, {pollutant}")
    if "city_" + city not in info["columns"]:
        raise ValueError(f"No model feature for {city}, {pollutant}")
    cursor = target
    steps = []
    for _ in range(MAX_FORECAST_YEARS):
        if cursor.year <= first_year:
            break
        lag = _year_before(cursor)
        steps.append(cursor)
        previous = _finite(info["history"].get((key, lag.isoformat())))
        source = "actual_previous_year"
        if previous is not None and previous < 0:
            previous = None
        if previous is None and ALLOW_MONTHLY_LAG:
            previous = medians.get((key, lag.year, lag.month))
            source = "historical_monthly_median"
        if previous is not None:
            return {
                "city": city,
                "steps": tuple(reversed(steps)),
                "seed": previous,
                "seed_source": source,
                "anchor_date": lag.isoformat() if source == "actual_previous_year" else None,
                "anchor_month": lag.strftime("%Y-%m"),
                "reference_start": None,
                "reference_end": None,
            }
        cursor = lag
    # Never bypass the annual step limit for future forecasts. Retrospective
    # scenarios are only for targets before a preceding-year anchor could exist.
    seasonal, coverage = _seasonal_index(pollutant)
    first, last, _ = coverage[key]
    if (ALLOW_RETROSPECTIVE_ESTIMATES and target.year > 1
            and _year_before(target) < first):
        seed = seasonal.get((key, target.month))
        if seed is not None:
            return {
                "city": city, "steps": (target,), "seed": seed,
                "seed_source": "seasonal_reference_later_data",
                "anchor_date": None, "anchor_month": None,
                "reference_start": first.isoformat(),
                "reference_end": last.isoformat(),
            }
    raise ValueError(
        f"No usable earlier observation for {city}, {pollutant}, "
        f"{target.isoformat()} within {MAX_FORECAST_YEARS} annual model steps. "
        "See /forecast/coverage. Earlier dates require historical data or an opt-in retrospective scenario."
    )


def _forecast_many(pollutant, targets):
    """Batch each annual step to keep dashboard snapshots efficient.

    Return target -> result metadata and target -> unavailable reason.
    The same inference routine powers both single predictions and snapshots.
    """
    info = models[pollutant]
    columns = list(info["columns"])
    index = {name: i for i, name in enumerate(columns)}
    plans, errors = {}, {}
    for target in dict.fromkeys(targets):
        city, day = target
        try:
            plans[target] = _forecast_plan(pollutant, city, day)
        except ValueError as exc:
            errors[target] = str(exc)
    current = {target: plan["seed"] for target, plan in plans.items()}
    for step in range(max((len(p["steps"]) for p in plans.values()), default=0)):
        active = [target for target, plan in plans.items()
                  if target not in errors and step < len(plan["steps"])]
        if not active:
            continue
        matrix = np.zeros((len(active), len(columns)), dtype=float)
        for i, target in enumerate(active):
            plan = plans[target]
            day = plan["steps"][step]
            matrix[i, index["month"]] = day.month
            matrix[i, index["last_year"]] = current[target]
            matrix[i, index["city_" + plan["city"]]] = 1.0
        output = info["model"].predict(pd.DataFrame(matrix, columns=columns))
        if len(output) != len(active):
            raise RuntimeError("Unexpected model output length")
        for target, raw in zip(active, output):
            value = _finite(raw)
            if value is None:
                errors[target] = "Model returned a non-finite prediction"
            else:
                # Keep full precision for recursive inputs; round only for display.
                current[target] = max(0.0, value)
    results = {}
    for target, plan in plans.items():
        if target in errors:
            continue
        steps = len(plan["steps"])
        results[target] = {
            "predicted_amount": round(current[target], 2),
            "forecast_method": ("retrospective_scenario" if plan["seed_source"] == "seasonal_reference_later_data"
                                else "recursive" if steps > 1 else "direct"),
            "forecast_steps": steps,
            "lag_source": plan["seed_source"],
            "anchor_date": plan["anchor_date"],
            "anchor_month": plan["anchor_month"],
            "reference_start": plan["reference_start"],
            "reference_end": plan["reference_end"],
            "forecast_version": FORECAST_VERSION,
        }
    return results, errors


@lru_cache(maxsize=4096)
def _forecast_one(pollutant, city, day):
    target = (city, day)
    results, errors = _forecast_many(pollutant, [target])
    if target in errors:
        raise ValueError(errors[target])
    return results[target]


def predict_selected(city, date, pollutant):
    pollutant = pollutant.strip().upper()
    if pollutant not in models:
        raise ValueError("Choose a supported pollutant: " + ", ".join(models))
    city = cities.get(city.strip().casefold())
    if city is None:
        raise ValueError("Unknown city")
    day = _parse_date(date)
    forecast = _forecast_one(pollutant, city, day)
    result = {"city": city, "date": day.isoformat(), "pollutant": pollutant,
              **forecast}
    info = models[pollutant]
    actual = _finite(info["history"].get((city.casefold(), day.isoformat())))
    threshold = _finite(info["threshold"])
    if (actual is not None and actual >= 0 and threshold is not None and threshold >= 0
            and result["forecast_method"] != "retrospective_scenario"):
        difference = actual - result["predicted_amount"]
        result["episode_detection"] = {
            "status": "checked", "actual_amount": round(actual, 2),
            "difference": round(difference, 2), "threshold": round(threshold, 2),
            "possible_pollution_episode": difference > threshold,
            "anomaly_flag": abs(difference) > threshold,
        }
    else:
        result["episode_detection"] = {
            "status": "not_checked", "possible_pollution_episode": None,
            "anomaly_flag": None,
            "reason": ("Retrospective scenario uses later reference data; anomaly not assessed"
                       if result["forecast_method"] == "retrospective_scenario"
                       else "Actual measurement or anomaly threshold unavailable"),
        }
    return result


def predict_enhanced(city, date, pollutant):
    result = predict_selected(city, date, pollutant)
    predicted = result["predicted_amount"]
    selected = result["pollutant"]
    day = _parse_date(date)
    _, history, _ = _history_index(selected)
    # Retain the original pre-2026 risk reference, excluding target/future dates.
    cutoff = min(day, Date(2026, 1, 1))
    historical = [v for d, v in history.get(result["city"].casefold(), []) if d < cutoff]
    if historical and result["forecast_method"] != "retrospective_scenario":
        p75, p90 = np.quantile(historical, [0.75, 0.90])
        risk = "High" if predicted >= p90 else "Elevated" if predicted >= p75 else "Typical"
    else:
        risk = "Unavailable"
    result["pollution_risk"] = risk
    result["high_risk_flag"] = None if risk == "Unavailable" else risk == "High"
    try:
        if result["forecast_method"] == "retrospective_scenario":
            raise ValueError("Daily trend not assessed for retrospective scenarios")
        previous_day = day - timedelta(days=1)
        prior = predict_selected(city, previous_day.isoformat(), pollutant)
        if prior["forecast_method"] == "retrospective_scenario":
            raise ValueError("Daily trend not comparable with a retrospective scenario")
        previous = prior["predicted_amount"]
        change = round(predicted - previous, 2)
        tolerance = max(0.01, abs(previous) * 0.05)
        result["pollution_trend"] = "Increasing" if change > tolerance else "Decreasing" if change < -tolerance else "Stable"
        result["daily_change"] = change
    except (ValueError, OverflowError):
        result["pollution_trend"] = "Unavailable"
        result["daily_change"] = None

    episode = result["episode_detection"]
    if episode["status"] == "checked":
        if episode["possible_pollution_episode"]:
            explanation = f"Possible {selected} pollution episode. Actual reading exceeds prediction by {episode['difference']:.2f}."
        elif episode["anomaly_flag"]:
            explanation = f"Actual {selected} reading is unusually lower than predicted."
        else:
            explanation = f"No significant {selected} prediction anomaly detected."
    else:
        explanation = f"Forecast risk estimated for {selected}. Actual reading unavailable for anomaly detection."
    # main.py persists this explanation without changing the existing MySQL schema.
    if result["forecast_method"] == "retrospective_scenario":
        result["explanation"] = (
            f"Retrospective seasonal scenario for {selected}; model input is the same-month median "
            f"from reference observations {result['reference_start']} to {result['reference_end']}. "
            "Uses later data; not an actual historical reading or validated backcast. "
            "Risk, daily trend and anomaly not assessed."
        )
        return result
    source = "observed daily lag" if result["lag_source"] == "actual_previous_year" else "observed monthly median (estimated lag)"
    anchor = result["anchor_date"] or result["anchor_month"]
    explanation += f" Model steps: {result['forecast_steps']}; anchor: {anchor}, {source}."
    if result["forecast_steps"] > 1 or result["lag_source"] != "actual_previous_year":
        explanation += " Extended estimate; accuracy not validated for this method/horizon. The model has no year feature; values may stabilize or repeat."
    result["explanation"] = explanation
    return result


@lru_cache(maxsize=32)
def _snapshot_cached(center_iso, before, after):
    center = Date.fromisoformat(center_iso)
    days = [center + timedelta(days=offset) for offset in range(-before, after + 1)]
    names = list(dict.fromkeys(cities.values()))
    result = {"center_date": center_iso, "forecast_version": FORECAST_VERSION, "dates": [d.isoformat() for d in days],
              "pollutants": list(models), "cities": {name: {} for name in names},
              "forecast_metadata": {name: {} for name in names}}
    targets = [(name, day) for name in names for day in days]
    for pollutant in models:
        forecasts, errors = _forecast_many(pollutant, targets)
        for name in names:
            result["cities"][name][pollutant] = [forecasts.get((name, day), {}).get("predicted_amount") for day in days]
            result["forecast_metadata"][name][pollutant] = [
                {k: v for k, v in forecasts[(name, day)].items() if k != "predicted_amount"}
                if (name, day) in forecasts else {"unavailable_reason": errors[(name, day)]}
                for day in days
            ]
    return result


def predict_snapshot(date, before=7, after=7):
    center = _parse_date(date)
    before, after = int(before), int(after)
    if not 0 <= before <= 30 or not 0 <= after <= 30:
        raise ValueError("Snapshot before/after must be between 0 and 30")
    try:
        return _snapshot_cached(center.isoformat(), before, after)
    except OverflowError as exc:
        raise ValueError("Snapshot window extends beyond valid calendar dates") from exc
