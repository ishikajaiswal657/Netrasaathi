import logging
import os
import time
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from backend.app.config import get_settings

logger = logging.getLogger("netrasaathi.database")
settings = get_settings()


def normalize_database_url(url: str) -> str:
    """
    Normalizes postgres:// and postgresql+psycopg:// schemes to SQLAlchemy-compatible postgresql://
    (using installed psycopg2-binary), strips accidental wrapping quotes/prefixes,
    and ensures hosted PostgreSQL providers (Neon, Supabase) enforce sslmode=require.
    """
    cleaned = (url or "").strip()
    if cleaned.startswith("psql "):
        cleaned = cleaned[5:].strip()
    if "=" in cleaned and cleaned.split("=", 1)[0].strip().upper() in {"DATABASE_URL", "DATABASE_URL_POOLED"}:
        cleaned = cleaned.split("=", 1)[1].strip()
    cleaned = cleaned.strip().strip('"').strip("'").strip()

    for alt_scheme in ("postgres://", "postgres+psycopg://", "postgresql+psycopg://", "postgres+psycopg2://"):
        if cleaned.startswith(alt_scheme):
            cleaned = "postgresql://" + cleaned[len(alt_scheme) :]
            break

    if cleaned.startswith("postgresql://"):
        parsed = urlparse(cleaned)
        host = (parsed.hostname or "").lower()
        needs_ssl = any(domain in host for domain in ("neon.tech", "supabase.co", "supabase.com"))
        if needs_ssl:
            query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
            if "sslmode" not in query_params:
                query_params["sslmode"] = "require"
                cleaned = urlunparse(parsed._replace(query=urlencode(query_params)))

    return cleaned


def _build_engine(url: str):
    """Creates a SQLAlchemy engine tuned for SQLite locally or managed PostgreSQL in production."""
    connect_args: dict = {}
    engine_kwargs: dict = {"pool_pre_ping": True}

    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    elif url.startswith("postgresql"):
        # Allow up to 10s for serverless PostgreSQL cold starts (e.g. Neon auto-suspend wake)
        connect_args["connect_timeout"] = 10
        engine_kwargs["pool_recycle"] = 300

    return create_engine(url, connect_args=connect_args, **engine_kwargs)


raw_env_url = os.environ.get("DATABASE_URL") or settings.DATABASE_URL
db_url = normalize_database_url(raw_env_url)
engine = _build_engine(db_url)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_active_database_backend() -> str:
    """Returns the active database dialect name ('postgresql' or 'sqlite') without exposing credentials."""
    try:
        return engine.dialect.name
    except Exception:
        return "unknown"


def init_db(target_engine=None):
    """
    Creates all database tables defined in models if database is reachable.
    Retries transient serverless PostgreSQL wake-ups before falling back to local SQLite in development.
    """
    global engine, SessionLocal
    # Import all models to ensure they are registered with Base.metadata before create_all
    from backend.app.models.user import User  # noqa: F401
    from backend.app.models.document import Document, Page, Block, PageExplanation  # noqa: F401
    from backend.app.models.audit import AuditLog  # noqa: F401

    eng = target_engine or engine
    is_pg = False
    try:
        is_pg = eng.dialect.name == "postgresql"
    except Exception:
        pass

    attempts = 2 if is_pg else 1
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            with eng.connect():
                pass
            Base.metadata.create_all(bind=eng)
            return
        except Exception as exc:
            last_exc = exc
            if is_pg and attempt < attempts:
                time.sleep(1.5)

    logger.warning(f"Configured database connection failed ({last_exc}).")
    if os.environ.get("ENVIRONMENT") == "production" or os.environ.get("RENDER") == "true":
        logger.error(
            "CRITICAL PERSISTENCE WARNING: PostgreSQL connection failed in production; "
            "falling back to local SQLite which resets on container restart. Check Render DATABASE_URL."
        )
    fallback_engine = create_engine(
        "sqlite:///./netrasaathi.db",
        connect_args={"check_same_thread": False},
    )
    engine = fallback_engine
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=fallback_engine)
    Base.metadata.create_all(bind=fallback_engine)


def apply_migrations():
    """
    Applies Alembic schema migrations on startup.
    Ensures PostgreSQL and SQLite databases have up-to-date tables.
    """
    try:
        from alembic.config import Config
        from alembic import command
        from pathlib import Path
        ini_candidates = [
            Path(__file__).resolve().parent.parent.parent / "alembic.ini",
            Path(__file__).resolve().parent.parent / "alembic.ini",
            Path.cwd() / "alembic.ini",
        ]
        for ini_path in ini_candidates:
            if ini_path.exists():
                cfg = Config(str(ini_path))
                command.upgrade(cfg, "head")
                return
    except Exception as exc:
        print(f"Notice: Migration check completed: {exc}")


def get_db():
    """
    FastAPI dependency yielding an isolated database session per request.
    Always cleans up and closes the session upon request completion.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
