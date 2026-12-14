"""组织定向邀请服务"""

from app.schemas.user import UserBrief
from app.schemas.response import PaginationResponse
from alembic.util import exc
from app.db.session import SessionLocal
from app.common.enums import NotificationBizType
from datetime import datetime, timedelta
from typing import Optional
import secrets
import string

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException, status

from app.common.enums import OrgType, MemberInviteStatus, OrgInvitationUserStatus
from app.common.utils import is_duplicate_on
from app.models.user import User
from app.services.org_permission_service import OrgPermissionService
from app.models.org_direct_invite import OrgDirectInvite
from app.repositories.org_direct_invite_repository import OrgDirectInviteRepository
from app.repositories.org_join_request_repository import OrgJoinRequestRepository
from app.repositories.space_department_repository import SpaceDepartmentRepository

# from app.repositories.team_department_repository import TeamDepartmentRepository
from app.repositories.space_member_repository import SpaceMemberRepository
from app.repositories.team_member_repository import TeamMemberRepository
from app.schemas.org_invite_link import (
    OrgInviteLinkPublicInfo,
    OrgInviteLinkAcceptResponse,
)
from app.schemas.org_direct_invite import (
    OrgDirectInviteCreate,
    OrgPendingCountsResponse,
    OrgDirectInviteItem,
)
from app.schemas.space_member import SpaceMemberAdd
from app.services.org_admission_helper import OrgAdmissionHelper
from app.core.config import settings


class OrgDirectInviteService:
    """组织定向邀请服务"""

    INVITE_EXPIRE_DAYS = 7
    PENDING_KEY_CONSTRAINT = "uq_org_direct_invite_pending_key"

    def __init__(self, db: Session):
        self.db = db

        self.repo = OrgDirectInviteRepository(db)
        self.space_member_repo = SpaceMemberRepository(db)
        self.join_request_repo = OrgJoinRequestRepository(db)
        self.space_dept_repo = SpaceDepartmentRepository(db)
        self.team_member_repo = TeamMemberRepository(db)
        self.helper = OrgAdmissionHelper(db)
        self.permission_service = OrgPermissionService(db)

    @staticmethod
    def _build_invite_url(token: str) -> str:
        """构建完整的邀请落地页链接"""
        root_url = f"{settings.PUBLIC_SCHEME}://{settings.PUBLIC_ROOT_DOMAIN}"
        return f"{root_url}/invite/org?token={token}"

    @staticmethod
    def _build_pending_key(*, org_type: str, org_id: str, email: str) -> str:
        """生成待加入幂等键"""
        return f"{org_type}:{org_id}:{email.strip().lower()}"

    @staticmethod
    def _generate_token() -> str:
        # 定向邀请加 dir_ 前缀，受邀人打开链接时后端一眼区分
        chars = string.ascii_letters + string.digits
        return "dir_" + "".join(secrets.choice(chars) for _ in range(24))

    def get_pending_counts(
        self, *, org_type: OrgType, org_id: str, operator_id: int
    ) -> OrgPendingCountsResponse:
        """获取待处理审批和待处理直邀的数量"""
        # 需为管理员
        self.permission_service.ensure_org_admin(
            org_type=org_type, org_id=org_id, user_id=operator_id
        )
        return OrgPendingCountsResponse(
            direct_invite_count=self.repo.count_pending_by_org(
                org_type=org_type, org_id=org_id
            ),
            join_request_count=self.join_request_repo.count_pending_by_org(
                org_type=org_type, org_id=org_id
            ),
        )

    def list_direct_invites(
        self,
        *,
        org_type: OrgType,
        org_id: str,
        operator_id: int,
        invite_status: Optional[MemberInviteStatus] = MemberInviteStatus.PENDING,
        department_ids: Optional[list[str]] = None,
        keyword: Optional[str] = None,
        page: int = 1,
        page_size: int = 10,
    ) -> PaginationResponse[OrgDirectInviteItem]:
        """获取组织定向邀请列表"""
        self.permission_service.ensure_org_admin(
            org_type=org_type, org_id=org_id, user_id=operator_id
        )
        rows, total, has_more = self.repo.paginate_by_org(
            org_id=org_id,
            org_type=org_type,
            status=invite_status,
            department_ids=department_ids,
            keyword=keyword,
            page=page,
            page_size=page_size,
        )
        dept_name_map: dict[str, str] = {}
        dept_ids = [r.department_id for r in rows if r.department_id]
        if dept_ids:
            if org_type == OrgType.SPACE:
                depts = self.space_dept_repo.get_by_ids(
                    space_id=org_id, dept_ids=dept_ids
                )
                dept_name_map = {d.id: d.name for d in depts}
        items: list[OrgDirectInviteItem] = []
        for r in rows:
            base_time = r.updated_at or r.created_at
            expires_at = base_time + timedelta(days=self.INVITE_EXPIRE_DAYS)
            items.append(
                OrgDirectInviteItem(
                    id=r.id,
                    org_type=OrgType(r.org_type),
                    org_id=r.org_id,
                    invitee_email=r.invitee_email,
                    invitee_user=UserBrief.model_validate(r.invitee) if r.invitee else None,
                    inviter=UserBrief.model_validate(r.inviter) if r.inviter else None,
                    role=r.role,
                    department_id=r.department_id,
                    department_name=dept_name_map.get(r.department_id, "")
                    if r.department_id
                    else None,
                    status=r.status,
                    is_expired=self._is_expired(base_time),
                    created_at=r.created_at,
                    updated_at=r.updated_at,
                )
            )

        return PaginationResponse(
            page=page, page_size=page_size, total=total, items=items, has_more=has_more
        )

    def prepare_resend_invite(
        self, *, invite_id: str, operator_id: int
    ) -> OrgDirectInvite:
        """重发前刷新下现有邀请的token和有效期"""
        invite = self.get_by_id_or_404(invite_id, for_update=True)
        self.permission_service.ensure_org_admin(
            org_type=invite.org_type, org_id=invite.org_id, user_id=operator_id
        )
        if invite.status != MemberInviteStatus.PENDING.value:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="该邀请已被处理或撤销，无法重新发送"
            )
        invite.token = self._generate_token()  # 这里会关闭之前的的邀请链接
        invite.updated_at = datetime.now()
        self.db.commit()
        self.db.refresh(invite)
        return invite

    def _is_expired(self, invite_update_time: datetime):
        expire_time = invite_update_time + timedelta(days=self.INVITE_EXPIRE_DAYS)
        return datetime.now() > expire_time

    def _validate_pending_invite(self, token: str) -> OrgDirectInvite:
        """定向邀请链接的有效性（是否加入？是否过期）"""
        invite = self.repo.get_by_token(token=token)

        if not invite or invite.status != MemberInviteStatus.PENDING.value:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="邀请链接不存在或已失效"
            )
        if self._is_expired(invite.updated_at or invite.created_at):
            invite.status = MemberInviteStatus.EXPIRED.value
            invite.pending_key = None
            self.db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="该邀请链接已超过 7 天有效期，请联系管理员重新发送",
            )
        return invite

    def _send_invite_message(self, invite: OrgDirectInvite):
        """发送邮件/站内信"""
        from app.services.notification_service import NotificationService
        from app.services.email_service import EmailService
        from app.core.config import settings
        import logging

        logger = logging.getLogger(__name__)
        org_name, _, _, dept_name = self.helper.resolve_org_display_info(
            org_type=OrgType(invite.org_type),
            org_id=invite.org_id,
            dept_id=invite.department_id,
        )
        # 邀请的全量链接
        full_invite_url = self._build_invite_url(invite.token)
        # 如果是平台已经注册的用户，调用站内信发送
        if invite.invitee_user_id:
            notification_service = NotificationService(self.db)
            ts = int((invite.updated_at or invite.created_at or datetime.now()).timestamp())
            notification_service.send_notification_to_node(
                mentioned_user_id=invite.invitee_user_id,
                actor_user_id=invite.inviter_id,
                biz_type=NotificationBizType.ORG_INVITE,
                biz_id=f"direct_invite:{invite.id}:{ts}",
                payload={
                    "org_id": invite.org_id,
                    "org_type": invite.org_type,
                    "org_name": org_name,
                    "department_name": dept_name,
                    "token": invite.token,
                    "invite_url": full_invite_url,
                },
            )
        # 发送外部邮件
        try:
            email_service = EmailService()
            inviter = invite.inviter
            inviter_name = (inviter.nickname or inviter.username) if inviter else "管理员"
            email_service.send_org_invite(
                to_email=invite.invitee_email,
                inviter_name=inviter_name,
                org_name=org_name,
                role=invite.role,
                invite_url=full_invite_url,
            )
            # 提供新的方法发送
            logger.info(f"已向{invite.invitee_email}发送定向邀请邮件")
        except Exception as e:
            logger.error(f"发送定向邀请邮件失败：{e}", exc_info=True)

    def ensure_pending_invite(
        self,
        *,
        org_type: OrgType,
        org_id: str,
        data: OrgDirectInviteCreate,
        inviter_id: str,
    ):
        # 权限校验
        # 1. 第一步：必须前置校验发起人是否为该 Space 或 Team 的管理员！
        self.permission_service.ensure_org_admin(
            org_type=org_type,
            org_id=org_id,
            user_id=inviter_id,
            detail_message="您不是该组织的管理员，无权发起成员邀请",
        )
        email = data.email.strip().lower()
        target_user = self.db.query(User).filter(User.email == email).first()
        if target_user:
            if org_type == OrgType.SPACE:
                existing_member = self.space_member_repo.get_any_by_space_and_user(
                    space_id=org_id, user_id=target_user.id
                )
                if existing_member and existing_member.deleted_at is None:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST, detail="该用户已经是该空间成员"
                    )

            elif org_type == OrgType.TEAM:
                existing_member = self.team_member_repo.get_by_team_and_user(
                    team_id=org_id, user_id=target_user.id
                )
                if existing_member:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST, detail="该用户已经是该团队成员"
                    )

        pending_key = self._build_pending_key(
            org_type=org_type,
            org_id=org_id,
            email=email,
        )
        existing_invite = self.repo.get_pending(
            pending_key=pending_key, for_update=True
        )
        if existing_invite:
            # 数据库已经有了邀请链接
            existing_invite.role = data.role
            existing_invite.department_id = data.department_id
            existing_invite.token = self._generate_token()
            existing_invite.updated_at = datetime.now()
            self.db.commit()
            self.db.refresh(existing_invite)
            return existing_invite
        # 构建新的邀请
        invite_req = OrgDirectInvite(
            org_type=org_type.value,
            org_id=org_id,
            invitee_email=email,
            invitee_user_id=target_user.id if target_user else None,
            inviter_id=inviter_id,
            role=data.role,
            status=MemberInviteStatus.PENDING.value,
            pending_key=pending_key,
            department_id=data.department_id,
            token=self._generate_token(),
        )
        try:
            with self.db.begin_nested():
                self.db.add(invite_req)
            self.db.commit()
            self.db.refresh(invite_req)
            return invite_req
        except IntegrityError as exc:
            if not is_duplicate_on(exc, self.PENDING_KEY_CONSTRAINT):
                raise
            # 并发请求插入了相同的pending_key，需要重新查询
            pending_request = self.repo.get_pending(
                pending_key=pending_key,
                for_update=True,
            )
            if pending_request is None:
                # 非pending_key唯一性冲突
                raise
            return pending_request

    def get_by_id_or_404(self, id: str, *, for_update: bool = False) -> OrgDirectInvite:
        """根据ID获取（邀请记录），不存在则抛出404异常"""
        invite = self.repo.get_by_id(id=id, for_update=for_update)
        if invite is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="邀请记录不存在")
        return invite

    def accept_request(
        self, *, token: str, user_id: int
    ) -> Optional[OrgInviteLinkAcceptResponse]:
        """接受邀请并加入（这里是定向）"""
        # 开启锁防止并发审批
        invite = self._validate_pending_invite(token)
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="用户不存在")
        if user.email.strip().lower() != invite.invitee_email.strip().lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="该链接仅支持相关平台对应邮箱人员访问"
            )
        # 加入到组织
        if invite.org_type == OrgType.SPACE.value:
            from app.services.space_member_service import SpaceMemberService

            space_member_service = SpaceMemberService(self.db)
            space_member_service.add_or_restore_member(
                space_id=invite.org_id,
                data=SpaceMemberAdd(
                    user_id=user.id,
                    role=invite.role,
                    department_ids=[invite.department_id]
                    if invite.department_id
                    else [],
                ),
                ignore_if_exists=True,
            )
        elif invite.org_type == OrgType.TEAM.value:
            from app.services.team_member_service import TeamMemberService

            team_member_service = TeamMemberService(self.db)
            # TODO:团队邀请
            pass
            # team_member_service.add_or_restore_member(
            #     space_id=invite.org_id,
            #     data=SpaceMemberAdd(
            #         user_id=user.id,
            #         role=invite.role,
            #         department_ids=[invite.department_id]
            #         if invite.department_id
            #         else [],
            #     ),
            #     ignore_if_exists=True,
            # )
        # 更新审批单状态
        invite.status = MemberInviteStatus.ACCEPTED.value
        invite.invitee_user_id = user.id
        invite.updated_at = datetime.now()
        # 释放pending唯一键
        invite.pending_key = None
        self.db.commit()
        # 这里返回和链接方式一样的结果
        (
            _,
            _,
            org_slug,
            _,
        ) = self.helper.resolve_org_display_info(
            org_id=invite.org_id,
            org_type=OrgType(invite.org_type),
            dept_id=invite.department_id,
        )

        return OrgInviteLinkAcceptResponse(
            user_status=OrgInvitationUserStatus.JOINED,
            org_id=invite.org_id,
            org_slug=org_slug or "",
        )

    def get_public_info(
        self, *, token: str, current_user_id: int, current_user_email: str
    ) -> OrgInviteLinkPublicInfo:
        """通过token拿取相关信息"""
        invitation = self._validate_pending_invite(token)
        org_type = OrgType(invitation.org_type)
        org_id = invitation.org_id
        dept_id = invitation.department_id
        inviter = invitation.inviter
        # 2. 公共部分：解析组织显示信息、当前登录人状态、邀请人姓名
        org_name, org_icon, org_slug, dept_name = self.helper.resolve_org_display_info(
            org_type=org_type,
            org_id=org_id,
            dept_id=dept_id,
        )
        # 调 helper 查在职状态
        user_status = (
            self.helper.check_existing_member_status(
                org_type=org_type,
                org_id=invitation.org_id,
                user_id=current_user_id,
            )
            or OrgInvitationUserStatus.NOT_JOINED
        )

        inviter_name = (inviter.nickname or inviter.username) if inviter else "管理员"
        # 3. 统一构建返回 DTO
        return OrgInviteLinkPublicInfo(
            org_id=org_id,
            org_type=org_type,
            org_name=org_name,
            org_icon=org_icon,
            org_slug=org_slug,
            inviter_name=inviter_name,
            need_approval=False,
            default_dept_id=dept_id,
            default_dept_name=dept_name,
            user_status=user_status,
            # 增加标识
            is_target_matched=current_user_email
            == invitation.invitee_email.strip().lower(),
        )

    def cancel_request(self, *, request_id: str, operator_id: int) -> Optional[bool]:
        """撤回操作"""
        invite = self.get_by_id_or_404(request_id, for_update=True)
        self.permission_service.ensure_org_admin(
            org_type=invite.org_type,
            org_id=invite.org_id,
            user_id=operator_id,
            detail_message="无权限撤销此邀请",
        )
        # 这里不进行邀请人1:1对应了，直接拦截角色（admin都可以撤销）
        # if invite.inviter_id != operator_id:
        #     raise HTTPException(
        #         status_code=status.HTTP_403_FORBIDDEN, detail="无权限撤回此链接"
        #     )
        if invite.status != MemberInviteStatus.PENDING.value:
            if invite.status == MemberInviteStatus.CANCELED.value:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="该邀请已经撤回，切勿重复操作"
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="该邀请已被接受或失效，不允许撤回"
            )
        invite.status = MemberInviteStatus.CANCELED.value
        invite.pending_key = None
        invite.updated_at = datetime.now()
        self.db.commit()
        return True

    @classmethod
    def async_send_direct_invite_task(cls, invite_id: str):
        """后端异步任务（这里主要指直接邀请的邮件和站内信）"""
        with SessionLocal() as db:
            service = cls(db)
            invite = service.get_by_id_or_404(invite_id)
            service._send_invite_message(invite)
