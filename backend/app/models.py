from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    JSON,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('buyer', 'artisan', 'admin')", name="user_role"),
        CheckConstraint(
            "status IN ('pending', 'active', 'rejected')", name="user_status"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    workshop_name: Mapped[str | None] = mapped_column(String(120))
    reject_reason: Mapped[str | None] = mapped_column(String(500))


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[int] = mapped_column(BigInteger)


class LoginWindow(Base):
    __tablename__ = "login_windows"

    client: Mapped[str] = mapped_column(String(45), primary_key=True)
    started_at: Mapped[int] = mapped_column(BigInteger)
    attempts: Mapped[int]


class StoreCheckout(Base):
    __tablename__ = "store_checkouts"
    __table_args__ = (
        UniqueConstraint(
            "buyer_id", "request_id", name="store_checkouts_buyer_request"
        ),
        CheckConstraint(
            "status IN ('awaiting_verification', 'confirmed')", name="checkout_status"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    buyer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    request_id: Mapped[UUID]
    fingerprint: Mapped[str] = mapped_column(String(64))
    quote: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(24))
    expires_at: Mapped[int] = mapped_column(BigInteger)
    verification_attempts: Mapped[int]
