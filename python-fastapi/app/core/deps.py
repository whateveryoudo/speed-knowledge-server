"""依赖注入"""

from app.common.enums import SpaceMemberRole, TeamMemberRole
from collections.abc import Sequence
from fastapi import Depends, HTTPException, status, Query, Request, Header
from typing import Generator, Optional
from app.db.session import SessionLocal
from sqlalchemy.orm.session import Session
from app.models.user import User
from app.core.security import get_session_user_id, verify_ticket
from app.services.user_service import UserService
from app.models.knowledge import Knowledge
from app.models.document import Document
from app.services.document_service import DocumentService
from app.services.knowledge_service import KnowledgeService
from app.services.permission_service import PermissionService
from app.services.space_service import SpaceService
from app.models.space import Space
from app.models.space_member import SpaceMember
from app.services.team_service import TeamService
from app.services.space_member_service import SpaceMemberService
from app.core.redis_client import get_redis
import redis
from app.models.team import Team
from app.common.enums import (
    CollaborateResourceType,
    SpaceType,
    KnowledgeAbility,
    DocumentAbility,
)
from app.core.config import settings
from app.common.utils import get_space_subdomain


def get_db() -> Generator:
    """_summary_: 获取数据库会话

    Yields:
        Generator: _description_
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


_CREDENTIALS_EXCEPTION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="未登录或会话已过期，请重新登录",
)


def _resolve_user_from_session(
    request: Request, db: Session, redis_client: redis.Redis
) -> Optional[User]:
    """Resolve user from the HttpOnly session cookie backed by Redis."""
    session_id = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not session_id:
        return None
    user_id = get_session_user_id(redis_client, session_id)
    if user_id is None:
        return None
    return UserService(db).get_by_id(user_id)


def get_optional_current_user(
    request: Request,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
) -> Optional[User]:
    """Get the current user from the session cookie if logged in."""
    return _resolve_user_from_session(request, db, redis_client)


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
) -> User:
    """Require an authenticated user via the HttpOnly session cookie."""
    user = _resolve_user_from_session(request, db, redis_client)
    if user is None:
        raise _CREDENTIALS_EXCEPTION
    return user


def get_current_user_from_onlyoffice_ticket(
    request: Request,
    attachment_id: str,
    ticket: Optional[str] = Query(None, description="Short-lived preview ticket"),
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
) -> User:
    """Authenticate attachment preview/download via session cookie or scoped OnlyOffice ticket."""
    user = _resolve_user_from_session(request, db, redis_client)
    if user is not None:
        return user

    if ticket:
        payload = verify_ticket(redis_client, "onlyoffice", ticket)
        if payload and payload.get("attachment_id") == attachment_id:
            ticket_user = UserService(db).get_by_id(int(payload["user_id"]))
            if ticket_user is not None:
                return ticket_user

    raise _CREDENTIALS_EXCEPTION


class VerifyDocumentPermission:
    """验证文档权限（strict，走 ability，不认公开只读）"""

    def __init__(self, ability_key: DocumentAbility):
        self.ability_key = ability_key

    def __call__(
        self,
        identifier: str,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> Document:
        return PermissionService(db).assert_document_ability(
            current_user.id, identifier, self.ability_key
        )


def get_document_or_403(
    identifier: str,
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> Document:
    """获取文档或返回403(这里改成了直接使用PermissionService的assert_document_readable方法，不仅仅通过权限值判断，考虑了公开的场景)"""
    return PermissionService(db).assert_document_readable(
        current_user.id if current_user is not None else None, identifier
    )


def get_knowledge_or_403(
    identifier: str,
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> Knowledge:
    """获取知识库或返回403(这里改成了直接使用PermissionService的assert_knowledge_readable方法，不仅仅通过权限值判断，考虑了公开的场景)"""
    return PermissionService(db).assert_knowledge_readable(
        current_user.id if current_user is not None else None, identifier
    )
def get_space_by_host(request: Request, db: Session = Depends(get_db)) -> Space:
    domain = get_space_subdomain(request.headers.get("host", ""))
    if not domain:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="空间不存在")
    return SpaceService(db).get_space_by_domain(domain)


class VerifyKnowledgePermission:
    """验证知识库权限"""

    def __init__(self, ability_key: Union[KnowledgeAbility, DocumentAbility]):
        self.ability_key = ability_key

    def __call__(
        self,
        identifier: str,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> Knowledge:
        """验证资源权限"""
        return PermissionService(db).assert_knowledge_ability(
            current_user.id, identifier, self.ability_key
        )


class RequireSpaceRole:
    """校验用户在当前空间的权限"""

    def __init__(self, allow_roles: Sequence[SpaceMemberRole] | SpaceMemberRole | None):
        self.allow_roles = allow_roles

    def __call__(
        self,
        space: Space = Depends(get_space_by_host),
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> SpaceMember:
        return SpaceMemberService(db).ensure_member_role(
            space_id=space.id,
            user_id=current_user.id,
            allow_roles=self.allow_roles,
        )


# 预设一些权限
# 只要是在职人员就行
get_current_space_member = RequireSpaceRole(allow_roles=None)

# 必须是拥有者/管理者（常用于 部门的管理deps）
require_space_admin = RequireSpaceRole(
    allow_roles=[SpaceMemberRole.ADMIN, SpaceMemberRole.OWNER]
)

require_space_owner = RequireSpaceRole(
    allow_roles=SpaceMemberRole.OWNER
)


# def Verify_knowledge_manage_permission(
#     identifier: str,
#     current_user: User = Depends(get_current_user),
#     db: Session = Depends(get_db),
# ) -> Knowledge:
#     """验证知识库管理权限"""
#     knowledge_service = KnowledgeService(db)
#     target_knowledge = knowledge_service.get_by_id_or_slug(identifier)
#     if not target_knowledge:
#         raise HTTPException(
#             status_code=status.HTTP_404_NOT_FOUND, detail="知识库不存在"
#         )

#     permission_service = PermissionService(db)
#     if not permission_service.can_manage_knowledge(
#         current_user.id, target_knowledge.id
#     ):
#         raise HTTPException(
#             status_code=status.HTTP_403_FORBIDDEN, detail="你无权管理此知识库"
#         )
#     return target_knowledge


def assert_org_space_member(
    *,
    db: Session = Depends(get_db),
    user_id: int,
    host: str,
) -> None:
    domain = get_space_subdomain(host)
    if not domain:
        return
    space_service = SpaceService(db)
    space = space_service.get_space_by_domain(domain)
    if not space:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="空间不存在")
    if getattr(space.type, "value", space.type) != SpaceType.ORGANIZATION.value:
        return
    space_member_service = SpaceMemberService(db)
    if (
        space_member_service.get_member_by_user_id(space_id=space.id, user_id=user_id)
        is None
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="你不是该空间成员，可联系空间管理员添加",
        )




def get_current_space(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """获取当前空间"""
    host = request.headers.get("host", "")
    space_service = SpaceService(db)
    space_domain = get_space_subdomain(host)
    if space_domain:
        space = space_service.get_space_by_domain(space_domain)
        if not space:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="空间不存在")
        return space
    # 当前用户的个人空间
    space = (
        space_service.get_active_query()
        .filter(Space.owner_id == current_user.id, Space.type == SpaceType.PERSONAL)
        .first()
    )
    if not space:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="空间不存在")
    return space


def get_current_team(
    space: Space = Depends(get_current_space),
    db: Session = Depends(get_db),
):
    """获取当前团队"""
    team_service = TeamService(db)
    team = (
        team_service.get_active_query()
        .filter(Team.space_id == space.id, Team.is_default == True)
        .first()
    )
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="团队不存在")
    return team


def verify_internal_token(
    x_internal_token: str = Header(..., description="服务间调用token"),
) -> None:
    """验证服务间调用token"""
    if x_internal_token != settings.INTERNAL_SERVICE_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的服务间调用token"
        )
    return True


def idempency_interceptor_key(
    request: Request,
    redis_client: redis.Redis = Depends(get_redis),
) -> str:
    """获取幂等性拦截器key"""
    idempency_key = request.headers.get("idempotency-key", "")
    if not idempency_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Missing Idempotency-Key"
        )
    router_key = f"idem:{request.method}:{request.path}:{idempency_key}"
    if redis_client.get(router_key):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Idempotency-Key already processed",
        )
    redis_client.set(router_key, "processing", nx=True, ex=60)
    try:
        yield router_key
        redis_client.set(router_key, "success", ex=5 * 60)
    except Exception as e:
        redis_client.delete(router_key)
        raise e


class RequireTeamMember:
    """校验当前用户是否为路径 identifier 对应团队的成员（可选校验角色）"""

    def __init__(self, allow_roles: Sequence[TeamMemberRole] | None = None):
        self.allow_roles = allow_roles

    def __call__(
        self,
        identifier: str,
        space: Space = Depends(get_current_space),
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> Team:
        team, _ = TeamService(db).assert_team_member(
            space_id=space.id,
            identifier=identifier,
            user_id=user.id,
            allow_roles=self.allow_roles,
        )
        return team


get_current_team = RequireTeamMember()
require_team_admin = RequireTeamMember([TeamMemberRole.OWNER, TeamMemberRole.ADMIN])
