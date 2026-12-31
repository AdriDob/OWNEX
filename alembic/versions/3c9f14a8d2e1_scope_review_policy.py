"""Persistent human scope reviews and immutable approved policy versions.

Revision ID: 3c9f14a8d2e1
Revises: 9f72d6c1a4b8
Create Date: 2026-12-31
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "3c9f14a8d2e1"
down_revision = "9f72d6c1a4b8"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table_name: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table_name not in inspector.get_table_names():
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def upgrade() -> None:
    tables = _tables()

    if "scope_review_decisions" not in tables:
        op.create_table(
            "scope_review_decisions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("program_id", sa.Integer(), sa.ForeignKey("programs.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("scope_document_id", sa.Integer(), sa.ForeignKey("scope_documents.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("asset_id", sa.Integer(), sa.ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
            sa.Column("decision", sa.String(length=16), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("reviewer_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("reviewer_username", sa.String(length=128), nullable=False),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint("decision IN ('include', 'exclude')", name="ck_scope_review_decision"),
        )

    decision_indexes = (
        ("ix_scope_review_decisions_program_id", "program_id"),
        ("ix_scope_review_decisions_scope_document_id", "scope_document_id"),
        ("ix_scope_review_decisions_asset_id", "asset_id"),
        ("ix_scope_review_decisions_snapshot_hash", "snapshot_hash"),
        ("ix_scope_review_decisions_reviewer_user_id", "reviewer_user_id"),
        ("ix_scope_review_decisions_reviewed_at", "reviewed_at"),
    )
    for index_name, column_name in decision_indexes:
        if index_name not in _indexes("scope_review_decisions"):
            op.create_index(index_name, "scope_review_decisions", [column_name], unique=False)

    tables = _tables()
    if "scope_policy_versions" not in tables:
        op.create_table(
            "scope_policy_versions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("program_id", sa.Integer(), sa.ForeignKey("programs.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("scope_document_id", sa.Integer(), sa.ForeignKey("scope_documents.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=32), server_default="approved_not_enforced", nullable=False),
            sa.Column("policy_json", sa.Text(), nullable=False),
            sa.Column("policy_hash", sa.String(length=64), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("created_by_username", sa.String(length=128), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("invalidation_reason", sa.Text(), nullable=True),
            sa.UniqueConstraint("program_id", "version", name="uq_scope_policy_program_version"),
            sa.CheckConstraint(
                "status IN ('approved_not_enforced', 'superseded', 'invalidated')",
                name="ck_scope_policy_status",
            ),
        )

    policy_indexes = (
        ("ix_scope_policy_versions_program_id", "program_id"),
        ("ix_scope_policy_versions_scope_document_id", "scope_document_id"),
        ("ix_scope_policy_versions_snapshot_hash", "snapshot_hash"),
        ("ix_scope_policy_versions_status", "status"),
        ("ix_scope_policy_versions_policy_hash", "policy_hash"),
        ("ix_scope_policy_versions_created_by_user_id", "created_by_user_id"),
    )
    for index_name, column_name in policy_indexes:
        if index_name not in _indexes("scope_policy_versions"):
            op.create_index(index_name, "scope_policy_versions", [column_name], unique=False)


def downgrade() -> None:
    if "scope_policy_versions" in _tables():
        op.drop_table("scope_policy_versions")
    if "scope_review_decisions" in _tables():
        op.drop_table("scope_review_decisions")
