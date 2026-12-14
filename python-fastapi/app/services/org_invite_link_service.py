from sqlalchemy.orm import Session
from app.repositories.space_department_repository import SpaceDepartmentRepository
from app.repositories.space_member_repository import SpaceMemberRepository
from app.repositories.org_invite_link_repository import OrgInviteLinkRepository
from app.models.org_invite_link import OrgInviteLink
from app.schemas.org_invite_link import (
    OrgInviteLinkResponse,
    OrgInviteLinkAcceptResponse,
    OrgInviteLinkUpdateSettings,
    OrgInviteLinkPublicInfo,
)
from app.common.enums import (
    OrgType,
    InvitationStatus,
    SpaceMemberRole,
    OrgInvitationUserStatus,
)
from app.services.space_member_service import SpaceMemberService
from app.services.org_join_request_service import OrgJoinRequestService
from app.services.org_permission_service import OrgPermissionService
from app.repositories.org_join_request_repository import OrgJoinRequestRepository
from app.schemas.space_member import SpaceMemberAdd
from app.services.org_admission_helper import OrgAdmissionHelper
from fastapi import HTTPException, status
import secrets
import string

alphabet = string.ascii_letters + string.digits


class OrgInviteLinkService:
    """公开邀请链接服务"""

    def __init__(self, db: Session):
        self.db = db
        self.repo = OrgInviteLinkRepository(db)
        self.space_dept_repo = SpaceDepartmentRepository(db)
        self.join_request_repo = OrgJoinRequestRepository(db)
        self.space_member_repo = SpaceMemberRepository(db)
        self.space_member_service = SpaceMemberService(db)
        self.join_request_service = OrgJoinRequestService(db)
        self.permission_service = OrgPermissionService(db)
        self.helper = OrgAdmissionHelper(db)

    @staticmethod
    def _generate_token() -> str:
        """生成邀请token"""
        return "link_" + "".join(secrets.choice(alphabet) for _ in range(16))

    def get_my_invitation(
        self,
        *,
        org_type: OrgType,
        org_id: str,
        data: OrgInvitationUpdateSettings,
        operator_id: int,
    ) -> OrgInviteLink:
        """点开弹出显示个人的邀请链接"""
        # 权限校验
        self.permission_service.ensure_org_admin(
            org_id=org_id, org_type=org_type, user_id=operator_id
        )
        invitation = self.repo.get_by_user(
            org_type=org_type, org_id=org_id, inviter_id=operator_id
        )

        if not invitation:
            invitation = OrgInviteLink(
                org_id=org_id,
                org_type=org_type.value,
                inviter_id=operator_id,
                token=self._generate_token(),
                default_dept_id=data.default_dept_id,
                need_approval=data.need_approval
                if data.need_approval is not None
                else False,
                default_role=data.default_role or "member",
            )
            self.repo.add(invitation)
            self.db.commit()
        return invitation

    def save_and_get_invitation(
        self, *, token: str, data: OrgInvitationUpdateSettings, operator_id: int
    ) -> OrgInviteLink:
        """邀请配置修改"""
        invitation = self.repo.get_by_token(token)
        if invitation is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="邀请链接不存在")
        # 权限校验
        self.permission_service.ensure_org_admin(
            org_id=invitation.org_id,
            org_type=invitation.org_type,
            user_id=operator_id,
        )
        # 更新一些配置(这样写支持重置None)
        update_data = data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(invitation, field, value)
        self.db.commit()
        return invitation

    def reset_token(self, *, token: str, operator_id: int) -> OrgInviteLink:
        invitation = self.repo.get_by_token(token)
        if invitation is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="邀请链接不存在")
        self.permission_service.ensure_org_admin(
            org_id=invitation.org_id,
            org_type=invitation.org_type,
            user_id=operator_id,
        )
        # 更新token
        invitation.token = self._generate_token()
        invitation.status = InvitationStatus.ACTIVE.value
        self.db.commit()
        return invitation

    def _get_active_invitation_or_404(self, token: str) -> OrgInviteLink:
        """前置查询邀请信息"""
        invitation = self.repo.get_by_token(token)
        if invitation is None or invitation.status != InvitationStatus.ACTIVE.value:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="邀请链接不存在或已失效"
            )
        return invitation

    def get_public_info(
        self, *, token: str, current_user_id: int
    ) -> OrgInviteLinkPublicInfo:
        """通过token拿取相关信息"""
        invitation = self._get_active_invitation_or_404(token)
        org_type = OrgType(invitation.org_type)
        org_id = invitation.org_id
        dept_id = invitation.default_dept_id
        need_approval = invitation.need_approval
        inviter = invitation.inviter
        # 2. 公共部分：解析组织显示信息、当前登录人状态、邀请人姓名
        org_name, org_icon, org_slug, dept_name = self.helper.resolve_org_display_info(
            org_type=org_type,
            org_id=org_id,
            dept_id=dept_id,
        )
        # 调 helper 查在职状态
        user_status = self.helper.check_existing_member_status(
            org_type=org_type,
            org_id=invitation.org_id,
            user_id=current_user_id,
        )
        if not user_status:
            # 去审批单找
            pending_key = f"{invitation.org_type}:{invitation.org_id}:{current_user_id}"
            if self.join_request_repo.get_pending(pending_key=pending_key):
                user_status = OrgInvitationUserStatus.PENDING
            else:
                user_status = OrgInvitationUserStatus.NOT_JOINED
        inviter_name = (inviter.nickname or inviter.username) if inviter else "管理员"
        # 3. 统一构建返回 DTO
        return OrgInviteLinkPublicInfo(
            org_id=org_id,
            org_type=org_type,
            org_name=org_name,
            org_icon=org_icon,
            org_slug=org_slug,
            inviter_name=inviter_name,
            need_approval=need_approval,
            default_dept_id=dept_id,
            default_dept_name=dept_name,
            user_status=user_status,
        )

    def accept_invitation(self, *, token: str, user_id: int) -> OrgInviteLinkAcceptResponse:
        """点击加入"""
        invitation = self._get_active_invitation_or_404(token)

        _, _, org_slug, _ = self.helper.resolve_org_display_info(
            org_type=OrgType(invitation.org_type),
            org_id=invitation.org_id,
            dept_id=invitation.default_dept_id,
        )

        user_status = self.helper.check_existing_member_status(
            org_type=OrgType(invitation.org_type),
            org_id=invitation.org_id,
            user_id=user_id,
        )
        if not user_status:
            # 未在人员表，需要查询是否在审批记录里面
            pending_key = f"{invitation.org_type}:{invitation.org_id}:{user_id}"
            if self.join_request_repo.get_pending(pending_key=pending_key):
                user_status = OrgInvitationUserStatus.PENDING
        if (
            user_status == OrgInvitationUserStatus.JOINED
            or user_status == OrgInvitationUserStatus.PENDING
        ):
            # 正在审核或者用户已经加入了，则直接进入
            return OrgInviteLinkAcceptResponse(
                user_status=user_status,
                org_id=invitation.org_id,
                org_slug=org_slug or "",
            )
        if not invitation.need_approval:
            # 不需要审批，直接加入
            if invitation.org_type == OrgType.SPACE.value:
                target_role = (
                    SpaceMemberRole(invitation.default_role)
                    if invitation.default_role in SpaceMemberRole.__members__.values()
                    else SpaceMemberRole.MEMBER
                )
                dept_id = invitation.default_dept_id
                if dept_id and not self.space_dept_repo.get_by_id(
                    space_id=invitation.org_id, dept_id=dept_id
                ):
                    # 如果加入前部门被删除了， 会挂载到根部门下
                    dept_id = None
                self.space_member_service.add_or_restore_member(
                    space_id=invitation.org_id,
                    data=SpaceMemberAdd(
                        user_id=user_id,
                        role=target_role,
                        department_ids=[dept_id] if dept_id else [],
                    ),
                )
            elif invitation.org_type == OrgType.TEAM.value:
                pass
            return OrgInviteLinkAcceptResponse(
                user_status=OrgInvitationUserStatus.JOINED,
                org_id=invitation.org_id,
                org_slug=org_slug or "",
            )

        # 走审批流程
        self.join_request_service.ensure_pending_request(
            org_type=OrgType(invitation.org_type),
            org_id=invitation.org_id,
            applicant_user_id=user_id,
            role=invitation.default_role,
            department_id=invitation.default_dept_id,
            apply_message=None,
        )
        self.db.commit()
        return OrgInviteLinkAcceptResponse(
            user_status=OrgInvitationUserStatus.PENDING,
            org_id=invitation.org_id,
            org_slug=org_slug or "",
        )
