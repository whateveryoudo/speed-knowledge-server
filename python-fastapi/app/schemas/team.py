from app.common.enums import TeamMemberRole
from pydantic import BaseModel, Field
from app.common.enums.team import TeamVisibility
from typing import Optional, List
from datetime import datetime


class TeamBase(BaseModel):
    name:str = Field(..., min_length=2, max_length=30, description="团队名称")
    description: Optional[str] = Field(None, description="团队简介")
    icon: Optional[str] = Field(None, description="团队图标")
    visibility: TeamVisibility = Field(..., description="团队可见性")
    owner_id: int = Field(..., description="团队所有者ID")
    space_id: str = Field(..., description="所属空间ID")
    slug: str = Field(..., description="团队标识")


class TeamCreate(BaseModel):
    space_id: str = Field(..., description="所属空间ID")
    icon: Optional[str] = Field(None, description="团队图标")
    description: Optional[str] = Field(None, description="团队简介")
    visibility: TeamVisibility = Field(..., description="团队可见性")
    name: str = Field(..., min_length=2, max_length=30, description="团队名称")
    members: Optional[List[int]] = Field(None, description="团队成员ID列表")

class TeamUpdate(TeamBase):
    name: Optional[str] = Field(
        None, min_length=2, max_length=30, description="团队名称"
    )
    icon: Optional[str] = Field(None, description="团队图标")
    description: Optional[str] = Field(None, description="团队简介")


class TeamResponse(TeamBase):
    id: str = Field(..., description="团队ID")
    is_default: bool = Field(default=False, description="是否为默认团队（个人花园）")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")

    class Config:
        from_attributes = True


class TeamListItemResponse(TeamResponse):
    """团队列表卡片项响应"""
    member_count: int = Field(..., description="团队成员数")
    knowledge_count: int = Field(..., description="团队知识库数")
    my_role:Optional[TeamMemberRole] = Field(None, description="我在团队中的角色")
    is_joined:Optional[bool] = Field(None, description="我是否已加入团队")
    is_pinned: bool = Field(default=False, description="是否已设为常用")
    
class TeamDetailResponse(TeamResponse):
    member_count:int = Field(..., description="团队成员数")
    knowledge_count:int = Field(..., description="团队知识库数")
    my_role:Optional[TeamMemberRole] = Field(None, description="我在团队中的角色")
    
        