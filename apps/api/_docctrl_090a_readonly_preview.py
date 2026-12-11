"""DOCCTRL-090A read-only OperatorHub SOP preview assessment.

SELECT-only against operator_exam. Compares to operations_platform_dev.
Never writes to either database. Never connects to operations_platform.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from dotenv import dotenv_values, load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

from app.core.config import get_settings

OPS_ROOT = Path(__file__).resolve().parents[2]
OPSEXAM_ENV = Path(r"C:\Cursor Projects\LCY Apps\opsexam\.env")
HTTPS_RE = re.compile(r"^https://", re.I)


def _strip_prisma_schema(url: str) -> str:
    """Prisma URLs may include ?schema=public; psycopg rejects that option."""
    u = make_url(url)
    query = dict(u.query)
    query.pop("schema", None)
    cleaned = URL.create(
        drivername=u.drivername if u.drivername.startswith("postgresql") else "postgresql+psycopg",
        username=u.username,
        password=u.password,
        host=u.host,
        port=u.port,
        database=u.database,
        query=query,
    )
    # Force SQLAlchemy/psycopg driver if Prisma used plain postgresql://
    if cleaned.drivername == "postgresql":
        cleaned = cleaned.set(drivername="postgresql+psycopg")
    return cleaned.render_as_string(hide_password=False)


def _must_be_operator_exam(url: str) -> URL:
    u = make_url(url)
    assert u.host == "192.168.50.12", f"unexpected OperatorHub host {u.host}"
    assert u.database == "operator_exam", f"refusing non-operator_exam db {u.database!r}"
    assert u.database != "operations_platform"
    assert u.database != "operations_platform_dev"
    return u


def _must_be_dev(url: str) -> URL:
    u = make_url(url)
    assert u.host == "192.168.50.12", f"unexpected DEV host {u.host}"
    assert u.database == "operations_platform_dev", f"refusing non-dev db {u.database!r}"
    assert u.database != "operations_platform"
    return u


def _table_privileges(connection, table: str) -> set[str]:
    rows = connection.execute(
        text(
            """
            SELECT privilege_type
            FROM information_schema.role_table_grants
            WHERE table_schema = 'public'
              AND table_name = :table
              AND grantee = current_user
            """
        ),
        {"table": table},
    ).scalars()
    return set(rows)


def main() -> int:
    if not OPSEXAM_ENV.is_file():
        print("MISSING_OPSEXAM_ENV", file=sys.stderr)
        return 2

    oh_values = dotenv_values(OPSEXAM_ENV)
    oh_url = oh_values.get("DATABASE_URL")
    if not oh_url:
        print("MISSING_OPERATORHUB_DATABASE_URL", file=sys.stderr)
        return 2

    oh = _must_be_operator_exam(oh_url)
    print("SOURCE host", oh.host)
    print("SOURCE db", oh.database)
    print("SOURCE user", oh.username)

    load_dotenv(OPS_ROOT / ".env", override=True)
    get_settings.cache_clear()
    dest_url = get_settings().database_url.get_secret_value()
    dest = _must_be_dev(dest_url)
    print("DEST host", dest.host)
    print("DEST db", dest.database)
    print("DEST user", dest.username)

    source_connect_url = _strip_prisma_schema(oh_url)
    source_engine = create_engine(source_connect_url)
    dest_engine = create_engine(dest_url)

    report: dict = {
        "source": {
            "host": oh.host,
            "database": oh.database,
            "user": oh.username,
        },
        "destination": {
            "host": dest.host,
            "database": dest.database,
            "user": dest.username,
        },
    }

    try:
        with source_engine.connect() as src:
            # Identity + privilege check (read-only posture assessment).
            who = src.execute(text("select current_user, current_database()")).one()
            print("SOURCE current_user", who[0], "current_database", who[1])
            assert who[1] == "operator_exam"
            privs = _table_privileges(src, "Sop")
            report["source"]["sop_privileges"] = sorted(privs)
            write_privs = privs & {"INSERT", "UPDATE", "DELETE", "TRUNCATE", "TRIGGER", "REFERENCES"}
            report["source"]["has_write_privileges_on_Sop"] = bool(write_privs)
            if write_privs:
                print(
                    "WARNING: source role has write privileges on \"Sop\":",
                    sorted(write_privs),
                )
                print(
                    "Assessment continues with SELECT-only statements; "
                    "a dedicated SELECT-only role is still required before connector use."
                )

            total = src.execute(text('SELECT count(*) FROM "Sop"')).scalar()
            active = src.execute(
                text('SELECT count(*) FROM "Sop" WHERE "isActive" = true AND "isArchived" = false')
            ).scalar()
            archived = src.execute(
                text('SELECT count(*) FROM "Sop" WHERE "isArchived" = true')
            ).scalar()
            inactive = src.execute(
                text('SELECT count(*) FROM "Sop" WHERE "isActive" = false')
            ).scalar()
            report["sop_counts"] = {
                "total": int(total or 0),
                "active_not_archived": int(active or 0),
                "archived": int(archived or 0),
                "inactive_flag": int(inactive or 0),
            }

            columns = src.execute(
                text(
                    """
                    SELECT column_name, data_type, is_nullable
                    FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = 'Sop'
                    ORDER BY ordinal_position
                    """
                )
            ).mappings().all()
            report["sop_columns"] = [dict(row) for row in columns]

            rows = src.execute(
                text(
                    """
                    SELECT
                      s."id"::text AS id,
                      s."number",
                      s."title",
                      s."revision",
                      s."reviewFrequencyDays",
                      s."dueNext",
                      s."dateCompleted",
                      s."sharePointUrl",
                      s."documentPath",
                      s."isActive",
                      s."isArchived",
                      s."dataSource"::text AS data_source,
                      s."importedArea",
                      s."jobPosition",
                      coalesce(
                        (
                          SELECT string_agg(pa."code", ',' ORDER BY pa."code")
                          FROM "SopPlantArea" spa
                          JOIN "PlantArea" pa ON pa."id" = spa."plantAreaId"
                          WHERE spa."sopId" = s."id"
                        ),
                        ''
                      ) AS plant_area_codes
                    FROM "Sop" s
                    ORDER BY s."number"
                    """
                )
            ).mappings().all()
            sops = [dict(row) for row in rows]
            for row in sops:
                if row.get("dueNext") is not None:
                    row["dueNext"] = row["dueNext"].isoformat()
                if row.get("dateCompleted") is not None:
                    row["dateCompleted"] = row["dateCompleted"].isoformat()

            report["extracted_count"] = len(sops)

            # Data-quality flags (preview only; no invention/correction).
            exceptions: list[dict] = []
            for row in sops:
                issues: list[str] = []
                if not (row.get("title") or "").strip():
                    issues.append("missing_title")
                if not (row.get("revision") or "").strip():
                    issues.append("missing_revision")
                if row.get("reviewFrequencyDays") is None:
                    issues.append("missing_review_frequency")
                elif int(row["reviewFrequencyDays"]) < 1:
                    issues.append("invalid_review_frequency")
                if row.get("dueNext") is None:
                    issues.append("missing_due_next")
                url = (row.get("sharePointUrl") or row.get("documentPath") or "").strip()
                if not url:
                    issues.append("missing_sharepoint_url")
                elif not HTTPS_RE.match(url):
                    issues.append("sharepoint_url_not_https")
                if not row.get("plant_area_codes"):
                    issues.append("missing_plant_area")
                if issues:
                    exceptions.append(
                        {
                            "id": row["id"],
                            "number": row["number"],
                            "issues": issues,
                        }
                    )
            report["data_quality_exception_count"] = len(exceptions)
            report["data_quality_exception_issue_counts"] = dict(
                Counter(issue for item in exceptions for issue in item["issues"])
            )
            report["data_quality_exceptions_sample"] = exceptions[:40]

            # Number collisions inside OperatorHub (should be unique).
            number_counts = Counter((row["number"] or "").strip() for row in sops)
            report["operatorhub_duplicate_numbers"] = [
                {"number": number, "count": count}
                for number, count in number_counts.items()
                if number and count > 1
            ]

        with dest_engine.connect() as dst:
            who = dst.execute(text("select current_user, current_database()")).one()
            print("DEST current_user", who[0], "current_database", who[1])
            assert who[1] == "operations_platform_dev"

            prod = dst.execute(
                text(
                    """
                    SELECT id, code, name, active
                    FROM documents.departments
                    WHERE code = 'PROD'
                    """
                )
            ).mappings().first()
            report["destination_prod_department"] = dict(prod) if prod else None

            docs = dst.execute(
                text(
                    """
                    SELECT
                      d.id,
                      d.document_number,
                      d.document_number_key,
                      d.title,
                      d.revision,
                      d.status,
                      d.source,
                      d.source_id,
                      d.document_type,
                      dep.code AS department_code
                    FROM documents.controlled_documents d
                    JOIN documents.departments dep ON dep.id = d.department_id
                    ORDER BY d.document_number
                    """
                )
            ).mappings().all()
            dest_docs = [dict(row) for row in docs]
            report["destination_controlled_document_count"] = len(dest_docs)

            by_key: dict[str, list[dict]] = {}
            by_number_ci: dict[str, list[dict]] = {}
            by_source_id: dict[str, dict] = {}
            for doc in dest_docs:
                key = (doc.get("document_number_key") or "").strip()
                if key:
                    by_key.setdefault(key, []).append(doc)
                num = (doc.get("document_number") or "").strip().casefold()
                if num:
                    by_number_ci.setdefault(num, []).append(doc)
                sid = (doc.get("source_id") or "").strip()
                if sid:
                    by_source_id[sid] = doc

            def _normalize_number(value: str) -> str:
                return re.sub(r"\s+", " ", value.strip()).casefold()

            conflicts: list[dict] = []
            uuid_already: list[dict] = []
            for sop in sops:
                number = (sop.get("number") or "").strip()
                norm = _normalize_number(number)
                source_id = f"operatorhub:{sop['id']}"
                matched = []
                if source_id in by_source_id:
                    matched.append({"via": "source_id", "document": by_source_id[source_id]})
                    uuid_already.append(
                        {
                            "sop_id": sop["id"],
                            "number": number,
                            "document_id": by_source_id[source_id]["id"],
                        }
                    )
                # Match on normalized document number (casefold / whitespace).
                for doc in by_number_ci.get(norm, []):
                    matched.append({"via": "document_number", "document": doc})
                # Also try document_number_key style (collapsed) if present on dest.
                key_guess = re.sub(r"[^a-z0-9]+", "", norm)
                for docs_for_key in by_key.values():
                    for doc in docs_for_key:
                        dest_key = re.sub(
                            r"[^a-z0-9]+",
                            "",
                            (doc.get("document_number_key") or doc.get("document_number") or "")
                            .strip()
                            .casefold(),
                        )
                        if key_guess and dest_key == key_guess:
                            matched.append({"via": "document_number_key", "document": doc})
                # Deduplicate matched docs
                seen_ids: set[int] = set()
                unique_matches = []
                for item in matched:
                    doc_id = item["document"]["id"]
                    if doc_id in seen_ids:
                        continue
                    seen_ids.add(doc_id)
                    unique_matches.append(
                        {
                            "via": item["via"],
                            "document_id": doc_id,
                            "document_number": item["document"]["document_number"],
                            "department_code": item["document"]["department_code"],
                            "document_type": item["document"]["document_type"],
                            "source": item["document"]["source"],
                            "source_id": item["document"]["source_id"],
                            "status": item["document"]["status"],
                        }
                    )
                if unique_matches:
                    conflicts.append(
                        {
                            "sop_id": sop["id"],
                            "sop_number": number,
                            "sop_title": sop.get("title"),
                            "matches": unique_matches,
                        }
                    )

            report["duplicate_conflicts_count"] = len(conflicts)
            report["duplicate_conflicts_sample"] = conflicts[:50]
            report["existing_operatorhub_source_id_matches"] = uuid_already

            # Proposed field mapping (static, for the report).
            report["proposed_field_mapping"] = {
                "Sop.id": "controlled_documents.source_id = 'operatorhub:' || uuid; source='operatorhub'",
                "Sop.number": "controlled_documents.document_number",
                "Sop.title": "controlled_documents.title",
                "Sop.revision": "controlled_documents.revision (NULL/blank → exception; do not invent)",
                "Sop.reviewFrequencyDays": "controlled_documents.review_frequency_days + unit=days",
                "Sop.dueNext": "controlled_documents.due_next (date only; do not auto-correct)",
                "Sop.sharePointUrl|documentPath": "controlled_documents.sharepoint_url (HTTPS required)",
                "Sop.isArchived/isActive": "status archived|inactive|active mapping",
                "department": "documents.departments PROD (Production) — OperatorHub has no department",
                "SopPlantArea/PlantArea.code": "preserve as notes or future classification/plant-area metadata; not exam links",
                "SopReview / questions / exams": "OUT OF SCOPE — do not import",
            }

            report["import_readiness"] = {
                "preview_only": True,
                "execute_allowed": False,
                "blocking_issues": [],
                "warnings": [],
            }
            if write_privs:
                report["import_readiness"]["blocking_issues"].append(
                    "Source PostgreSQL role is not SELECT-only on \"Sop\"; provision a dedicated read-only account before connector enablement."
                )
            if not prod or not prod.get("active"):
                report["import_readiness"]["blocking_issues"].append(
                    "Destination PROD department missing or inactive."
                )
            if report["data_quality_exception_count"]:
                report["import_readiness"]["warnings"].append(
                    f"{report['data_quality_exception_count']} SOPs have data-quality exceptions requiring review before import."
                )
            if report["duplicate_conflicts_count"]:
                report["import_readiness"]["warnings"].append(
                    f"{report['duplicate_conflicts_count']} SOPs conflict with existing Document Control document numbers/source ids."
                )
            report["import_readiness"]["ready_for_execute"] = (
                len(report["import_readiness"]["blocking_issues"]) == 0
            )
            report["import_readiness"]["note"] = (
                "DOCCTRL-090A stops at preview/assessment. No records were imported."
            )

    finally:
        source_engine.dispose()
        dest_engine.dispose()

    out_path = Path(__file__).with_name("_docctrl_090a_preview_report.json")
    out_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print("REPORT", out_path)
    print("SOP_TOTAL", report["sop_counts"]["total"])
    print("EXCEPTIONS", report["data_quality_exception_count"])
    print("DUPLICATES", report["duplicate_conflicts_count"])
    print("SOURCE_HAS_WRITE_PRIVS", report["source"]["has_write_privileges_on_Sop"])
    print("READY_FOR_EXECUTE", report["import_readiness"]["ready_for_execute"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
