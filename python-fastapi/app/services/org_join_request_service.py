"""资源访问申请服务"""


from app.repositories.org_join_request_repository import OrgJoinRequestRepository
from datetime import datetime

from sqlalchemy.orm import Session
from app.common.utils import is_duplicate_on
from fastapi import HTTPException, status
from app.common.enums import OrgType, ApprovalStatus
from typing import Optional
from sqlalchemy.exc import IntegrityError
from app.models.org_join_request import OrgJoinRequest
from app.schemas.org_join_request import OrgJoinRequestAudit, OrgJoinRequestItem
from app.schemas.space_member import SpaceMemberAdd

from app.models.org_join_request import OrgJoinRequest
from app.repositories.org_join_request_repository import OrgJoinRequestRepository
from app.repositories.space_department_repository import SpaceDepartmentRepository
from app.services.space_member_service import SpaceMemberService
from app.services.org_permission_service import OrgPermissionService
from app.schemas.response import PaginationResponse
from app.schemas.user import UserBrief

class OrgJoinRequestService:
    """组织加入审批服务"""

    PENDING_KEY_CONSTRAINT = "uq_org_join_request_pending_key"

    def __init__(self, db: Session):
        self.db = db

        self.repo = OrgJoinRequestRepository(db)
        self.space_dept_repo = SpaceDepartmentRepository(db)
        self.space_member_service = SpaceMemberService(db)
        self.permission_service = OrgPermissionService(db)

    @staticmethod
    def _build_pending_key(
        *, org_type: OrgType, org_id: str, applicant_user_id: int
    ) -> str:
        """生成待审批幂等键"""
        return f"{org_type.value}:{org_id}:{applicant_user_id}"

    def get_by_id_or_404(
        self, request_id: str, *, for_update: bool = False
    ) -> OrgJoinRequest:
        """根据ID获取（审批单），不存在则抛出404异常"""
        request = self.repo.get_by_id(id=request_id, for_update=for_update)
        if request is None:
            raise HTTPException(status_code=404, detail="审批记录不存在")
        return request

    def list_requests(
        self,
        *,
        org_type: OrgType,
        org_id: str,
        operator_id: int,
        approval_status: Optional[ApprovalStatus] = ApprovalStatus.PENDING,
        department_ids: Optional[list[str]] = None,
        keyword: Optional[str] = None,
        page: int = 1,
        page_size: int = 10,
    ) -> PaginationResponse[OrgJoinRequestItem]:
        """分页查询组织加入的审批列表"""
        self.permission_service.ensure_org_admin(
            org_type=org_type, org_id=org_id, user_id=operator_id
        )
        rows, total, has_more = self.repo.paginate_by_org(
            org_id=org_id,
            org_type=org_type,
            status=approval_status,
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
        items: list[OrgJoinRequestItem] = []
        for r in rows:
            items.append(
                OrgJoinRequestItem(
                    id=r.id,
                    org_type=OrgType(r.org_type),
                    org_id=r.org_id,
                    applicant_user=UserBrief.model_validate(r.applicant),
                    role=r.role,
                    department_id=r.department_id,
                    department_name=dept_name_map.get(r.department_id, "")
                    if r.department_id
                    else None,
                    status=ApprovalStatus(r.status),
                    reviewed_by=UserBrief.model_validate(r.reviewer)
                    if r.reviewer
                    else None,
                    apply_message=r.apply_message,
                    created_at=r.created_at,
                    reviewed_at=r.reviewed_at,
                )
            )

        return PaginationResponse(
            page=page, page_size=page_size, total=total, items=items, has_more=has_more
        )

    

    def ensure_pending_request(
        self,
        *,
        org_type: OrgType,
        org_id: str,
        applicant_user_id: int,
        role: str = "member",
        department_id: Optional[str] = None,
        apply_message: Optional[str] = None,
    ) -> OrgJoinRequest:
        """确保用户对指定资源有一条待审批的审批单，如果之前的申请已经结束，则会创建新的审批单"""

        pending_key = self._build_pending_key(
            org_type=org_type,
            org_id=org_id,
            applicant_user_id=applicant_user_id,
        )
        existing = self.repo.get_pending(pending_key=pending_key, for_update=True)
        if existing:
            return existing
        join_req = OrgJoinRequest(
            org_type=org_type.value,
            org_id=org_id,
            applicant_user_id=applicant_user_id,
            department_id=department_id,
            role=role,
            status=ApprovalStatus.PENDING.value,
            apply_message=apply_message,
            pending_key=pending_key,
        )
        try:
            with self.db.begin_nested():
                self.repo.add(request=join_req)
            return join_req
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

    def audit_request(
        self, *, request_id: str, reviewer_id: int, audit_in: OrgJoinRequestAudit
    ) -> Optional[bool]:
        """审批单据（包含拒绝/同意）"""
        # 开启锁防止并发审批
        access_request = self.get_by_id_or_404(request_id, for_update=True)
        # 权限校验
        self.permission_service.ensure_org_admin(
            org_id=access_request.org_id,
            org_type=access_request.org_type,
            user_id=reviewer_id
        )
        if access_request.status != ApprovalStatus.PENDING.value:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该申请已被处理，无法重复操作")

        if audit_in.status == ApprovalStatus.APPROVED:
            # 加入到组织
            if access_request.org_type == OrgType.SPACE.value:
                # 空间成员，
                dept_id = access_request.department_id
                if dept_id and not self.space_dept_repo.get_by_id(space_id=access_request.org_id, dept_id=dept_id):
                    dept_id = None
                self.space_member_service.add_or_restore_member(
                    space_id=access_request.org_id,
                    data=SpaceMemberAdd(
                        user_id=access_request.applicant_user_id,
                        role=access_request.role,
                        department_ids=[dept_id]
                        if dept_id
                        else [],
                    ),
                    ignore_if_exists=True,
                )
            elif access_request.org_type == OrgType.TEAM.value:
                # 预留团队成员加入
                pass
        # 更新审批单状态
        access_request.status = audit_in.status.value
        access_request.reviewed_by = reviewer_id
        access_request.reviewed_at = datetime.now()
        # 释放pending唯一键
        access_request.pending_key = None
        self.db.commit()
        return True

    def cancel_request(
        self, *, request_id: str, applicant_user_id: int
    ) -> Optional[bool]:
        """申请人主动取消"""
        access_request = self.get_by_id_or_404(request_id, for_update=True)
        if access_request.applicant_user_id != applicant_user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="无权限取消其他用户的申请"
            )
        if access_request.status == ApprovalStatus.CANCELLED.value:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="当前申请已取消，请勿重复操作"
            )
        if access_request.status != ApprovalStatus.PENDING.value:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="当前申请状态不允许取消"
            )

        access_request.status = ApprovalStatus.CANCELLED.value
        access_request.reviewed_by = None
        access_request.reviewed_at = None
        access_request.pending_key = None
        self.db.commit()
        return True
