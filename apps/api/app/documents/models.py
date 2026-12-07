"""Document Control ORM models.

DOCCTRL-010 created the department catalog. DOCCTRL-020 adds optional
description for administration. Controlled documents and review cycles arrive
in later packages.
"""

import datetime as dt

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Identity,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.documents.reference import DEPARTMENT_CODE_PATTERN, MAX_DEPARTMENT_DESCRIPTION

DOCUMENTS_SCHEMA = "documents"


class Department(Base):
    """Owning department for controlled documents.

    Rows are never hard-deleted while history may reference them; deactivate
    with ``active=false`` instead. Codes are immutable after create. New
    departments can be added later without schema changes.
    """

    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint("code"),
        CheckConstraint(f"code ~ '{DEPARTMENT_CODE_PATTERN}'", name="code"),
        CheckConstraint(
            "name = btrim(name) AND name <> '' AND char_length(name) <= 200",
            name="name",
        ),
        CheckConstraint(
            "description IS NULL OR ("
            "description = btrim(description) AND description <> '' "
            f"AND char_length(description) <= {MAX_DEPARTMENT_DESCRIPTION})",
            name="description",
        ),
        CheckConstraint("display_order >= 0", name="display_order"),
        {"schema": DOCUMENTS_SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str] = mapped_column(Text, nullable=False)
