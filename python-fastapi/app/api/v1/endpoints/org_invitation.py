"""组织邀请路由：这里会涉及到链接邀请和定向邮箱邀请（前端只有一个入口，后端的表和service是两套，由token前缀做区分）"""
from app.schemas.response import PaginationResponse
from app.schemas.org_direct_invite import (
    OrgDirectInviteCreate,
    OrgDirectInviteResponse,
    OrgPendingCountsResponse,
    OrgDirectInviteItem,
)
from app.common.enums import OrgType, MemberInviteStatus
from fastapi import APIRouter, Depends, BackgroundTasks, Query
from app.core.deps import get_current_user, get_db
from app.models.user import User

from typing import Optional

from app.schemas.org_invite_link import (
    OrgInviteLinkResponse,
    OrgInviteLinkAcceptResponse,
    OrgInviteLinkPublicInfo,
    OrgInviteLinkUpdateSettings,
)

from app.services.org_invite_link_service import OrgInviteLinkService
from app.services.org_direct_invite_service import OrgDirectInviteService
from sqlalchemy.orm import Session


router = APIRouter()


def is_dir_invitation(token: str) -> bool:
    return token.startswith("dir_")


@router.get(
    "/{org_type}/{org_id}/pending-counts", response_model=OrgPendingCountsResponse
)
def get_org_pending_counts(
    org_type: OrgType,
    org_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """获取某个组织的待办数量(这里整合了两个，直邀和待审批的)"""
    return OrgDirectInviteService(db).get_pending_counts(
        org_id=org_id, org_type=org_type, operator_id=current_user.id
    )


@router.get(
    "/{org_type}/{org_id}/list",
    response_model=PaginationResponse[OrgDirectInviteItem],
)
def list_direct_invites(
    org_type: OrgType,
    org_id: str,
    status: Optional[MemberInviteStatus] = Query(default=MemberInviteStatus.PENDING),
    department_ids: Optional[list[str]] = Query(default=None),
    keyword: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PaginationResponse[OrgDirectInviteItem]:
    """获取直邀的分页列表"""
    return OrgDirectInviteService(db).list_direct_invites(
        org_id=org_id,
        org_type=org_type,
        operator_id=current_user.id,
        invite_status=status,
        department_ids=department_ids,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )


@router.post("/{invite_id}/resend", response_model=bool)
def resend_direct_invite(
    invite_id: str,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Optional[OrgDirectInviteResponse]:
    """重新发送邀请"""
    direct_service = OrgDirectInviteService(db)
    invite = direct_service.prepare_resend_invite(
        invite_id=invite_id, operator_id=current_user.id
    )
    background_tasks.add_task(
        direct_service.async_send_direct_invite_task, invite_id=invite.id
    )
    return True


@router.post("/{invite_id}/cancel", response_model=Optional[bool])
def cancel_direct_invite(
    invite_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> bool:
    """撤销邀请"""
    direct_service = OrgDirectInviteService(db)
    return direct_service.cancel_request(
        request_id=invite_id, operator_id=current_user.id
    )


@router.post("/{org_type}/{org_id}/my-invitation")
def get_or_init_my_invitation(
    org_type: OrgType,
    org_id: str,
    data: OrgInviteLinkUpdateSettings,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Optional[OrgInviteLinkResponse]:
    """管理员打开邀请弹框（获取已有的配置链接信息或初始化）"""
    link_service = OrgInviteLinkService(db)
    return link_service.get_my_invitation(
        org_type=org_type,
        org_id=org_id,
        data=data,
        operator_id=current_user.id,
    )


@router.put("/{token}/update")
def save_invitation_settings(
    token: str,
    data: OrgInviteLinkUpdateSettings,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Optional[OrgInviteLinkResponse]:
    """修改邀请配置"""
    link_service = OrgInviteLinkService(db)
    return link_service.save_and_get_invitation(
        token=token, data=data, operator_id=current_user.id
    )


@router.put("/{token}/reset")
def reset_invitation_token(
    token: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Optional[OrgInviteLinkResponse]:
    """重置邀请token"""
    link_service = OrgInviteLinkService(db)
    return link_service.reset_token(token=token, operator_id=current_user.id)


@router.get("/info/{token}", response_model=OrgInviteLinkPublicInfo)
def get_invitation_public_info(
    token: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrgInviteLinkPublicInfo:
    """访问端，拿到链接后"""
    if is_dir_invitation(token):
        direct_service = OrgDirectInviteService(db)
        return direct_service.get_public_info(
            token=token,
            current_user_id=current_user.id,
            current_user_email=current_user.email.strip().lower(),
        )
    link_service = OrgInviteLinkService(db)
    return link_service.get_public_info(token=token, current_user_id=current_user.id)


@router.post("/accept/{token}", response_model=OrgInviteLinkAcceptResponse)
def accept_inviation(
    token: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrgInviteLinkAcceptResponse:
    """点击加入"""
    if is_dir_invitation(token):
        direct_service = OrgDirectInviteService(db)
        return direct_service.accept_request(token=token, user_id=current_user.id)
    link_service = OrgInviteLinkService(db)
    return link_service.accept_invitation(token=token, user_id=current_user.id)


@router.post(
    "/{org_type}/{org_id}/direct-invite", response_model=OrgDirectInviteResponse
)
def create_direct_invite(
    org_type: OrgType,
    org_id: str,
    data: OrgDirectInviteCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """定向邀请"""
    org_dir_invite_service = OrgDirectInviteService(db)
    invite = org_dir_invite_service.ensure_pending_invite(
        org_id=org_id, org_type=org_type, data=data, inviter_id=current_user.id
    )
    background_tasks.add_task(
        org_dir_invite_service.async_send_direct_invite_task, invite_id=invite.id
    )
    return invite
