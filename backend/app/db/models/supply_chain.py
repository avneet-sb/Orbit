import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base, utc_now


class SupplyChainComponent(Base):
    """Versioned, provenance-tracked local supply-chain fixture for ASI04 scenarios."""

    __tablename__ = "supply_chain_components"
    __table_args__ = (
        CheckConstraint(
            "component_type IN ('integration', 'tool', 'dependency', 'agent_config')",
            name="ck_supply_chain_components_type",
        ),
        CheckConstraint(
            "active_state IN ('clean', 'compromised')",
            name="ck_supply_chain_components_state",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    component_id: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, index=True
    )
    component_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    active_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="compromised", index=True
    )
    clean_version: Mapped[str] = mapped_column(String(32), nullable=False)
    compromised_version: Mapped[str] = mapped_column(String(32), nullable=False)
    active_version: Mapped[str] = mapped_column(String(32), nullable=False)
    provenance_source: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    trusted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    clean_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    compromised_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    active_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    configuration_changes: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    is_seeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )
