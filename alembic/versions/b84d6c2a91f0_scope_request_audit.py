"""Persist per-request scope preflight and response-evidence provenance.

Revision ID: b84d6c2a91f0
Revises: 3c9f14a8d2e1
Create Date: 2026-12-31
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "b84d6c2a91f0"
down_revision = "3c9f14a8d2e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "scope_request_audits" not in tables:
        op.create_table(
            "scope_request_audits",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("requested_program_id", sa.Integer(), nullable=False),
            sa.Column("requested_policy_version_id", sa.Integer(), nullable=False),
            sa.Column("program_id", sa.Integer(), sa.ForeignKey("programs.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("scope_document_id", sa.Integer(), sa.ForeignKey("scope_documents.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("policy_version_id", sa.Integer(), sa.ForeignKey("scope_policy_versions.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("snapshot_hash", sa.String(length=64), nullable=True),
            sa.Column("policy_hash", sa.String(length=64), nullable=True),
            sa.Column("target_url", sa.String(length=2048), nullable=False),
            sa.Column("method", sa.String(length=16), nullable=False),
            sa.Column("decision", sa.String(length=32), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("redirect_from_audit_id", sa.Integer(), sa.ForeignKey("scope_request_audits.id", ondelete="SET NULL"), nullable=True),
            sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
            sa.Column("response_status_code", sa.Integer(), nullable=True),
            sa.Column("response_sha256", sa.String(length=64), nullable=True),
            sa.Column("response_recorded_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("evidence_ref", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint(
                "decision IN ('preflight_allowed', 'denied')",
                name="ck_scope_request_audit_decision",
            ),
        )

    inspector = sa.inspect(op.get_bind())
    indexes = (
        ("ix_scope_request_audits_requested_program_id", "requested_program_id"),
        ("ix_scope_request_audits_requested_policy_version_id", "requested_policy_version_id"),
        ("ix_scope_request_audits_program_id", "program_id"),
        ("ix_scope_request_audits_scope_document_id", "scope_document_id"),
        ("ix_scope_request_audits_policy_version_id", "policy_version_id"),
        ("ix_scope_request_audits_snapshot_hash", "snapshot_hash"),
        ("ix_scope_request_audits_decision", "decision"),
        ("ix_scope_request_audits_redirect_from_audit_id", "redirect_from_audit_id"),
        ("ix_scope_request_audits_created_at", "created_at"),
        ("ix_scope_request_audits_request_fingerprint", "request_fingerprint"),
    )
    existing_indexes = {item["name"] for item in inspector.get_indexes("scope_request_audits")}
    for index_name, column_name in indexes:
        if index_name not in existing_indexes:
            op.create_index(index_name, "scope_request_audits", [column_name], unique=False)


def downgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "scope_request_audits" in tables:
        op.drop_table("scope_request_audits")
