from sqlalchemy import create_engine
from sqlalchemy.orm import scoped_session, sessionmaker, declarative_base
from config import Config

# SQLAlchemy setup
engine = create_engine(
    Config.SQLALCHEMY_URL,
    connect_args={"check_same_thread": False} if Config.SQLALCHEMY_URL.startswith("sqlite") else {},
    future=True,
)

SessionLocal = scoped_session(
    sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
)

Base = declarative_base()


def get_session():
    return SessionLocal()


def init_db():
    # Import models so that they are registered with Base before create_all
    from . import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
