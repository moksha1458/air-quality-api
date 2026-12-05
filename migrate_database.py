
import json
import math

from datetime import date

from sqlalchemy import inspect, text

from database import Base, engine, SessionLocal

from models import (
    City,
    Pollutant,
    Prediction,
    PollutionAnalysis,
    EpisodeDetection,
    PredictionAlert
)


# =====================================================
# VALIDATE NUMERIC VALUES
# =====================================================

def validate_number(value, field, nullable=False):

    if value is None and nullable:
        return None

    if isinstance(value, bool):
        raise ValueError(f"Invalid value for {field}")

    number = float(value)

    if not math.isfinite(number):
        raise ValueError(f"Invalid value for {field}")

    return number


# =====================================================
# VALIDATE EXISTING RECORDS
# =====================================================

def validate_records(records):

    validated = []

    for old in records:

        result = old["result"]

        if isinstance(result, (str, bytes)):
            result = json.loads(result)

        if not isinstance(result, dict):
            raise ValueError("Invalid JSON result")

        episode = result["episode_detection"]

        city = result["city"].strip()
        pollutant = result["pollutant"].strip()

        prediction_date = date.fromisoformat(
            result["date"]
        )

        amount = validate_number(
            result["predicted_amount"],
            "predicted_amount"
        )

        risk = result["pollution_risk"]
        trend = result["pollution_trend"]

        daily_change = validate_number(
            result.get("daily_change"),
            "daily_change",
            nullable=True
        )

        explanation = result["explanation"]

        status = episode["status"]

        actual_amount = validate_number(
            episode.get("actual_amount"),
            "actual_amount",
            nullable=True
        )

        difference = validate_number(
            episode.get("difference"),
            "difference",
            nullable=True
        )

        episode_flag = episode.get(
            "possible_pollution_episode"
        )

        anomaly_flag = episode.get("anomaly_flag")

        if not city or len(city) > 100:
            raise ValueError("Invalid city")

        if not pollutant or len(pollutant) > 20:
            raise ValueError("Invalid pollutant")

        if amount < 0:
            raise ValueError("Negative predicted amount")

        if city != old["city"]:
            raise ValueError("City mismatch")

        if pollutant != old["pollutant"]:
            raise ValueError("Pollutant mismatch")

        if prediction_date != old["date"]:
            raise ValueError("Date mismatch")

        if not math.isclose(
            amount,
            float(old["predicted_amount"]),
            rel_tol=0.00001,
            abs_tol=0.00001
        ):
            raise ValueError("Prediction amount mismatch")

        if risk != old["pollution_risk"]:
            raise ValueError("Risk mismatch")

        if trend != old["pollution_trend"]:
            raise ValueError("Trend mismatch")

        if old["created_at"] is None:
            raise ValueError("Missing creation timestamp")

        if risk not in (
            "Typical",
            "Elevated",
            "High",
            "Unavailable"
        ):
            raise ValueError("Invalid risk level")

        if trend not in (
            "Increasing",
            "Decreasing",
            "Stable",
            "Unavailable"
        ):
            raise ValueError("Invalid pollution trend")

        if trend == "Unavailable":

            if daily_change is not None:
                raise ValueError("Invalid daily change")

        elif daily_change is None:

            raise ValueError("Missing daily change")

        if status not in ("checked", "not_checked"):
            raise ValueError("Invalid episode status")

        if actual_amount is not None:

            if actual_amount < 0:
                raise ValueError("Negative actual amount")

        if status == "checked":

            if actual_amount is None or difference is None:
                raise ValueError("Incomplete episode data")

            if not isinstance(episode_flag, bool):
                raise ValueError("Invalid episode flag")

            if not isinstance(anomaly_flag, bool):
                raise ValueError("Invalid anomaly flag")

            if episode_flag and not anomaly_flag:
                raise ValueError("Inconsistent episode flags")

        else:

            if any(
                value is not None
                for value in (
                    actual_amount,
                    difference,
                    episode_flag,
                    anomaly_flag
                )
            ):
                raise ValueError("Unexpected episode data")

        if not isinstance(explanation, str):
            raise ValueError("Invalid explanation")

        if not explanation.strip():
            raise ValueError("Empty explanation")

        validated.append({

            "prediction_id": old["id"],

            "city": city,

            "pollutant": pollutant,

            "prediction_date": prediction_date,

            "predicted_amount": amount,

            "created_at": old["created_at"],

            "risk_level": risk,

            "pollution_trend": trend,

            "daily_change": daily_change,

            "status": status,

            "actual_amount": actual_amount,

            "difference": difference,

            "possible_pollution_episode": episode_flag,

            "anomaly_flag": anomaly_flag,

            "explanation": explanation
        })

    return validated


# =====================================================
# MIGRATE DATABASE
# =====================================================

def migrate_database():

    print("Checking database structure...")

    inspector = inspect(engine)

    tables = set(inspector.get_table_names())

    if "predictions" not in tables:

        raise RuntimeError(
            "Original predictions table not found. "
            "Inspect the database before continuing."
        )

    columns = {

        column["name"]

        for column in inspector.get_columns(
            "predictions"
        )
    }

    if "prediction_id" in columns:

        raise RuntimeError(
            "Normalized predictions table already exists. "
            "Migration stopped to prevent duplicate "
            "or restored deleted records."
        )

    required_columns = {

        "id",
        "city",
        "date",
        "pollutant",
        "predicted_amount",
        "pollution_risk",
        "pollution_trend",
        "result",
        "created_at"
    }

    if not required_columns.issubset(columns):

        raise RuntimeError(
            "Unexpected original database structure."
        )

    conflicting_tables = {

        "predictions_legacy",
        "cities",
        "pollutants",
        "pollution_analysis",
        "episode_detection",
        "prediction_alerts"
    }

    if tables.intersection(conflicting_tables):

        raise RuntimeError(
            "Existing migration tables detected. "
            "Inspect them before continuing."
        )

    if "predictions_backup" not in tables:

        raise RuntimeError(
            "Create predictions_backup before migration."
        )


    # =================================================
    # READ AND VERIFY BACKUP
    # =================================================

    with engine.connect() as conn:

        original_records = conn.execute(text(

            "SELECT * FROM predictions ORDER BY id"

        )).mappings().all()

        backup_records = conn.execute(text(

            "SELECT * FROM predictions_backup ORDER BY id"

        )).mappings().all()

    if [dict(r) for r in original_records] != [
        dict(r) for r in backup_records
    ]:

        raise RuntimeError(
            "Backup does not match original records. "
            "Migration stopped."
        )

    print(
        f"Backup verified: "
        f"{len(original_records)} records"
    )


    # =================================================
    # VALIDATE BEFORE MODIFYING TABLES
    # =================================================

    records = validate_records(original_records)

    print(
        f"Validation successful: "
        f"{len(records)} records"
    )

    confirmation = input(
        "Confirm external backup is complete and "
        "all prediction writes are stopped. "
        "Type MIGRATE to continue: "
    )

    if confirmation != "MIGRATE":

        print("Migration cancelled.")

        return


    # =================================================
    # PRESERVE ORIGINAL TABLE
    # =================================================

    with engine.begin() as conn:

        latest_records = conn.execute(text(

            "SELECT * FROM predictions ORDER BY id"

        )).mappings().all()

        if [dict(r) for r in latest_records] != [
            dict(r) for r in original_records
        ]:

            raise RuntimeError(
                "Original records changed during validation. "
                "Migration stopped."
            )

        conn.execute(text(

            "RENAME TABLE predictions "
            "TO predictions_legacy"

        ))

    print("Original predictions table preserved.")


    # =================================================
    # CREATE NORMALIZED TABLES
    # =================================================

    Base.metadata.create_all(bind=engine)

    print("Six normalized tables created.")


    # =================================================
    # TRANSFER EXISTING RECORDS
    # =================================================

    db = SessionLocal()

    try:

        for item in records:

            city = db.query(City).filter_by(

                city_name=item["city"]

            ).first()

            if city is None:

                city = City(

                    city_name=item["city"]
                )

                db.add(city)

                db.flush()

            pollutant = db.query(Pollutant).filter_by(

                pollutant_name=item["pollutant"]

            ).first()

            if pollutant is None:

                pollutant = Pollutant(

                    pollutant_name=item["pollutant"]
                )

                db.add(pollutant)

                db.flush()


            # PREDICTIONS TABLE

            prediction = Prediction(

                prediction_id=item["prediction_id"],

                city_id=city.city_id,

                pollutant_id=pollutant.pollutant_id,

                prediction_date=item["prediction_date"],

                predicted_amount=item["predicted_amount"],

                created_at=item["created_at"],

                updated_at=item["created_at"]
            )


            # POLLUTION ANALYSIS TABLE

            prediction.analysis = PollutionAnalysis(

                risk_level=item["risk_level"],

                pollution_trend=item["pollution_trend"],

                daily_change=item["daily_change"]
            )


            # EPISODE DETECTION TABLE

            prediction.episode = EpisodeDetection(

                status=item["status"],

                actual_amount=item["actual_amount"],

                difference=item["difference"],

                possible_pollution_episode=item[
                    "possible_pollution_episode"
                ],

                anomaly_flag=item["anomaly_flag"]
            )


            # PREDICTION ALERTS TABLE

            prediction.alert = PredictionAlert(

                explanation=item["explanation"]
            )

            db.add(prediction)

            db.flush()

            print(
                f"Migrated prediction ID: "
                f"{prediction.prediction_id}"
            )


        # =============================================
        # VERIFY RECORD COUNTS
        # =============================================

        expected = len(records)

        counts = {

            "predictions":
                db.query(Prediction).count(),

            "pollution_analysis":
                db.query(PollutionAnalysis).count(),

            "episode_detection":
                db.query(EpisodeDetection).count(),

            "prediction_alerts":
                db.query(PredictionAlert).count()
        }

        for table_name, count in counts.items():

            if count != expected:

                raise RuntimeError(

                    f"Record count mismatch in "
                    f"{table_name}"
                )


        # =============================================
        # VERIFY RELATIONSHIPS
        # =============================================

        incomplete = db.execute(text("""

            SELECT COUNT(*)

            FROM predictions p

            LEFT JOIN cities c
                ON p.city_id = c.city_id

            LEFT JOIN pollutants pol
                ON p.pollutant_id = pol.pollutant_id

            LEFT JOIN pollution_analysis a
                ON p.prediction_id = a.prediction_id

            LEFT JOIN episode_detection e
                ON p.prediction_id = e.prediction_id

            LEFT JOIN prediction_alerts al
                ON p.prediction_id = al.prediction_id

            WHERE c.city_id IS NULL

               OR pol.pollutant_id IS NULL

               OR a.prediction_id IS NULL

               OR e.prediction_id IS NULL

               OR al.prediction_id IS NULL

        """)).scalar_one()

        if incomplete != 0:

            raise RuntimeError(
                "Incomplete relationships detected."
            )


        # =============================================
        # COMMIT MIGRATION
        # =============================================

        db.commit()

        print("\nMigration successful.")

        print(f"Records migrated: {expected}")

        print("Data consistency: Verified")

        print("Original records preserved in:")

        print(" - predictions_legacy")

        print(" - predictions_backup")

    except Exception:

        db.rollback()

        print("Migration failed.")

        print("New record inserts were rolled back.")

        print(
            "MySQL table creation and renaming "
            "may still be present."
        )

        print(
            "Do not rerun or delete tables "
            "until the database is inspected."
        )

        raise

    finally:

        db.close()


# =====================================================
# EXECUTE MIGRATION
# =====================================================

if __name__ == "__main__":

    try:

        migrate_database()

    finally:

        engine.dispose()
