from pydantic import BaseModel, Field
from app.common.enums.space import SpaceType, SpaceMemberRole
from typing import Optional, Any
from datetime import datetime


class SpaceBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=50, description="空间名称")
    description: Optional[str] = Field(None, description="空间描述")
    domain: Optional[str] = Field(None, description="空间域名")
    type: SpaceType = Field(..., description="空间类型")
    owner_id: int = Field(..., description="空间所有者ID")
    contact_email: str = Field(..., description="空间联系邮箱")


class SpaceCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=50, description="空间名称")
    description: Optional[str] = Field(None, description="空间描述")
    domain: str = Field(..., description="空间域名")
    contact_email: str = Field(..., description="联系邮箱")


class SpaceUpdate(BaseModel):
    name: Optional[str] = Field(
        None, min_length=2, max_length=50, description="空间名称"
    )
    description: Optional[str] = Field(None, description="空间描述")
    icon: Optional[str] = Field(None, description="空间图标")

    contact_email: Optional[str] = Field(None, description="空间联系邮箱")


class SpaceResponse(SpaceBase):
    id: str = Field(..., description="空间ID")
    public_area_slug: Optional[str] = Field(None, description="公共区域slug")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    icon: Optional[Any] = Field(None, description="空间图标")
    current_role: Optional[SpaceMemberRole] = Field(None, description="用户在该空间的角色")
    class Config:
        from_attributes = True
        
class SpaceMemberPermissionSettings(BaseModel):
    allow_member_create_team: bool
    allow_external_invite_via_link: bool

class SpaceMemberPermissionSettingsUpdate(BaseModel):
    allow_member_create_team: Optional[bool] = Field(None, description="是否允许成员创建团队")
    allow_external_invite_via_link: Optional[bool] = Field(None, description="是否团队成员通过链接快速邀请外部人员")    