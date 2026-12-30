from app.services import team_service
from fastapi import APIRouter, Query, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import Optional
from app.services.team_service import TeamService
from app.schemas.team import TeamCreate, TeamUpdate, TeamResponse
from app.services.team_common_pin_service import TeamCommonPinService
from app.schemas.team_common_pin import TeamCommonPinCreate, TeamCommonPinResponse
from app.schemas.team_member import (
    TeamMemberBatchAdd,
    TeamMemberCreate,
    TeamMemberListResponse,
    TeamMemberQuery,
    TeamMemberResponse,
    TeamMemberRoleUpdate,
)
from app.services.team_member_service import TeamMemberService
from app.services.knowledge_group_service import KnowledgeGroupService

from app.schemas.knowledge_group import KnowledgeGroupResponse, KnowledgeGroupCreate
from app.core.deps import (
    get_current_space,
    get_current_team,
    get_current_user,
    get_db,
    require_team_admin,
)
from typing import List
from app.models.user import User
from app.models.space import Space
from app.models.team import Team
from app.schemas.team import TeamListItemResponse, TeamDetailResponse
from app.common.enums import KnowledgeScopeType

router = APIRouter()


@router.get(
    "/list", response_model=List[TeamListItemResponse], summary="获取当前空间下我加入的团队列表"
)
def get_team_list(
    space: Space = Depends(get_current_space),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return TeamService(db).get_my_teams_in_space(user_id=user.id, space_id=space.id)


@router.post("/member", response_model=TeamMemberResponse)
def add_member(member: TeamMemberCreate, db: Session = Depends(get_db)):
    return TeamMemberService(db).add_member(member)


@router.post("/", response_model=TeamResponse)
def create_team(
    team_create: TeamCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return TeamService(db).create_team(team_create=team_create, owner_id=user.id)


@router.post(
    "/common-pin/create",
    response_model=TeamCommonPinResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_team_common_pin(
    body: TeamCommonPinCreate,
    space: Space = Depends(get_current_space),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """设为常用团队"""
    return TeamCommonPinService(db).create(
        team_id=body.team_id, user_id=user.id, space_id=space.id
    )


@router.get("/common-pin/list", response_model=List[TeamCommonPinResponse])
def get_team_common_pin_list(
    space: Space = Depends(get_current_space),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取当前空间下常用团队列表"""
    return TeamCommonPinService(db).get_list_by_user_id(user.id, space_id=space.id)


@router.delete("/common-pin/{team_id}", response_model=bool)
def delete_team_common_pin(
    team_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """取消常用团队"""
    deleted = TeamCommonPinService(db).delete_by_team_id_and_user_id(team_id, user.id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="常用记录不存在")
    return True


@router.get("/{team_identifier}", response_model=TeamDetailResponse)
def get_team(
    team_identifier: str,
    space: Space = Depends(get_current_space),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return TeamService(db).get_team_by_identifier(
        identifier=team_identifier, space_id=space.id, user_id=user.id
    )


@router.put("/{team_id}", response_model=TeamResponse)
def update_team(team: TeamUpdate, db: Session = Depends(get_db)):
    return TeamService(db).update_team(team)


@router.get("/{identifier}/groups", response_model=list[KnowledgeGroupResponse])
def get_team_group_detail(
    identifier: str,
    keyword: Optional[str] = Query(None, description="搜索关键词"),
    space: Space = Depends(get_current_space),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取团队带知识库的分组列表"""
    team_service = TeamService(db)
    team = team_service.get_team_by_identifier(
        identifier=identifier, space_id=space.id, user_id=user.id
    )
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="团队不存在")
    return KnowledgeGroupService(db).get_list_with_knowledge(
        user_id=user.id,
        scope_id=team.id,
        scope_type=KnowledgeScopeType.TEAM,
        keyword=keyword,
    )


@router.get("/{identifier}/groups/simple", response_model=list[KnowledgeGroupResponse])
def get_team_group_simple(
    identifier: str,
    space: Space = Depends(get_current_space),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取团队的分组列表(轻量)"""
    team_service = TeamService(db)
    team = team_service.get_team_by_identifier(
        identifier=identifier, space_id=space.id, user_id=user.id
    )
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="团队不存在")
    return KnowledgeGroupService(db).get_list(
        scope_id=team.id,
        scope_type=KnowledgeScopeType.TEAM,
    )


@router.post(
    "/{identifier}/groups/create",
    response_model=KnowledgeGroupResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_team_group(
    identifier: str,
    space: Space = Depends(get_current_space),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """指定团队下创建分组"""
    team_service = TeamService(db)
    team = team_service.get_team_by_identifier(
        identifier=identifier, space_id=space.id, user_id=user.id
    )
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="团队不存在")
    return KnowledgeGroupService(db).create(
        KnowledgeGroupCreate(
            group_name="新建分组",
            scope_type=KnowledgeScopeType.TEAM.value,
            scope_id=team.id,
            order_index=0,
            is_default=False,
        ),
        user.id,
    )


@router.get("/{identifier}/members", response_model=TeamMemberListResponse)
def list_team_members(
    query_in: TeamMemberQuery = Depends(),
    team: Team = Depends(get_current_team),
    db: Session = Depends(get_db),
):
    """分页获取团队成员列表"""
    return TeamMemberService(db).list_members(
        team_id=team.id, space_id=team.space_id, query_in=query_in
    )


@router.post("/{identifier}/members/batch", response_model=bool)
def batch_add_team_members(
    data: TeamMemberBatchAdd,
    team: Team = Depends(require_team_admin),
    db: Session = Depends(get_db),
):
    """从空间通讯录批量添加团队成员"""
    TeamMemberService(db).batch_add_members(
        team_id=team.id, space_id=team.space_id, data=data
    )
    return True


@router.put("/{identifier}/members/{member_id}/role", response_model=TeamMemberResponse)
def update_team_member_role(
    member_id: str,
    data: TeamMemberRoleUpdate,
    team: Team = Depends(require_team_admin),
    db: Session = Depends(get_db),
):
    """修改团队成员角色"""
    return TeamMemberService(db).update_role(
        team_id=team.id, member_id=member_id, new_role=data.role
    )


@router.delete("/{identifier}/members/{member_id}", response_model=bool)
def remove_team_member(
    member_id: str,
    team: Team = Depends(get_current_team),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """移出团队成员或本人退出团队"""
    return TeamMemberService(db).remove_member(
        team_id=team.id, member_id=member_id, operator_user_id=user.id
    )
