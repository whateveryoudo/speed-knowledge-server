from app.models import SpaceDepartment
from sqlalchemy.orm import Session
from app.models.space import Space
from app.models.team import Team
from app.common.enums import OrgType, SpaceMemberRole, OrgInvitationUserStatus
from typing import Optional
from fastapi import HTTPException, status
from app.repositories.space_member_repository import SpaceMemberRepository
from app.repositories.space_department_repository import SpaceDepartmentRepository


class OrgAdmissionHelper:
    """组织准入的一些辅助函数"""

    def __init__(self, db: Session):
        self.db = db
        self.space_member_repo = SpaceMemberRepository(db)
        self.space_dept_repo = SpaceDepartmentRepository(db)

    def resolve_org_display_info(
        self, *, org_type: OrgType, org_id: str, dept_id: Optional[str]=None
    ) -> tuple[str, Optional[str], Optional[str], Optional[str]]:
        """解析邀请组织的一些信息(这里调整成为通用参数，定向和链接邀请共用)"""
        org_name = ""
        org_icon = None
        org_slug = None
        default_dept_name = None
        if org_type == OrgType.SPACE:
            space = (
                self.db.query(Space)
                .filter(Space.id == org_id, Space.deleted_at.is_(None))
                .first()
            )
            if not space:
                raise HTTPException(status.HTTP_404_NOT_FOUND, detail="目标空间不存在")
            org_icon = space.icon
            org_name = space.name
            org_slug = space.domain  # 这里返回空间域名
            if dept_id:
                dept = self.space_dept_repo.get_by_id(space_id=org_id, dept_id=dept_id)
                default_dept_name = dept.name if dept else None
        elif org_type == OrgType.TEAM:
            team = (
                self.db.query(Team)
                .filter(Team.id == org_id, Team.deleted_at.is_(None))
                .first()
            )
            org_icon = team.icon
            org_name = team.name
            org_slug = team.slug  # 这里返回团队的短链
        return org_name, org_icon, org_slug, default_dept_name

    def check_existing_member_status(
        self, *, org_type: OrgType, org_id: str, user_id: int
    ) -> Optional[OrgInvitationUserStatus]:
        """检查用户是否已经是该空间的在职成员或外部联系人"""
        user_status = None
        if org_type == OrgType.SPACE:
            member = self.space_member_repo.get_any_by_space_and_user(
                space_id=org_id, user_id=user_id
            )
            if member and member.deleted_at is None:
                if member.role == SpaceMemberRole.EXTERNAL:
                    user_status = OrgInvitationUserStatus.EXTERNAL
                else:
                    user_status = OrgInvitationUserStatus.JOINED
        elif org_type == OrgType.TEAM:
            # 预留团队校验
            pass

        return user_status
