import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./incident_agent.db")

engine = create_engine(DATABASE_URL, echo=False, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

Base = declarative_base()


def init_db():
    # Import models here to ensure they are registered with Base.metadata
    try:
        from core.models import models  # noqa: F401
    except Exception:
        pass
    Base.metadata.create_all(bind=engine)
