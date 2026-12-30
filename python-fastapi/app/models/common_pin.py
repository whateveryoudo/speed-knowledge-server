from datetime import datetime
import uuid
from sqlalchemy import Integer, String, ForeignKey, DateTime, func, UniqueConstraint, Index
from sqlalchemy.orm import relationship, Mapped, mapped_column
from app.db.base import Base


class CommonPin(Base):
    """常用 Pin 表（多态：支持知识库 / 团队）"""

    __tablename__ = "common_pin"

    __table_args__ = (
        UniqueConstraint(
            "user_id", "target_type", "target_id", name="uq_common_pin_user_target"
        ),
        Index("ix_common_pin_target", "target_type", "target_id"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        index=True,
        comment="主键",
    )
    target_type: Mapped[str] = mapped_column(
        String(20),
        index=True,
        nullable=False,
        comment="目标类型: knowledge/team",
    )
    target_id: Mapped[str] = mapped_column(
        String(36),
        index=True,
        nullable=False,
        comment="目标ID",
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("user.id"), index=True, nullable=False, comment="用户ID"
    )
    order_index: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False, comment="排序索引"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), nullable=True, comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), onupdate=func.now(), nullable=True, comment="更新时间"
    )

    user = relationship("User", back_populates="common_pins")
