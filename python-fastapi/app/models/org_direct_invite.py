from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import String,Integer,DateTime,func, UniqueConstraint
from typing import Optional
from datetime import datetime
from app.db.base import Base
import uuid

class OrgDirectInvite(Base):
    """组织成员邀请(目前是邮箱)"""
    __tablename__ = "org_direct_invite"
    __table_args__ = (
        UniqueConstraint(
            "pending_key",
            name="uq_org_direct_invite_pending_key"
        ),
        {"comment": "组织成员定向邀请（等待加入）"}
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()), comment="主键ID")
    org_type:Mapped[str] = mapped_column(String(20), nullable=False, comment="组织类型：space - 空间，team-团队")
    org_id:Mapped[str] = mapped_column(String(36), nullable=False, index=True, comment="所属组织ID")
    invitee_email:Mapped[str] = mapped_column(String(100), nullable=False, comment="被邀请人的邮箱")
    invitee_user_id:Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True, comment="被邀请人的用户ID,如果已经是平台用户后，会直接绑定上")
    inviter_id:Mapped[int] = mapped_column(Integer, nullable=False, comment="邀请人ID")
    role:Mapped[str] = mapped_column(String(10), nullable=False, comment="邀请人类型")
    department_id:Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True, comment="邀请部门ID")
    token:Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="邀请码(以dir_开头，用于区分和普通链接邀请)")
    status:Mapped[str] = mapped_column(String(10), nullable=False, default="pending", comment="状态：pending-等待加入，accepted-已加入，canceled-已撤销，expired-已过期")
    # 并发幂等占位键：({org_type}:{org_id}:{email}，排队时有值，终态置 NULL)
    pending_key: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, comment="防重复防并发键，pending 时有值，非 pending 时置 NULL"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
        comment="创建时间",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
        server_onupdate=func.current_timestamp(),
        comment="更新时间",
    )
    # 关系
    inviter = relationship("User", primaryjoin="OrgDirectInvite.inviter_id == User.id", foreign_keys=[inviter_id])
    invitee = relationship("User", primaryjoin="OrgDirectInvite.invitee_user_id == User.id", foreign_keys=[invitee_user_id])
  