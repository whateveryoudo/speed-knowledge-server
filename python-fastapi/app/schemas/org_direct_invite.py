from pydantic import BaseModel, EmailStr, Field, ConfigDict
from typing import Optional
from datetime import datetime
from app.schemas.user import UserBrief

class OrgDirectInviteCreate(BaseModel):
    """创建定向邀请"""
    email: EmailStr = Field(..., description="被邀请人邮箱")
    role: str = Field(default="member", description="分配角色")
    department_id: Optional[str] = Field(default=None, description="分配的部门ID")

class OrgDirectInviteItem(BaseModel):
    """定向邀请列表项(用于列表展示)"""
    model_config =ConfigDict(from_attributes=True)
    id: str
    org_type: str
    org_id: str
    invitee_email: str
    invitee_user: Optional[UserBrief] = None
    inviter: Optional[UserBrief] = None
    role: str
    department_id: Optional[str] = None
    department_name: Optional[str] = None
    status: str
    is_expired: bool
    updated_at: datetime
    created_at: datetime

class OrgPendingCountsResponse(BaseModel):
    """组织成员顶部数字提醒（这里聚合了两个列表，用于成员顶部显示）"""
    direct_invite_count: int = Field(default=0, description="待加入的定向邀请数")
    join_request_count: int = Field(default=0, description="待审批的加入数")


class OrgDirectInviteResponse(BaseModel):
    """定向邀请响应"""
    model_config =ConfigDict(from_attributes=True)
    id: str
    org_type: str
    org_id: str
    invitee_email: str
    role: str
    department_id: Optional[str]
    status: str
    token: str
    created_at: datetime


