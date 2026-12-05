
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


def migrate_database():

    inspector = inspect(engine)
    tables = inspector.get_table_names()

    # Preserve the old predictions table.

    if "predictions" in tables:

        columns = {
            column["name"]
            for column in inspector.get_columns("predictions")
        }

        if "result" in columns and "id" in columns:

            if "predictions_legacy" in tables:
                raise RuntimeError(
                    "Legacy backup already exists. "
                    "Inspect the database before continuing."
                )

            with engine.begin() as conn:

                conn.execute(text(
                    "RENAME TABLE predictions "
                    "TO predictions_legacy"
                ))

            print("Original predictions table preserved.")

        elif "prediction_id" not in columns:

            raise RuntimeError(
                "Unexpected predictions table structure."
            )

    # Create the six normalized tables.

    Base.metadata.create_all(bind=engine)

    if "predictions_legacy" not in inspect(
        engine
    ).get_table_names():

        print("New database initialized.")
        return

    db = SessionLocal()

    try:

        old_records = db.execute(text(
            "SELECT * FROM predictions_legacy "
            "ORDER BY id"
        )).mappings().all()

        import json

        migrated = 0

        for old in old_records:

            existing = db.get(
                Prediction, old["id"]
            )

            if existing is not None:
                continue

            result = old["result"]

            if isinstance(result, (str, bytes)):
                result = json.loads(result)

            city = db.query(City).filter_by(
                city_name=result["city"]
            ).first()

            if city is None:

                city = City(
                    city_name=result["city"]
                )

                db.add(city)
                db.flush()

            pollutant = db.query(Pollutant).filter_by(
                pollutant_name=result["pollutant"]
            ).first()

            if pollutant is None:

                pollutant = Pollutant(
                    pollutant_name=result["pollutant"]
                )

                db.add(pollutant)
                db.flush()

            prediction = Prediction(
                prediction_id=old["id"],
                city_id=city.city_id,
                pollutant_id=pollutant.pollutant_id,
                prediction_date=date.fromisoformat(
                    result["date"]
                ),
                predicted_amount=result[
                    "predicted_amount"
                ],
                created_at=old["created_at"]
            )

            prediction.analysis = PollutionAnalysis(
                risk_level=result["pollution_risk"],
                pollution_trend=result["pollution_trend"],
                daily_change=result.get("daily_change")
            )

            episode = result["episode_detection"]

            prediction.episode = EpisodeDetection(
                status=episode["status"],
                actual_amount=episode.get("actual_amount"),
                difference=episode.get("difference"),
                possible_pollution_episode=episode.get(
                    "possible_pollution_episode"
                ),
                anomaly_flag=episode.get("anomaly_flag")
            )

            prediction.alert = PredictionAlert(
                explanation=result["explanation"]
            )

            db.add(prediction)
            db.flush()

            migrated += 1

        db.commit()

        print(
            f"Migration successful: "
            f"{migrated} records migrated."
        )

    except Exception:

        db.rollback()
        raise

    finally:

        db.close()


if __name__ == "__main__":

    migrate_database()
