"""Optional local MySQL connection for PranaSense India.

The API can start without MySQL so read-only provider integrations and model
previews remain available. Database-backed routes return HTTP 503 until a
valid DATABASE_URL is configured. No SQLite fallback is created.
"""
from __future__ import annotations

import os
import logging
from typing import Generator

from dotenv import load_dotenv
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

load_dotenv()
logger = logging.getLogger(__name__)

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("mysql://"):
    DATABASE_URL = DATABASE_URL.replace("mysql://", "mysql+pymysql://", 1)

Base = declarative_base()
engine = None
SessionLocal = None

if DATABASE_URL:
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=280,
        connect_args={"connect_timeout": 10},
    )
    SessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
else:
    logger.warning("DATABASE_URL is not configured; MySQL-backed routes will return HTTP 503")


def get_db() -> Generator:
    if SessionLocal is None:
        raise HTTPException(status_code=503, detail="MySQL is not configured. Set DATABASE_URL in the backend .env file.")
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
