"""Rebuild record-derived monthly Incident & Near Miss cells from active records.

Dry-run (default) prints the same stored-vs-derived differences as
``compare_derived`` and writes nothing:

    python -m app.safety.records.rebuild_derived --year 2026 --month 11

Apply after review (idempotent; preserves incident records; replaces all
``REBUILT_SECTIONS`` cells for the selected months from active records,
including cells that had authorized manual overrides):

    python -m app.safety.records.rebuild_derived --year 2026 --month 11 --apply

Does not invent counts. Does not touch Near-Miss Potential, Behavior, or
incident records. Dry-run rolls back and writes nothing.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections.abc import Sequence

from sqlalchemy.exc import SQLAlchemyError

from app.db.session import DatabaseNotConfiguredError, get_sessionmaker
from app.safety.records import aggregation
from app.safety.records.compare_derived import year_differences


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.safety.records.rebuild_derived")
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--month", type=int, action="append", dest="months")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write rebuilt values. Default is read-only dry-run.",
    )
    parser.add_argument(
        "--actor",
        default="rebuild_derived",
        help="updated_by / created_by for applied rows (default: rebuild_derived)",
    )
    args = parser.parse_args(argv)
    months = args.months
    if months:
        for month in months:
            if month < 1 or month > 12:
                print("month must be 1..12", file=sys.stderr)
                return 2
    else:
        months = list(range(1, 13))

    try:
        sessionmaker = get_sessionmaker()
    except DatabaseNotConfiguredError as error:
        print(error, file=sys.stderr)
        return 2

    try:
        with sessionmaker() as session:
            before = year_differences(session, args.year, months)
            if not args.apply:
                session.rollback()
                if not before:
                    print(
                        f"OK: stored values already match active records for "
                        f"{args.year} months {months}."
                    )
                    return 0
                print(
                    f"{len(before)} difference(s) before rebuild "
                    f"(dry-run; pass --apply to write):"
                )
                for item in before:
                    stored = "—" if item.stored is None else item.stored
                    print(
                        f"  {item.year}-{item.month:02d} {item.section}/{item.category}: "
                        f"stored={stored} derived={item.derived} diff={item.difference:+d}"
                    )
                return 1

            targets = [(args.year, month) for month in months]
            aggregation.rebuild_months(
                session,
                targets,
                actor_id=args.actor,
                at=dt.datetime.now(dt.UTC),
                replace_all=True,
            )
            after = year_differences(session, args.year, months)
            session.commit()
    except SQLAlchemyError as error:
        print(f"database error: {error}", file=sys.stderr)
        return 2

    print(
        f"Rebuilt {args.year} months {months}: "
        f"{len(before)} difference(s) before, {len(after)} after."
    )
    if after:
        for item in after:
            stored = "—" if item.stored is None else item.stored
            print(
                f"  {item.year}-{item.month:02d} {item.section}/{item.category}: "
                f"stored={stored} derived={item.derived} diff={item.difference:+d}"
            )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
