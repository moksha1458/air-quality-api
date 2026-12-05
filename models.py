from sqlalchemy import (
    Column, Integer, String, Float,
    Date, DateTime, JSON, func
)

from database import Base


class Prediction(Base):

    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True)

    city = Column(String(100), nullable=False)

    date = Column(Date, nullable=False)

    pollutant = Column(String(20), nullable=False)

    predicted_amount = Column(Float, nullable=False)

    pollution_risk = Column(String(30))

    pollution_trend = Column(String(30))

    result = Column(JSON, nullable=False)

    created_at = Column(
        DateTime,
        server_default=func.now()
    )
