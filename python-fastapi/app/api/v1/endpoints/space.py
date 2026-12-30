from app.services.org_permission_service import OrgPermissionService
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from app.services.space_service import SpaceService
from app.services.knowledge_group_service import KnowledgeGroupService
from app.schemas.knowledge_group import KnowledgeGroupResponse, KnowledgeGroupCreate
from app.schemas.space import SpaceCreate, SpaceUpdate, SpaceResponse, SpaceMemberPermissionSettings, SpaceMemberPermissionSettingsUpdate

from app.core.deps import get_db, get_current_user, get_space_by_host, get_current_space
from app.services.space_member_service import SpaceMemberService
from app.services.permission_ability_service import PermissionAbilityService
from app.services.permission_service import PermissionService
from app.models.user import User
from app.models.space import Space
from app.common.enums import SpaceType, KnowledgeScopeType, SpaceMemberRole, OrgType, SpaceAbility
from typing import Optional

router = APIRouter()



@router.post("/", response_model=SpaceResponse)
def create_space(
    space_create: SpaceCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return SpaceService(db).create_space(space_create=space_create, owner_id=user.id)


@router.get("/list", response_model=list[SpaceResponse])
def list_my_spaces(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return SpaceService(db).list_spaces_by_user_id(user.id)


@router.get("/by_domain/{space_domain}", response_model=SpaceResponse)
def get_space_by_domain(space_domain: str, db: Session = Depends(get_db)):
    """根据域名获取空间（子域名访问）"""
    row = SpaceService(db).get_space_by_domain(space_domain)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="空间不存在")
    return row


@router.get("/current/access", response_model=SpaceResponse)
def space_access(
    space: Space = Depends(get_space_by_host),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """校验当前用户是否可以访问该空间（前端layout使用）"""
    current_role = None
    if space.type == SpaceType.ORGANIZATION.value:
        member = SpaceMemberService(db).get_member_by_user_id(
            space_id=space.id, user_id=current_user.id
        )
        if member is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="你不是该空间成员，可联系空间管理员添加",
            )
        current_role = member.role   
    elif space.owner_id == current_user.id:
        # 个人空间
        current_role = SpaceMemberRole.OWNER   
    space.current_role = current_role
    return space


@router.get("/", response_model=SpaceResponse | None)
def get_my_space(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    space = SpaceService(db).get_my_space(user.id)
    if space is None:
        return None
    return space


@router.put("/{space_domain}", response_model=SpaceUpdate)
def update_space(space_domain: str, space: SpaceUpdate, db: Session = Depends(get_db)):
    return SpaceService(db).update_space(space)


@router.get("/check-domain-available", response_model=bool)
def check_domain_available(domain: str, db: Session = Depends(get_db)) -> bool:
    if not SpaceService(db).check_domain_avaliable(domain):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="域名已被使用")
    return True


@router.get("/groups", response_model=list[KnowledgeGroupResponse])
def get_space_group_detail(
    keyword: Optional[str] = Query(None, description="搜索关键词"),
    space: Space = Depends(get_current_space),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取空间公共区带知识库的分组列表"""
    return KnowledgeGroupService(db).get_list_with_knowledge(
        user_id=user.id,
        scope_id=space.id,
        scope_type=KnowledgeScopeType.SPACE,
        keyword=keyword,
    )


@router.post(
    "/groups/create",
    response_model=KnowledgeGroupResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_space_group(
    space: Space = Depends(get_current_space),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """指定团队下创建分组"""
    return KnowledgeGroupService(db).create(
        KnowledgeGroupCreate(
            group_name="新建分组",
            scope_type=KnowledgeScopeType.SPACE.value,
            scope_id=space.id,
            order_index=0,
            is_default=False,
        ),
        user.id,
    )

@router.get("/current/permission-settings", response_model=SpaceMemberPermissionSettings)
def get_space_permission_settings(
    space:Space = Depends(get_current_space),
    db:Session = Depends(get_db),
    current_user:User = Depends(get_current_user),
):
    """获取当前空间的成员权限设置"""
    OrgPermissionService(db).ensure_org_admin(
        org_type=OrgType.SPACE,org_id=space.id,user_id=current_user.id
    )
    abilities = PermissionService(db).get_space_role_abilities(
        space_id=space.id,
        role=SpaceMemberRole.MEMBER
    )
    return SpaceMemberPermissionSettings(
        allow_external_invite_via_link=abilities.get(SpaceAbility.INVITE_EXTERNAL_VIA_LINK, False),
        allow_member_create_team=abilities.get(SpaceAbility.CREATE_TEAM, True),
    )

@router.patch("/current/permission-settings", response_model=Optional[bool])
def update_space_permission_settings(
    payload: SpaceMemberPermissionSettingsUpdate,
    space:Space = Depends(get_current_space),
    db:Session = Depends(get_db),
    current_user:User = Depends(get_current_user),
):
    """更新当前空间的成员权限设置"""
    OrgPermissionService(db).ensure_org_admin(
        org_type=OrgType.SPACE,org_id=space.id,user_id=current_user.id
    )
    updates:dict[SpaceAbility, bool] = {}
    if payload.allow_external_invite_via_link is not None:
        updates[SpaceAbility.INVITE_EXTERNAL_VIA_LINK] = payload.allow_external_invite_via_link
    if payload.allow_member_create_team is not None:
        updates[SpaceAbility.CREATE_TEAM] = payload.allow_member_create_team
    PermissionAbilityService(db).update_space_member_abilities(
        space=space,
        updates=updates
    )
    db.commit()        
    return True     