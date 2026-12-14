"""组织审批记录路由"""

from fastapi import APIRouter, Depends, Query
from app.models.user import User
from typing import Optional
from sqlalchemy.orm import Session
from app.schemas.org_join_request import (
    OrgJoinRequestAudit,
    OrgJoinRequestItem
)
from app.core.deps import get_current_user, get_db
from app.services.org_join_request_service import OrgJoinRequestService
from app.schemas.response import PaginationResponse
from app.common.enums import OrgType, ApprovalStatus


router = APIRouter()

@router.get(
    "/{org_type}/{org_id}/list",
    response_model=PaginationResponse[OrgJoinRequestItem],
)
def list_org_join_requests(
    org_type: OrgType,
    org_id: str,
    status: Optional[ApprovalStatus] = Query(default=ApprovalStatus.PENDING),
    department_ids: Optional[list[str]] = Query(default=None),
    keyword: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PaginationResponse[OrgJoinRequestItem]:
    """获取待审批的分页列表"""
    return OrgJoinRequestService(db).list_requests(
        org_id=org_id,
        org_type=org_type,
        operator_id=current_user.id,
        approval_status=status,
        department_ids=department_ids,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )


@router.post("/{request_id}/audit")
def audit_org_join_request(
    request_id: str,
    audit_in: OrgJoinRequestAudit,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Optional[bool]:
    """审批:通过/拒绝"""
    return OrgJoinRequestService(db).audit_request(
        request_id=request_id,
        reviewer_id=current_user.id,
        audit_in=audit_in
    )

@router.post("/{request_id}/cancel")
def cancel_resource_access_request(
    request_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Optional[bool]:
    """申请人取消自己待审批的申请"""
    return OrgJoinRequestService(db).cancel_request(
        request_id=request_id,
        applicant_user_id=current_user.id,
    )
