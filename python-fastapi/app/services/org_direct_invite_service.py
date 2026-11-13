"""组织定向邀请服务"""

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
from app.models.org_direct_invite import OrgDirectInvite
from app.repositories.org_direct_invite_repository import OrgDirectInviteRepository
from app.repositories.space_member_repository import SpaceMemberRepository
from app.repositories.team_member_repository import TeamMemberRepository
from app.schemas.org_invite_link import OrgInviteLinkPublicInfo, OrgInviteLinkAcceptResponse
from app.schemas.org_direct_invite import OrgDirectInviteCreate
from app.schemas.space_member import SpaceMemberAdd
from app.services.org_admission_helper import OrgAdmissionHelper
import string


class OrgDirectInviteService:
    """组织定向邀请服务"""

    INVITE_EXPIRE_DAYS = 7
    PENDING_KEY_CONSTRAINT = "uq_org_direct_invite_pending_key"

    def __init__(self, db: Session):
        self.db = db

        self.repo = OrgDirectInviteRepository(db)
        self.space_member_repo = SpaceMemberRepository(db)
        self.team_member_repo = TeamMemberRepository(db)
        self.helper = OrgAdmissionHelper(db)

    @staticmethod
    def _build_pending_key(*, org_type: str, org_id: str, email: str) -> str:
        """生成待加入幂等键"""
        return f"{org_type}:{org_id}:{email.strip().lower()}"

    @staticmethod
    def _generate_token() -> str:
        # 定向邀请加 dir_ 前缀，受邀人打开链接时后端一眼区分
        chars = string.ascii_letters + string.digits
        return "dir_" + "".join(secrets.choice(chars) for _ in range(24))

    def _is_expired(self,invite_update_time: datetime):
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

    def ensure_pending_invite(
        self,
        *,
        org_type: OrgType,
        org_id: str,
        data: OrgDirectInviteCreate,
        inviter_id: str,
    ):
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
            self._send_invite_message(existing_invite)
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

    def get_by_id_or_404(
        self, id: str, *, for_update: bool = False
    ) -> OrgDirectInvite:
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
        self, *, token: str, current_user_id: int,
        current_user_email: str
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
            is_target_matched=current_user_email == invitation.invitee_email.strip().lower()
        )

    def cancel_request(
        self, *, request_id: str, user_id: int
    ) -> Optional[bool]:
        """撤回操作"""
        invite = self.get_by_id_or_404(request_id, for_update=True)
        if invite.inviter_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="无权限撤回此链接"
            )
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

    accept_invite = accept_request

