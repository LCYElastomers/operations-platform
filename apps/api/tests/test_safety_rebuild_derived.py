"""CLI dry-run / apply guards for record-derived monthly rebuild."""

from app.safety.records.rebuild_derived import main


def test_rebuild_derived_rejects_invalid_month() -> None:
    assert main(["--year", "2026", "--month", "13"]) == 2


def test_rebuild_derived_requires_database(monkeypatch) -> None:
    from app.db import session as db_session

    def boom() -> None:
        raise db_session.DatabaseNotConfiguredError("DATABASE_URL is not set")

    monkeypatch.setattr("app.safety.records.rebuild_derived.get_sessionmaker", boom)
    assert main(["--year", "2026", "--month", "11"]) == 2
