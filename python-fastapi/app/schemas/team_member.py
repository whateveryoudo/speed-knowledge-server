from datetime import datetime
from typing import Optional
from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field
from app.common.enums.team import TeamMemberRole
from app.schemas.query import BasePaginationQuery
from app.schemas.response import PaginationResponse
from app.schemas.user import UserBrief


class TeamMemberBase(BaseModel):
    team_id: str = Field(..., description="所属团队ID")
    user_id: int = Field(..., description="用户ID")
    role: TeamMemberRole = Field(..., description="角色")


class TeamMemberCreate(TeamMemberBase):
    pass


class TeamMemberUpdate(TeamMemberBase):
    role: Optional[TeamMemberRole] = Field(None, description="角色")
    join_at: Optional[datetime] = Field(None, description="加入时间")


class TeamMemberResponse(TeamMemberBase):
    id: str = Field(..., description="团队成员ID")
    created_at: datetime = Field(default_factory=datetime.now, description="创建时间")
    updated_at: datetime = Field(default_factory=datetime.now, description="更新时间")

    model_config = ConfigDict(from_attributes=True)


class TeamMemberQuery(BasePaginationQuery):
    keyword: Optional[str] = Field(None, description="用户名/昵称")
    roles: list[TeamMemberRole] | None = Field(Query(None), description="角色过滤")


class TeamMemberBatchAdd(BaseModel):
    user_ids: list[int] = Field(default_factory=list, description="User IDs to add to the team")
    department_ids: list[str] = Field(
        default_factory=list,
        description="Department IDs whose active non-external members will be added",
    )
    role: TeamMemberRole = Field(default=TeamMemberRole.MEMBER, description="Target role")


class TeamMemberRoleUpdate(BaseModel):
    role: TeamMemberRole = Field(..., description="角色")


class TeamMemberItemResponse(BaseModel):
    id: str = Field(..., description="团队成员ID")
    user: UserBrief = Field(..., description="用户信息")
    role: TeamMemberRole = Field(..., description="角色")
    created_at: datetime = Field(..., description="创建时间")
    department_names: list[str] = Field(default_factory=list, description="所属部门名称集合")

    model_config = ConfigDict(from_attributes=True)


class TeamMemberListResponse(PaginationResponse[TeamMemberItemResponse]):
    pass
