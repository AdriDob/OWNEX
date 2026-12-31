import contextlib
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()


def user_data_dir() -> Path:
    """User-writable data directory (per-user, survives app upgrades).

    Resolution order:
      1. ``OWNEX_DATA_DIR`` env (set by the Tauri sidecar launcher so the DB
         and the sidecar's logs land in the same directory).
      2. Frozen desktop bundles write to ``%LOCALAPPDATA%/OWNEX`` (Windows) or
         ``$XDG_DATA_HOME/OWNEX`` / ``~/.local/share/OWNEX`` (POSIX) so user
         data survives reinstalls.
      3. Dev mode keeps the historical repo-relative ``data`` dir.
    """
    env_dir = os.getenv("OWNEX_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        else:
            base = os.getenv("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        return Path(base) / "OWNEX"
    return Path("data")


def _migrate_legacy_roaming_data(target: Path) -> None:
    """One-time copy of DB files from the legacy ``%APPDATA%/OWNEX`` location.

    Releases prior to the LOCALAPPDATA convention stored the database under
    the Roaming profile. Copy (never move) those files into the new target
    on first run so existing users keep their data; the legacy copy stays
    untouched as a safety net.
    """
    if sys.platform != "win32":
        return
    roaming = os.getenv("APPDATA")
    if not roaming:
        return
    legacy_db = Path(roaming) / "OWNEX" / "database"
    if not legacy_db.is_dir():
        return
    try:
        if legacy_db.resolve() == (target / "database").resolve():
            return
        target_db = target / "database"
        if any(target_db.glob("catseye.db*")):
            return
        import shutil

        target_db.mkdir(parents=True, exist_ok=True)
        copied = [f.name for f in legacy_db.glob("catseye.db*") if shutil.copy2(f, target_db / f.name)]
        if copied:
            (target / ".migrated_from_roaming").write_text(str(legacy_db), encoding="utf-8")
    except OSError:
        pass


_default_user_dir = user_data_dir()
if getattr(sys, "frozen", False):
    _migrate_legacy_roaming_data(_default_user_dir)


def _default_db_url() -> str:
    if getattr(sys, "frozen", False):
        return "sqlite:///" + str((user_data_dir() / "database" / "catseye.db").resolve())
    # Honor explicit data-dir redirects even when this module is imported
    # before api.main gets a chance to set DATABASE_URL (transitive imports).
    data_dir = os.getenv("OWNEX_DATA_DIR") or os.getenv("CATEYE_DATA_DIR")
    if not data_dir and "--data-dir" in sys.argv:
        idx = sys.argv.index("--data-dir")
        if idx + 1 < len(sys.argv):
            data_dir = sys.argv[idx + 1]
    if data_dir:
        return "sqlite:///" + str((Path(data_dir) / "database" / "cateye.db").resolve())
    return "sqlite:///./database/catseye.db"


DATABASE_URL = os.getenv("DATABASE_URL", _default_db_url())
IS_SQLITE = DATABASE_URL.startswith("sqlite")

_engine_args: dict = {}
if IS_SQLITE:
    _engine_args["connect_args"] = {"check_same_thread": False, "timeout": 5}


def _ensure_db_dir() -> None:
    """Create the SQLite parent directory before the engine opens the file.

    Required for frozen desktop bundles, where a fresh install has no
    ``database/`` directory next to the executable. Without this, any
    import-time ``SessionLocal()`` fails with "unable to open database file".
    """
    if not IS_SQLITE:
        return
    match = re.match(r"sqlite:///(.+)", DATABASE_URL)
    if match:
        db_path = Path(match.group(1))
        db_path.parent.mkdir(parents=True, exist_ok=True)


_ensure_db_dir()

logger = __import__("logging").getLogger("ownex.db")

engine = create_engine(DATABASE_URL, **_engine_args)

if IS_SQLITE:

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        # busy_timeout MUST come first — it tells SQLite to wait up to 5s
        # before returning SQLITE_BUSY, protecting all subsequent PRAGMAs.
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    try:
        with engine.connect() as conn:
            for pragma in ("PRAGMA journal_mode=WAL", "PRAGMA synchronous=NORMAL", "PRAGMA busy_timeout=5000"):
                with contextlib.suppress(Exception):
                    conn.execute(text(pragma))
            conn.commit()
    except Exception as exc:
        logger.warning("Initial DB pragma setup failed (non-fatal): %s", exc)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

# Register model modules so SQLAlchemy metadata includes all tables
# before init_db()/create_all() runs. These are imported at the bottom
# to avoid circular imports (each module imports Base/SessionLocal above).
import cores.knowledge.store  # noqa: F401

# Register assets models
import database.models_assets  # noqa: F401

# Register cycle models
import database.models_cycles  # noqa: F401

# Register economic intelligence models
import database.models_economic  # noqa: F401
from database import models as _db_models  # noqa: F401 — registers User, MemoryRecord, etc.


def _get_existing_columns(session, table_name: str) -> set[str]:
    """Get column names for a table using PRAGMA (SQLite) or information_schema."""
    if IS_SQLITE:
        rows = session.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
        return {row[1] for row in rows}  # row[1] = column name
    return set()


# NOTE: Schema migrations are now managed via Alembic (alembic/ directory).
# The _migrate_columns() function below is legacy and will be removed once
# all deployments have run `alembic upgrade head`.


def _migrate_columns(session, table: str, columns: list[tuple[str, str]]) -> None:
    """Add columns to a table only if they don't already exist."""
    existing = _get_existing_columns(session, table)
    if not existing:
        logger.info("Table %s does not exist yet — skipping migration", table)
        return
    for col_name, col_type in columns:
        if col_name in existing:
            continue
        try:
            session.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type};"))
            logger.info("Migrated %s.%s", table, col_name)
        except Exception as exc:
            logger.warning("Migration failed (%s.%s): %s", table, col_name, exc)


def _migrate_indexes(session) -> None:
    """Create indexes that exist in ORM but may not exist in the DB yet.

    SQLAlchemy's create_all() only creates indexes for NEW tables.
    Existing tables keep their original schema even when index=True is added later.
    """
    indexes = [
        "CREATE INDEX IF NOT EXISTS ix_targets_name ON targets (name);",
        "CREATE INDEX IF NOT EXISTS ix_endpoints_target_id ON endpoints (target_id);",
        "CREATE INDEX IF NOT EXISTS ix_findings_target_id ON findings (target_id);",
        "CREATE INDEX IF NOT EXISTS ix_findings_endpoint_id ON findings (endpoint_id);",
        "CREATE INDEX IF NOT EXISTS ix_memory_records_category ON memory_records (category);",
        "CREATE INDEX IF NOT EXISTS ix_memory_records_key ON memory_records (key);",
        "CREATE INDEX IF NOT EXISTS ix_evidence_endpoint_id ON evidence (endpoint_id);",
        "CREATE INDEX IF NOT EXISTS ix_scan_runs_target_id ON scan_runs (target_id);",
        "CREATE INDEX IF NOT EXISTS ix_validation_runs_identity_baseline_id ON validation_runs (identity_baseline_id);",
        "CREATE INDEX IF NOT EXISTS ix_validation_runs_identity_probe_id ON validation_runs (identity_probe_id);",
        "CREATE INDEX IF NOT EXISTS ix_validation_runs_verdict_id ON validation_runs (verdict_id);",
        "CREATE INDEX IF NOT EXISTS ix_reports_program ON reports (program);",
        "CREATE INDEX IF NOT EXISTS ix_reports_target ON reports (target);",
        "CREATE INDEX IF NOT EXISTS ix_reports_status ON reports (status);",
        "CREATE INDEX IF NOT EXISTS ix_assets_scope_document_id ON assets (scope_document_id);",
        "CREATE INDEX IF NOT EXISTS ix_assets_external_asset_id ON assets (external_asset_id);",
    ]
    for sql in indexes:
        try:
            session.execute(text(sql))
        except Exception as exc:
            logger.warning("Index migration failed (%s): %s", sql, exc)
    logger.info("[DB] Index migration complete")


def init_db():

    _ensure_db_dir()
    Base.metadata.create_all(bind=engine)

    # Auto-migration for tables that may have been created before model updates
    if IS_SQLITE:
        session = None
        try:
            session = SessionLocal()

            _migrate_columns(
                session,
                "targets_intel",
                [
                    ("target_id", "INTEGER REFERENCES targets(id) ON DELETE SET NULL"),
                    ("freshness_score", "FLOAT DEFAULT 0.0"),
                    ("competition_score", "FLOAT DEFAULT 0.0"),
                    ("opportunity_score", "FLOAT DEFAULT 0.0"),
                    ("reward_score", "FLOAT DEFAULT 0.0"),
                    ("reward_confidence", "FLOAT DEFAULT 0.0"),
                    ("attack_surface_score", "FLOAT DEFAULT 0.0"),
                    ("evidence_potential_score", "FLOAT DEFAULT 0.0"),
                    ("technology_tags", "VARCHAR DEFAULT ''"),
                    ("cms_detected", "VARCHAR"),
                    ("framework_detected", "VARCHAR"),
                    ("wordpress_plugins_detected", "VARCHAR"),
                ],
            )

            _migrate_columns(
                session,
                "programs",
                [
                    ("scope_state", "VARCHAR(32) NOT NULL DEFAULT 'unknown'"),
                    ("scope_source", "VARCHAR(32)"),
                    ("provider_exclusions_text", "TEXT"),
                ],
            )

            _migrate_columns(
                session,
                "scope_documents",
                [
                    ("source_type", "VARCHAR(32) NOT NULL DEFAULT 'manual'"),
                    ("source_version", "VARCHAR(128)"),
                    ("scope_state", "VARCHAR(32) NOT NULL DEFAULT 'unknown'"),
                    ("is_complete", "BOOLEAN NOT NULL DEFAULT 0"),
                    ("source_updated_at", "DATETIME"),
                ],
            )

            _migrate_columns(
                session,
                "assets",
                [
                    ("scope_document_id", "INTEGER REFERENCES scope_documents(id) ON DELETE SET NULL"),
                    ("external_asset_id", "VARCHAR(128)"),
                    ("provider_in_scope", "BOOLEAN"),
                    ("eligible_for_bounty", "BOOLEAN"),
                    ("eligible_for_submission", "BOOLEAN"),
                    ("max_severity", "VARCHAR(32)"),
                    ("instruction", "TEXT"),
                    ("group_name", "VARCHAR(255)"),
                    ("authorization_state", "VARCHAR(32) NOT NULL DEFAULT 'unknown'"),
                ],
            )

            _migrate_columns(
                session,
                "reports",
                [
                    ("program", "VARCHAR DEFAULT ''"),
                    ("target", "VARCHAR DEFAULT ''"),
                    ("vulnerability", "VARCHAR DEFAULT ''"),
                    ("severity", "VARCHAR DEFAULT 'medium'"),
                    ("status", "VARCHAR DEFAULT 'draft'"),
                    ("estimated_reward", "FLOAT DEFAULT 0.0"),
                    ("confirmed_reward", "FLOAT DEFAULT 0.0"),
                    ("currency", "VARCHAR DEFAULT 'USD'"),
                    ("evidence_count", "INTEGER DEFAULT 0"),
                    ("notes", "TEXT DEFAULT ''"),
                    ("timeline", "TEXT DEFAULT '[]'"),
                    ("attachments", "TEXT DEFAULT '[]'"),
                    ("updated_at", "DATETIME"),
                ],
            )

            _migrate_columns(
                session,
                "findings",
                [
                    ("status", "VARCHAR DEFAULT 'open'"),
                ],
            )

            _migrate_columns(
                session,
                "endpoints",
                [
                    ("hypothesis_id", "VARCHAR"),
                ],
            )

            _migrate_columns(
                session,
                "notifications",
                [
                    ("title", "VARCHAR"),
                    ("severity", "VARCHAR DEFAULT 'info'"),
                    ("priority", "VARCHAR DEFAULT 'medium'"),
                    ("dedup_key", "VARCHAR"),
                    ("delivered_via", "VARCHAR"),
                ],
            )

            _migrate_columns(
                session,
                "verdicts",
                [
                    ("uncertainty_level", "VARCHAR DEFAULT 'unknown'"),
                    ("missing_verifications", "TEXT"),
                    ("alternative_explanations", "TEXT"),
                    ("next_best_test", "TEXT"),
                    ("vulnerability_type", "VARCHAR DEFAULT 'unknown'"),
                ],
            )

            _migrate_columns(
                session,
                "findings",
                [
                    ("vulnerability_type", "VARCHAR DEFAULT 'unknown'"),
                ],
            )

            _migrate_columns(
                session,
                "findings",
                [
                    ("notes", "TEXT DEFAULT ''"),
                ],
            )

            _migrate_columns(
                session,
                "users",
                [
                    ("email_verified", "BOOLEAN DEFAULT 0"),
                    ("verification_token", "VARCHAR"),
                    ("verification_expires", "DATETIME"),
                ],
            )

            _migrate_columns(
                session,
                "tasks",
                [
                    ("due_date", "DATETIME"),
                    ("calendar_event_id", "VARCHAR"),
                    ("synced_to_calendar", "VARCHAR DEFAULT 'false'"),
                    ("todo_task_id", "VARCHAR"),
                    ("synced_to_todo", "VARCHAR DEFAULT 'false'"),
                    ("last_synced_at", "DATETIME"),
                ],
            )

            _migrate_indexes(session)
            session.execute(text("PRAGMA wal_checkpoint(TRUNCATE);"))
            session.commit()
        except Exception as exc:
            logger.warning("Migration block failed: %s", exc)
        finally:
            if session is not None:
                session.close()
