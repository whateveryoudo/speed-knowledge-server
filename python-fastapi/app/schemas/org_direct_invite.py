from pydantic import BaseModel, EmailStr, Field
from typing import Optional
from datetime import datetime

class OrgDirectInviteCreate(BaseModel):
    """创建定向邀请"""
    email: EmailStr = Field(..., description="被邀请人邮箱")
    role: str = Field(default="member", description="分配角色")
    department_id: Optional[str] = Field(default=None, description="分配的部门ID")

class OrgDirectInviteResponse(BaseModel):
    """定向邀请响应"""
    id: str
    org_type: str
    org_id: str
    invitee_email: str
    role: str
    department_id: Optional[str]
    status: str
    token: str
    created_at: datetime

# 别名兼容
OrgMemberInviteCreate = OrgDirectInviteCreate
OrgMemberInviteResponse = OrgDirectInviteResponse

