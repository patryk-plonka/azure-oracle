from __future__ import annotations

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    url: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    limitations: Mapped[list[Limitation]] = relationship(back_populates="source")


class Limitation(Base):
    __tablename__ = "limitations"
    __table_args__ = (
        CheckConstraint("btrim(quote) <> ''", name="ck_limitations_quote_not_blank"),
        CheckConstraint("btrim(confidence) <> ''", name="ck_limitations_confidence_not_blank"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("sources.id"), nullable=False)
    service: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    feature: Mapped[str | None] = mapped_column(Text)
    support_status: Mapped[str] = mapped_column(String(64), nullable=False)
    limitation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    condition: Mapped[str | None] = mapped_column(Text)
    details: Mapped[str | None] = mapped_column(Text)
    environment: Mapped[str | None] = mapped_column(String(255))
    region: Mapped[str | None] = mapped_column(String(255))
    sku_tier: Mapped[str | None] = mapped_column(String(255))
    auth_mode: Mapped[str | None] = mapped_column(String(255))
    network_mode: Mapped[str | None] = mapped_column(String(255))
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    workaround: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(String(32), nullable=False)
    first_seen: Mapped[date | None] = mapped_column(Date)
    last_seen: Mapped[date | None] = mapped_column(Date)
    verification_state: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    source: Mapped[Source] = relationship(back_populates="limitations")


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    github_id: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    login: Mapped[str] = mapped_column(String(255), nullable=False)
    eula_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    eula_version: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    licenses: Mapped[list[License]] = relationship(back_populates="user")
    tokens: Mapped[list[Token]] = relationship(back_populates="user")
    lifecycle_events: Mapped[list[LifecycleEvent]] = relationship(back_populates="user")
    auth_grants: Mapped[list[AuthGrant]] = relationship(back_populates="user")


class License(Base):
    __tablename__ = "licenses"
    # Declared to match migration 20260806_01 (one active license per user), so
    # autogenerate and `alembic check` see no drift. No migration needed.
    __table_args__ = (
        Index(
            "uq_licenses_active_user", "user_id", unique=True, postgresql_where=text("is_active")
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    license_type: Mapped[str] = mapped_column(String(32), nullable=False, default="demo")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship(back_populates="licenses")


class Token(Base):
    __tablename__ = "tokens"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    user: Mapped[User] = relationship(back_populates="tokens")


class LifecycleEvent(Base):
    __tablename__ = "lifecycle_events"
    __table_args__ = (
        CheckConstraint("btrim(event_type) <> ''", name="ck_lifecycle_events_type_not_blank"),
        CheckConstraint(
            "event_type IN ('eula_accepted', 'demo_license_assigned', 'token_created')",
            name="ck_lifecycle_events_type_allowed",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship(back_populates="lifecycle_events")


class AuthGrant(Base):
    __tablename__ = "auth_grants"
    __table_args__ = (
        CheckConstraint("btrim(purpose) <> ''", name="ck_auth_grants_purpose_not_blank"),
        CheckConstraint(
            "purpose IN ('onboarding', 'token_issuance')",
            name="ck_auth_grants_purpose_allowed",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    credential_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="auth_grants")


class OAuthState(Base):
    __tablename__ = "oauth_states"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    state_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
