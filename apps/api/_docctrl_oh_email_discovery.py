"""Read-only: discover whether OperatorHub stores employee emails."""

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
        cols = conn.execute(
            text(
                """
                SELECT column_name, data_type
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'Employee'
                ORDER BY ordinal_position
                """
            )
        ).fetchall()
        print("Employee columns", len(cols))
        for name, dtype in cols:
            marker = " <<" if "mail" in name.lower() or "email" in name.lower() else ""
            print(f"  {name}: {dtype}{marker}")

        email_cols = conn.execute(
            text(
                """
                SELECT table_name, column_name, data_type
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND (
                    column_name ILIKE '%email%'
                    OR column_name ILIKE '%mail%'
                  )
                ORDER BY 1, 2
                """
            )
        ).fetchall()
        print("public email-like columns", len(email_cols))
        for table, col, dtype in email_cols:
            print(f"  {table}.{col}: {dtype}")

        for table in ("Employee", "User", "Person", "Account", "AspNetUsers"):
            row = conn.execute(
                text(
                    """
                    SELECT
                      to_regclass(:reg) IS NOT NULL AS exists,
                      CASE
                        WHEN to_regclass(:reg) IS NOT NULL
                        THEN has_table_privilege(current_user, :reg, 'SELECT')
                        ELSE false
                      END AS can_select
                    """
                ),
                {"reg": f'public."{table}"'},
            ).mappings().one()
            print(f"priv {table}: exists={row['exists']} select={row['can_select']}")

        # Counts only if email column exists on Employee
        emp_email = [c for c, _ in cols if c.lower() in {"email", "emailaddress", "workemail"}]
        if emp_email:
            col = emp_email[0]
            stats = conn.execute(
                text(
                    f"""
                    SELECT
                      count(*)::int AS total,
                      count(*) FILTER (
                        WHERE NULLIF(BTRIM("{col}"), '') IS NOT NULL
                      )::int AS with_email,
                      count(*) FILTER (
                        WHERE NULLIF(BTRIM("{col}"), '') IS NULL
                      )::int AS without_email
                    FROM "Employee"
                    """
                )
            ).mappings().one()
            print("Employee email stats", dict(stats))


if __name__ == "__main__":
    main()
