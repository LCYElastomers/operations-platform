"""Extra DEV validation: register listing + review PDF for the seeded dataset."""

from __future__ import annotations

import datetime as dt
import os
import sys
from urllib.parse import unquote, urlparse

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.documents.models import ControlledDocument, DocumentReview
from app.documents.register_service import list_controlled_documents
from app.documents.review_pdf import render_review_pdf
from app.documents.review_service import _names_for_reviews

ALLOWED = {"operations_platform_dev", "operations_platform_test"}


def main() -> int:
    url = os.environ.get("DATABASE_URL", "")
    parsed = urlparse(url)
    db_name = unquote((parsed.path or "").lstrip("/"))
    if db_name not in ALLOWED:
        print(f"REFUSED: {db_name}", file=sys.stderr)
        return 2

    engine = create_engine(url)
    maker = sessionmaker(bind=engine, expire_on_commit=False)
    with maker() as db:
        seed_docs = list(
            db.scalars(
                select(ControlledDocument).where(
                    ControlledDocument.source_id.like("dev-docctrl-seed:%")
                )
            )
        )
        listing = list_controlled_documents(db)
        register_ids = {row.id for row in listing.documents}
        seed_active_ids = {row.id for row in seed_docs if row.status == "active"}
        missing_ids = sorted(seed_active_ids - register_ids)
        print(
            f"register_total={len(listing.documents)} "
            f"seed_active={len(seed_active_ids)} seed_total={len(seed_docs)}"
        )
        if missing_ids:
            print(f"REFUSED: register missing seed ids {missing_ids}", file=sys.stderr)
            return 1

        completed = db.scalar(
            select(DocumentReview).where(
                DocumentReview.general_findings.contains(
                    "[DEV-SEED-REVIEW:completed-no-change]"
                )
            )
        )
        changes = db.scalar(
            select(DocumentReview).where(
                DocumentReview.general_findings.contains(
                    "[DEV-SEED-REVIEW:changes-required]"
                )
            )
        )
        awaiting = db.scalar(
            select(DocumentReview).where(
                DocumentReview.general_findings.contains(
                    "[DEV-SEED-REVIEW:awaiting-approval]"
                )
            )
        )
        if completed is None or changes is None or awaiting is None:
            print("REFUSED: expected review cycles missing", file=sys.stderr)
            return 1

        loaded = db.get(DocumentReview, completed.id)
        if loaded is None:
            print("REFUSED: completed review disappeared", file=sys.stderr)
            return 1
        names = _names_for_reviews(db, [loaded])
        for pdf_type in ("review-sheet", "change-form", "packet"):
            result = render_review_pdf(loaded, pdf_type, names=names)
            print(f"pdf_{pdf_type}_bytes={len(result.body)} name={result.filename}")
            if not result.body.startswith(b"%PDF") or len(result.body) < 800:
                print(f"REFUSED: bad PDF for {pdf_type}", file=sys.stderr)
                return 1

        print(
            "reviews "
            f"completed={completed.status}/{completed.outcome} "
            f"changes={changes.status} awaiting={awaiting.status}"
        )
        print("extras_validate OK")
        print(f"checked_at={dt.datetime.now(dt.UTC).isoformat()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
