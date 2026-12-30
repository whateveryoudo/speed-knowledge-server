from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.team import TeamListItemResponse


class TeamCommonPinCreate(BaseModel):
    team_id: str = Field(..., description="团队ID")


class TeamCommonPinBase(BaseModel):
    id: str = Field(..., description="主键")
    team_id: str = Field(..., description="团队ID")
    user_id: int = Field(..., description="用户ID")
    order_index: int = Field(..., description="排序索引")


class TeamCommonPinResponse(TeamCommonPinBase):
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    team: TeamListItemResponse = Field(..., description="团队信息")

    model_config = ConfigDict(from_attributes=True)
