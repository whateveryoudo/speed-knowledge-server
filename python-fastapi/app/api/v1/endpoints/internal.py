from fastapi import APIRouter, status, Depends, HTTPException, Header
from pydantic import BaseModel
from sqlalchemy.orm.session import Session
import redis

from app.core.deps import get_db, verify_internal_token
from app.core.redis_client import get_redis
from app.core.security import verify_ticket
from app.common.enums import DocumentAbility
from app.schemas.user import UserBrief
from app.services.permission_service import PermissionService
from app.services.user_service import UserService

router = APIRouter()


class CollaborationAuthResponse(BaseModel):
    user: UserBrief
    can_edit: bool


@router.get(
    "/document/{identifier}/valid",
    response_model=CollaborationAuthResponse,
    status_code=status.HTTP_200_OK,
)
def validate_document_edit_permission(
    identifier: str,
    x_ws_ticket: str = Header(..., alias="X-WS-Ticket"),
    internal_token: bool = Depends(verify_internal_token),
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
) -> CollaborationAuthResponse:
    """Validate a short-lived WebSocket ticket and check document edit permission for NestJS."""
    payload = verify_ticket(redis_client, "ws", x_ws_ticket)
    if not payload or "user_id" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效或已过期的协同票据",
        )

    user = UserService(db).get_by_id(int(payload["user_id"]))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在",
        )

    try:
        PermissionService(db).assert_document_ability(
            user.id, identifier, DocumentAbility.DOC_EDIT
        )
        can_edit = True
    except HTTPException as exc:
        if exc.status_code == status.HTTP_403_FORBIDDEN:
            can_edit = False
        else:
            raise
    return CollaborationAuthResponse(
        user=UserBrief.model_validate(user),
        can_edit=can_edit,
    )


@router.get(
    "/auth/ws-ticket/valid",
    response_model=UserBrief,
    status_code=status.HTTP_200_OK,
)
def validate_ws_ticket(
    x_ws_ticket: str = Header(..., alias="X-WS-Ticket"),
    internal_token: bool = Depends(verify_internal_token),
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
) -> UserBrief:
    """Validate a short-lived WebSocket ticket and return the user brief for NestJS gateways."""
    payload = verify_ticket(redis_client, "ws", x_ws_ticket)
    if not payload or "user_id" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效或已过期的 WebSocket 票据",
        )
    user = UserService(db).get_by_id(int(payload["user_id"]))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在",
        )
    return UserBrief.model_validate(user)
