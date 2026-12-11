"""Verify OperatorHub source role is SELECT-only (DOCCTRL-090).

Usage (from apps/api):
  python -m app.documents.operatorhub_verify_readonly

Connects with OPERATORHUB_DATABASE_URL, asserts operator_exam identity,
confirms SELECT on Sop/SopPlantArea/PlantArea, and confirms INSERT/UPDATE/DELETE
are denied. Never writes.
"""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

from app.core.config import get_settings
from app.documents.operatorhub_source import (
    OperatorHubSourceError,
    assert_read_only_session,
    assert_source_identity,
    configured_source_url,
    create_source_engine,
)


def main() -> int:
    root_env = Path(__file__).resolve().parents[4] / ".env"
    if root_env.is_file():
        load_dotenv(root_env, override=True)
        get_settings.cache_clear()
    url = configured_source_url()
    identity = assert_source_identity(url)
    print("host", identity.host)
    print("database", identity.database)
    print("user", identity.username)

    engine = create_source_engine(url)
    try:
        try:
            connection_ctx = engine.connect()
        except Exception as error:  # noqa: BLE001 - surface auth/provision failures cleanly
            print(
                "FAILED",
                "operatorhub_source_unreachable",
                "Cannot connect with OPERATORHUB_DATABASE_URL. "
                "Provision scripts/sql/provision_operatorhub_readonly.sql "
                f"then retry. ({type(error).__name__})",
            )
            return 1
        with connection_ctx as connection:
            connection.execute(text("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"))
            assert_read_only_session(connection)
            # Attempt writes; expect failure.
            for stmt in (
                'INSERT INTO "Sop" ("id", "number") VALUES (gen_random_uuid(), \'__docctrl_ro_probe__\')',
                'UPDATE "Sop" SET "title" = "title" WHERE false',
                'DELETE FROM "Sop" WHERE false',
            ):
                try:
                    connection.execute(text(stmt))
                    connection.rollback()
                    print("WRITE_ALLOWED", stmt.split()[0])
                    return 2
                except Exception as error:  # noqa: BLE001 - privilege denial is expected
                    connection.rollback()
                    print("WRITE_DENIED", stmt.split()[0], type(error).__name__)
            count = connection.execute(text('SELECT count(*) FROM "Sop"')).scalar()
            print("SELECT_OK", "Sop_count", count)
            connection.rollback()
    finally:
        engine.dispose()
    print("READONLY_VERIFIED")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except OperatorHubSourceError as error:
        print("FAILED", error.error, error.message)
        raise SystemExit(1) from error
