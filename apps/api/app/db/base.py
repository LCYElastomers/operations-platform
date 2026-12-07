import uuid

from sqlalchemy import ForeignKey, MetaData, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Deterministic constraint names keep Alembic autogenerate diffs stable.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


# PostgreSQL schemas owned by this application (used by Alembic autogenerate).
MANAGED_SCHEMAS = frozenset({"core", "quality", "safety", "notifications", "documents"})

# Alembic records the applied revision in core.alembic_version. The schema must
# already exist; the application role has no CREATE privilege on public.
ALEMBIC_VERSION_SCHEMA = "core"
ALEMBIC_VERSION_TABLE = "alembic_version"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def user_link() -> Mapped[uuid.UUID | None]:
    """An optional link to a platform user (core.users). Users are never deleted."""
    return mapped_column(Uuid, ForeignKey("core.users.id", ondelete="RESTRICT"), index=True)
