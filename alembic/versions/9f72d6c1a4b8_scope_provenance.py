"""Persist provenance for imported bug-bounty scope snapshots and assets.

Revision ID: 9f72d6c1a4b8
Revises: 1c4268b181f5
Create Date: 2026-12-30
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "9f72d6c1a4b8"
down_revision = "1c4268b181f5"
branch_labels = None
depends_on = None


def _columns(table_name: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table_name not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def _indexes(table_name: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table_name not in inspector.get_table_names():
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def upgrade() -> None:
    """Add columns idempotently because older installations also use init_db()."""
    additions: dict[str, list[tuple[str, sa.types.TypeEngine, object | None]]] = {
        "programs": [
            ("scope_state", sa.String(length=32), sa.text("'unknown'")),
            ("scope_source", sa.String(length=32), None),
            ("provider_exclusions_text", sa.Text(), None),
        ],
        "scope_documents": [
            ("source_type", sa.String(length=32), sa.text("'manual'")),
            ("source_version", sa.String(length=128), None),
            ("scope_state", sa.String(length=32), sa.text("'unknown'")),
            ("is_complete", sa.Boolean(), sa.false()),
            ("source_updated_at", sa.DateTime(timezone=True), None),
        ],
        "assets": [
            ("scope_document_id", sa.Integer(), None),
            ("external_asset_id", sa.String(length=128), None),
            ("provider_in_scope", sa.Boolean(), None),
            ("eligible_for_bounty", sa.Boolean(), None),
            ("eligible_for_submission", sa.Boolean(), None),
            ("max_severity", sa.String(length=32), None),
            ("instruction", sa.Text(), None),
            ("group_name", sa.String(length=255), None),
            ("authorization_state", sa.String(length=32), sa.text("'unknown'")),
        ],
    }

    for table_name, columns in additions.items():
        existing = _columns(table_name)
        if not existing:
            continue
        for name, column_type, server_default in columns:
            if name in existing:
                continue
            kwargs = {"nullable": name not in {"scope_state", "source_type", "is_complete", "authorization_state"}}
            if server_default is not None:
                kwargs["server_default"] = server_default
            if table_name == "assets" and name == "scope_document_id":
                op.add_column(
                    table_name,
                    sa.Column(
                        name,
                        column_type,
                        sa.ForeignKey("scope_documents.id", ondelete="SET NULL"),
                        **kwargs,
                    ),
                )
            else:
                op.add_column(table_name, sa.Column(name, column_type, **kwargs))

    for table_name, index_name, column_name in (
        ("assets", "ix_assets_scope_document_id", "scope_document_id"),
        ("assets", "ix_assets_external_asset_id", "external_asset_id"),
    ):
        if table_name in sa.inspect(op.get_bind()).get_table_names() and index_name not in _indexes(table_name):
            op.create_index(index_name, table_name, [column_name], unique=False)


def downgrade() -> None:
    """Remove only the added indexes and columns."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "assets" in tables:
        for index_name in ("ix_assets_scope_document_id", "ix_assets_external_asset_id"):
            if index_name in _indexes("assets"):
                op.drop_index(index_name, table_name="assets")

    drop_order = {
        "assets": [
            "authorization_state",
            "group_name",
            "instruction",
            "max_severity",
            "eligible_for_submission",
            "eligible_for_bounty",
            "provider_in_scope",
            "external_asset_id",
            "scope_document_id",
        ],
        "scope_documents": [
            "source_updated_at",
            "is_complete",
            "scope_state",
            "source_version",
            "source_type",
        ],
        "programs": ["provider_exclusions_text", "scope_source", "scope_state"],
    }
    for table_name, columns in drop_order.items():
        if table_name not in tables:
            continue
        existing = _columns(table_name)
        for column_name in columns:
            if column_name in existing:
                op.drop_column(table_name, column_name)
