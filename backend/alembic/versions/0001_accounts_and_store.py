"""Create accounts, sessions, and demo store orders."""

import sqlalchemy as sa
from alembic import op


revision = "0001_accounts_and_store"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("workshop_name", sa.String(120)),
        sa.Column("reject_reason", sa.String(500)),
        sa.CheckConstraint("role IN ('buyer', 'artisan', 'admin')", name="user_role"),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'rejected')", name="user_status"
        ),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_table(
        "login_windows",
        sa.Column("client", sa.String(45), primary_key=True),
        sa.Column("started_at", sa.BigInteger(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )
    op.create_table(
        "store_checkouts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("buyer_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("quote", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
        sa.Column("verification_attempts", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "buyer_id", "request_id", name="store_checkouts_buyer_request"
        ),
        sa.CheckConstraint(
            "status IN ('awaiting_verification', 'confirmed')", name="checkout_status"
        ),
    )
    op.create_index("ix_store_checkouts_buyer_id", "store_checkouts", ["buyer_id"])


def downgrade():
    op.drop_table("store_checkouts")
    op.drop_table("login_windows")
    op.drop_table("auth_sessions")
    op.drop_table("users")
