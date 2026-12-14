"""DOCCTRL-090C: discover OperatorHub employee-related tables (read-only).

Does not write. Uses OPERATORHUB_DATABASE_URL from the repo .env.
"""

from __future__ import annotations

from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    url = dotenv_values(root / ".env")["OPERATORHUB_DATABASE_URL"]
    assert url
    parsed = make_url(url)
    print("db", parsed.database, "user", parsed.username)
    eng = create_engine(url)
    with eng.connect() as conn:
        candidates = conn.execute(
            text(
                """
                SELECT table_schema, table_name
                FROM information_schema.tables
                WHERE table_type = 'BASE TABLE'
                  AND (
                    table_name ILIKE '%emp%'
                    OR table_name ILIKE '%user%'
                    OR table_name ILIKE '%person%'
                    OR table_name ILIKE '%staff%'
                    OR table_name ILIKE '%shift%'
                    OR table_name ILIKE '%roster%'
                    OR table_name ILIKE '%operator%'
                  )
                ORDER BY 1, 2
                """
            )
        ).fetchall()
        print("candidate tables", len(candidates))
        for schema, name in candidates:
            print(f"  {schema}.{name}")

        public = conn.execute(
            text(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                ORDER BY 1
                """
            )
        ).fetchall()
        print("public tables", len(public))
        for (name,) in public:
            print(" ", name)

        # Privilege check for likely employee tables
        likely = [
            "Employee",
            "User",
            "Operator",
            "OperatorExamUser",
            "Person",
            "Shift",
            "JobPosition",
            "PlantArea",
        ]
        print("privileges")
        for table in likely:
            row = conn.execute(
                text(
                    """
                    SELECT
                      has_table_privilege(:role, quote_ident(:table), 'SELECT') AS can_select,
                      to_regclass('public.' || quote_ident(:table)) IS NOT NULL AS exists
                    """
                ),
                {"role": parsed.username, "table": table},
            ).mappings().one()
            print(f"  {table}: exists={row['exists']} select={row['can_select']}")


if __name__ == "__main__":
    main()
