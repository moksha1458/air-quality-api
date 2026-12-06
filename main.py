
# BLOCK 8B: Bulk model output (read-only; no MySQL writes)
@app.get("/snapshot")
def snapshot(
    date: Optional[str] = Query(None, description="DD-MM-YYYY or YYYY-MM-DD"),
    before: int = Query(7, ge=0, le=30),
    after: int = Query(7, ge=0, le=30),
):
    # Normalize the date before passing it to the prediction module.
    if date is None:
        normalized_date = datetime.now().strftime("%d-%m-%Y")
    else:
        for date_format in ("%d-%m-%Y", "%Y-%m-%d"):
            try:
                normalized_date = datetime.strptime(date, date_format).strftime("%d-%m-%Y")
                break
            except ValueError:
                continue
        else:
            raise HTTPException(status_code=400, detail="Use DD-MM-YYYY or YYYY-MM-DD")

    try:
        result = jsonable_encoder(predict_snapshot(normalized_date, before, after))
    except (ValueError, KeyError) as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception:
        logger.exception("Snapshot generation failed")
        raise HTTPException(status_code=500, detail="Unable to generate dashboard snapshot")

    # The current frontend checks for cities and a dates array.
    if not isinstance(result, dict) or not result.get("cities") or not isinstance(result.get("dates"), list):
        logger.error("Unexpected snapshot response structure")
        raise HTTPException(status_code=500, detail="Invalid dashboard snapshot response")

    return result


# BLOCK 9: Generate prediction and save to MySQL
@app.post("/predict")
def predict(request: PredictionRequest, db: Session = Depends(get_db)):
    try:
        prediction_date = datetime.strptime(request.date, "%d-%m-%Y").date()
        result = jsonable_encoder(predict_enhanced(
            request.city, request.date, request.pollutant
        ))
    except (ValueError, KeyError) as error:
        raise HTTPException(status_code=400, detail=str(error))

    record = Prediction(
        city=result["city"],
        date=prediction_date,
        pollutant=result["pollutant"],
        predicted_amount=result["predicted_amount"],
        pollution_risk=result.get("pollution_risk"),
        pollution_trend=result.get("pollution_trend"),
        result=result,
    )

    try:
        db.add(record)
        db.flush()
        prediction_id = record.id
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Failed to save prediction to MySQL")
        raise HTTPException(status_code=503, detail="Unable to save prediction to MySQL")

    return {
        **result,
        "prediction_id": prediction_id,
        "database_status": "Saved successfully",
        "database": "MySQL",
    }


# BLOCK 10: Retrieve all saved predictions
@app.get("/history")
def get_history(db: Session = Depends(get_db)):
    try:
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
                "created_at": record.created_at,
            }
            for record in records
        ]
    except SQLAlchemyError:
        logger.exception("Failed to retrieve prediction history")
        raise HTTPException(status_code=503, detail="Unable to retrieve prediction history")


# BLOCK 11: Retrieve a specific saved prediction
@app.get("/history/{prediction_id}")
def get_prediction(prediction_id: int, db: Session = Depends(get_db)):
    try:
        record = (
            db.query(Prediction)
            .filter(Prediction.id == prediction_id)
            .first()
        )
        if record is None:
            raise HTTPException(status_code=404, detail="Prediction not found")
        return {
            **record.result,
            "prediction_id": record.id,
            "created_at": record.created_at,
        }
    except SQLAlchemyError:
        logger.exception("Failed to retrieve prediction")
        raise HTTPException(status_code=503, detail="Unable to retrieve prediction")
