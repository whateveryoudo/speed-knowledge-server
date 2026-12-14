from app.common.enums import ApprovalStatus, OrgType
from sqlalchemy.orm import Session
from app.models.org_join_request import OrgJoinRequest
from typing import Optional, Sequence
from sqlalchemy.orm import joinedload
from app.common.pagination import paginate_query
from app.schemas.response import PaginationQuery
from app.models.user import User
from sqlalchemy import or_

class OrgJoinRequestRepository:
    """组织审批请求数据访问层"""

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(
        self, *, id: str, for_update: bool = False
    ) -> Optional[OrgJoinRequest]:
        query = self.db.query(OrgJoinRequest).filter(OrgJoinRequest.id == id)
        if for_update:
            query = query.with_for_update()
        return query.first()

    def get_pending(
        self, *, pending_key: str, for_update: bool = False
    ) -> Optional[OrgJoinRequest]:
        query = self.db.query(OrgJoinRequest).filter(
            OrgJoinRequest.pending_key == pending_key,
            OrgJoinRequest.status == ApprovalStatus.PENDING.value,
        )
        if for_update:
            query = query.with_for_update()
        return query.first()

    def count_pending_by_org(self, * , org_id: str, org_type: OrgType) -> int:
        return self.db.query(OrgJoinRequest).filter(
            OrgJoinRequest.org_id == org_id,
            OrgJoinRequest.org_type == org_type.value,
            OrgJoinRequest.status == ApprovalStatus.PENDING.value,
        ).count()

    def add(self, *, request: OrgJoinRequest) -> OrgJoinRequest:
        self.db.add(request)
        self.db.flush()
        return request

    def paginate_by_org(
        self,*,org_type: OrgType,org_id: str,status: Optional[ApprovalStatus] = None,
        department_ids:Optional[list[str]] = None, keyword:Optional[str] = None,
        page:int = 1, page_size:int = 20,
    ) -> tuple[Sequence[OrgJoinRequest], int, bool]:
        query = (self.db.query(OrgJoinRequest).options(
            joinedload(OrgJoinRequest.applicant),
            joinedload(OrgJoinRequest.reviewer)
        ).filter(
            OrgJoinRequest.org_type == org_type.value,
            OrgJoinRequest.org_id == org_id,
        ))
        if status is not None:
            query = query.filter(OrgJoinRequest.status == status.value)
        if department_ids:
            query = query.filter(OrgJoinRequest.department_id.in_(department_ids))
        if keyword and keyword.strip():
            kw = f"%{keyword.strip()}%"
            query = query.join(User, User.id == OrgJoinRequest.applicant_user_id).filter(
                or_(
                    User.email.ilike(kw),
                    User.username.ilike(kw),
                    User.nickname.ilike(kw),
                )
            )
        query = query.order_by(
            OrgJoinRequest.created_at.desc()
        )
        return paginate_query(query, PaginationQuery(page=page, page_size=page_size))