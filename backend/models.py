
from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Date,
    DateTime,
    Boolean,
    Text,
    ForeignKey,
    CheckConstraint,
    Index,
    func
)

from sqlalchemy.orm import relationship
from database import Base


# =====================================================
# TABLE 1: CITIES
# =====================================================

class City(Base):

    __tablename__ = "cities"

    city_id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    city_name = Column(
        String(100),
        nullable=False,
        unique=True
    )

    predictions = relationship(
        "Prediction",
        back_populates="city",
        passive_deletes="all"
    )

    __table_args__ = (
        CheckConstraint(
            "CHAR_LENGTH(TRIM(city_name)) > 0",
            name="check_city_name"
        ),
    )


# =====================================================
# TABLE 2: POLLUTANTS
# =====================================================

class Pollutant(Base):

    __tablename__ = "pollutants"

    pollutant_id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    pollutant_name = Column(
        String(20),
        nullable=False,
        unique=True
    )

    predictions = relationship(
        "Prediction",
        back_populates="pollutant",
        passive_deletes="all"
    )

    __table_args__ = (
        CheckConstraint(
            "CHAR_LENGTH(TRIM(pollutant_name)) > 0",
            name="check_pollutant_name"
        ),
    )


# =====================================================
# TABLE 3: PREDICTIONS
# =====================================================

class Prediction(Base):

    __tablename__ = "predictions"

    prediction_id = Column(
        Integer,
        primary_key=True,
        autoincrement=True
    )

    city_id = Column(
        Integer,
        ForeignKey(
            "cities.city_id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    pollutant_id = Column(
        Integer,
        ForeignKey(
            "pollutants.pollutant_id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    prediction_date = Column(
        Date,
        nullable=False
    )

    predicted_amount = Column(
        Float,
        nullable=False
    )

    created_at = Column(
        DateTime,
        nullable=False,
        server_default=func.now()
    )

    updated_at = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )

    city = relationship(
        "City",
        back_populates="predictions"
    )

    pollutant = relationship(
        "Pollutant",
        back_populates="predictions"
    )

    analysis = relationship(
        "PollutionAnalysis",
        back_populates="prediction",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True
    )

    episode = relationship(
        "EpisodeDetection",
        back_populates="prediction",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True
    )

    alert = relationship(
        "PredictionAlert",
        back_populates="prediction",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True
    )

    __table_args__ = (

        CheckConstraint(
            "predicted_amount >= 0",
            name="check_predicted_amount"
        ),

        Index(
            "idx_city_pollutant_date",
            "city_id",
            "pollutant_id",
            "prediction_date"
        ),

        Index(
            "idx_prediction_created_at",
            "created_at"
        ),
    )


# =====================================================
# TABLE 4: POLLUTION ANALYSIS
# =====================================================

class PollutionAnalysis(Base):

    __tablename__ = "pollution_analysis"

    prediction_id = Column(
        Integer,
        ForeignKey(
            "predictions.prediction_id",
            ondelete="CASCADE"
        ),
        primary_key=True
    )

    risk_level = Column(
        String(20),
        nullable=False
    )

    pollution_trend = Column(
        String(20),
        nullable=False
    )

    daily_change = Column(
        Float,
        nullable=True
    )

    prediction = relationship(
        "Prediction",
        back_populates="analysis"
    )

    __table_args__ = (

        CheckConstraint(
            "risk_level IN "
            "('Typical', 'Elevated', 'High', 'Unavailable')",
            name="check_risk_level"
        ),

        CheckConstraint(
            "pollution_trend IN "
            "('Increasing', 'Decreasing', 'Stable', 'Unavailable')",
            name="check_pollution_trend"
        ),

        CheckConstraint(
            "(pollution_trend = 'Unavailable' "
            "AND daily_change IS NULL) OR "
            "(pollution_trend <> 'Unavailable' "
            "AND daily_change IS NOT NULL)",
            name="check_daily_change"
        ),
    )


# =====================================================
# TABLE 5: EPISODE DETECTION
# =====================================================

class EpisodeDetection(Base):

    __tablename__ = "episode_detection"

    prediction_id = Column(
        Integer,
        ForeignKey(
            "predictions.prediction_id",
            ondelete="CASCADE"
        ),
        primary_key=True
    )

    status = Column(
        String(20),
        nullable=False
    )

    actual_amount = Column(
        Float,
        nullable=True
    )

    difference = Column(
        Float,
        nullable=True
    )

    possible_pollution_episode = Column(
        Boolean,
        nullable=True
    )

    anomaly_flag = Column(
        Boolean,
        nullable=True
    )

    prediction = relationship(
        "Prediction",
        back_populates="episode"
    )

    __table_args__ = (

        CheckConstraint(
            "status IN ('checked', 'not_checked')",
            name="check_episode_status"
        ),

        CheckConstraint(
            "actual_amount IS NULL OR actual_amount >= 0",
            name="check_actual_amount"
        ),

        CheckConstraint(
            "anomaly_flag IS NULL OR anomaly_flag IN (0, 1)",
            name="check_anomaly_flag"
        ),

        CheckConstraint(
            "possible_pollution_episode IS NULL OR "
            "possible_pollution_episode IN (0, 1)",
            name="check_episode_flag"
        ),

        CheckConstraint(
            "(status = 'checked' "
            "AND actual_amount IS NOT NULL "
            "AND difference IS NOT NULL "
            "AND anomaly_flag IS NOT NULL "
            "AND possible_pollution_episode IS NOT NULL) "
            "OR "
            "(status = 'not_checked' "
            "AND actual_amount IS NULL "
            "AND difference IS NULL "
            "AND anomaly_flag IS NULL "
            "AND possible_pollution_episode IS NULL)",
            name="check_episode_consistency"
        ),

        CheckConstraint(
            "possible_pollution_episode IS NULL OR "
            "possible_pollution_episode = 0 OR "
            "anomaly_flag = 1",
            name="check_episode_anomaly_consistency"
        ),
    )


# =====================================================
# TABLE 6: PREDICTION ALERTS
# =====================================================

class PredictionAlert(Base):

    __tablename__ = "prediction_alerts"

    prediction_id = Column(
        Integer,
        ForeignKey(
            "predictions.prediction_id",
            ondelete="CASCADE"
        ),
        primary_key=True
    )

    explanation = Column(
        Text,
        nullable=False
    )

    prediction = relationship(
        "Prediction",
        back_populates="alert"
    )

    @property
    def high_risk_flag(self):

        if self.prediction.analysis is None:
            return None

        risk = self.prediction.analysis.risk_level

        if risk == "High":
            return True

        if risk in ("Typical", "Elevated"):
            return False

        return None

    __table_args__ = (
        CheckConstraint(
            "CHAR_LENGTH(TRIM(explanation)) > 0",
            name="check_alert_explanation"
        ),
    )


# =====================================================
# TABLE 7: USER ALERTS (Vayura frontend: user-defined thresholds)
# =====================================================

class UserAlert(Base):

    __tablename__ = "user_alerts"

    alert_id = Column(Integer, primary_key=True, autoincrement=True)

    user_name = Column(String(60), nullable=False)

    city_id = Column(
        Integer,
        ForeignKey("cities.city_id", ondelete="RESTRICT"),
        nullable=False
    )

    pollutant_id = Column(
        Integer,
        ForeignKey("pollutants.pollutant_id", ondelete="RESTRICT"),
        nullable=True  # NULL means the alert watches overall AQI
    )

    threshold = Column(Float, nullable=False)

    is_active = Column(Boolean, nullable=False, default=True)

    note = Column(String(200), nullable=True)

    created_at = Column(DateTime, nullable=False, server_default=func.now())

    city = relationship("City")
    pollutant = relationship("Pollutant")

    __table_args__ = (
        CheckConstraint("threshold > 0", name="check_user_alert_threshold"),
        CheckConstraint("CHAR_LENGTH(TRIM(user_name)) > 0", name="check_user_alert_user"),
        Index("idx_user_alert_user", "user_name"),
    )


# =====================================================
# TABLE 8: USER QUERIES (every input made in the Vayura frontend)
# =====================================================

class UserQuery(Base):

    __tablename__ = "user_queries"

    query_id = Column(Integer, primary_key=True, autoincrement=True)

    source_page = Column(String(20), nullable=False)  # overview, map, calculator, ...

    city_id = Column(
        Integer,
        ForeignKey("cities.city_id", ondelete="RESTRICT"),
        nullable=False
    )

    pollutant_id = Column(
        Integer,
        ForeignKey("pollutants.pollutant_id", ondelete="RESTRICT"),
        nullable=True  # NULL = all pollutants / AQI-level query
    )

    prediction_id = Column(
        Integer,
        ForeignKey("predictions.prediction_id", ondelete="SET NULL"),
        nullable=True
    )

    query_date = Column(Date, nullable=False)

    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    place_name = Column(String(150), nullable=True)

    live_value = Column(Float, nullable=True)   # live reading of the pollutant at query time
    live_aqi = Column(Integer, nullable=True)
    model_aqi = Column(Integer, nullable=True)

    created_at = Column(DateTime, nullable=False, server_default=func.now())

    city = relationship("City")
    pollutant = relationship("Pollutant")
    prediction = relationship("Prediction")

    __table_args__ = (
        CheckConstraint(
            "source_page IN ('overview','map','calculator','trends','alerts','lung','blog','govt')",
            name="check_query_source"
        ),
        CheckConstraint("latitude IS NULL OR (latitude BETWEEN -90 AND 90)", name="check_query_lat"),
        CheckConstraint("longitude IS NULL OR (longitude BETWEEN -180 AND 180)", name="check_query_lon"),
        CheckConstraint("live_value IS NULL OR live_value >= 0", name="check_query_live_value"),
        Index("idx_query_city_date", "city_id", "query_date"),
        Index("idx_query_created", "created_at"),
    )
