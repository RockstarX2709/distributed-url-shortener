"""Initial production schema with users, settings, api keys, url mappings, click analytics, and Base62 sequence.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-29 17:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS short_code_id_seq START WITH 1000000 INCREMENT BY 1")

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="user"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_users_id", "users", ["id"])
    op.create_index("ix_users_username", "users", ["username"], unique=True)
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "user_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("default_redirect_type", sa.Integer(), nullable=False, server_default="307"),
        sa.Column("default_expiration_minutes", sa.Integer(), nullable=True),
        sa.Column("analytics_retention_days", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="UTC"),
        sa.Column("email_notifications", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_user_settings_id", "user_settings", ["id"])

    op.create_table(
        "api_keys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("key_prefix", sa.String(length=24), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "scopes",
            sa.String(length=255),
            nullable=False,
            server_default="urls:read,urls:write,analytics:read",
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_api_keys_id", "api_keys", ["id"])
    op.create_index("ix_api_keys_user_id", "api_keys", ["user_id"])
    op.create_index("ix_api_keys_key_prefix", "api_keys", ["key_prefix"])
    op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"], unique=True)

    op.create_table(
        "url_mappings",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("long_url", sa.Text(), nullable=False),
        sa.Column("short_code", sa.String(length=64), nullable=False),
        sa.Column("is_custom_alias", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("redirect_type", sa.Integer(), nullable=False, server_default="307"),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("click_count", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("last_clicked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_url_mappings_id", "url_mappings", ["id"])
    op.create_index("ix_url_mappings_short_code", "url_mappings", ["short_code"])
    op.create_index("ix_url_mappings_created_by", "url_mappings", ["created_by"])
    op.create_index("ix_url_mappings_expires_at", "url_mappings", ["expires_at"])
    op.create_index("ix_url_mappings_is_active", "url_mappings", ["is_active"])
    op.create_index("ix_url_mappings_created_at", "url_mappings", ["created_at"])
    op.create_index("ix_url_mappings_deleted_at", "url_mappings", ["deleted_at"])
    op.create_index(
        "uq_url_mappings_active_short_code",
        "url_mappings",
        ["short_code"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index("ix_url_mappings_user_created", "url_mappings", ["created_by", "created_at"])
    op.create_index("ix_url_mappings_active_expires", "url_mappings", ["is_active", "expires_at"])

    op.create_table(
        "click_analytics",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column(
            "url_map_id",
            sa.BigInteger(),
            sa.ForeignKey("url_mappings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "clicked_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("visitor_hash", sa.String(length=64), nullable=False),
        sa.Column("referrer_domain", sa.String(length=255), nullable=True),
        sa.Column("referrer_raw", sa.String(length=512), nullable=True),
        sa.Column("device_category", sa.String(length=32), nullable=False, server_default="Other"),
        sa.Column("browser_category", sa.String(length=64), nullable=False, server_default="Other"),
        sa.Column("os_category", sa.String(length=64), nullable=False, server_default="Other"),
        sa.Column("country_code", sa.String(length=8), nullable=True),
    )
    op.create_index("ix_click_analytics_id", "click_analytics", ["id"])
    op.create_index("ix_click_analytics_event_id", "click_analytics", ["event_id"], unique=True)
    op.create_index("ix_click_analytics_url_map_id", "click_analytics", ["url_map_id"])
    op.create_index("ix_click_analytics_clicked_at", "click_analytics", ["clicked_at"])
    op.create_index(
        "ix_click_analytics_url_clicked", "click_analytics", ["url_map_id", "clicked_at"]
    )
    op.create_index(
        "ix_click_analytics_url_visitor", "click_analytics", ["url_map_id", "visitor_hash"]
    )


def downgrade() -> None:
    op.drop_table("click_analytics")
    op.drop_table("url_mappings")
    op.drop_table("api_keys")
    op.drop_table("user_settings")
    op.drop_table("users")
    op.execute("DROP SEQUENCE IF EXISTS short_code_id_seq")
