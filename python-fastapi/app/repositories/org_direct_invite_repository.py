from app.common.enums import MemberInviteStatus, OrgType
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from app.models.org_direct_invite import OrgDirectInvite
from typing import Optional, Sequence
from app.common.pagination import paginate_query
from app.schemas.response import PaginationQuery
from app.models.user import User

class OrgDirectInviteRepository:
    """组织定向邀请请求数据访问层"""

    def __init__(self, db: Session):
        self.db = db
    
    def count_pending_by_org(self, * , org_id: str, org_type: OrgType) -> int:
        return self.db.query(OrgDirectInvite).filter(
            OrgDirectInvite.org_id == org_id,
            OrgDirectInvite.org_type == org_type.value,
            OrgDirectInvite.status == MemberInviteStatus.PENDING.value,
        ).count()

    def paginate_by_org(self,*, org_type: OrgType, org_id: str, status: Optional[MemberInviteStatus] = None,department_ids: Optional[list[str]] = None, keyword: Optional[str] = None, page:int = 1, page_size:int = 20 ) -> tuple[Sequence[OrgDirectInvite], int, bool]:
        query = (self.db.query(OrgDirectInvite).options(
            joinedload(OrgDirectInvite.inviter),
            joinedload(OrgDirectInvite.invitee)
        ).filter(
            OrgDirectInvite.org_type == org_type.value,
            OrgDirectInvite.org_id == org_id,
        ))
        if status is not None:
            query = query.filter(OrgDirectInvite.status == status.value)
        if department_ids:
            query = query.filter(OrgDirectInvite.department_id.in_(department_ids))
        if keyword and keyword.strip():
            # 支持邮箱、用户名、昵称(注：这里邮箱是按照填写的，名字昵称需要注册后才能搜出来)
            kw = f"%{keyword.strip()}%"
            query = query.outerjoin(User, User.id == OrgDirectInvite.invitee_user_id).filter(
                or_(
                    OrgDirectInvite.invitee_email.ilike(kw),
                    User.username.ilike(kw),
                    User.nickname.ilike(kw),
                )
            )
        query = query.order_by(
            OrgDirectInvite.created_at.desc()
        )
        return paginate_query(query, PaginationQuery(page=page, page_size=page_size))

    def get_by_id(
        self, *, id: str, for_update: bool = False
    ) -> Optional[OrgDirectInvite]:
        query = self.db.query(OrgDirectInvite).filter(OrgDirectInvite.id == id)
        if for_update:
            query = query.with_for_update()
        return query.first()

    def get_by_token(
        self, *, token: str, for_update: bool = False
    ) -> Optional[OrgDirectInvite]:
        query = self.db.query(OrgDirectInvite).filter(OrgDirectInvite.token == token)
        if for_update:
            query = query.with_for_update()
        return query.first()    

    def get_pending(
        self, *, pending_key: str, for_update: bool = False
    ) -> Optional[OrgDirectInvite]:
        query = self.db.query(OrgDirectInvite).filter(
            OrgDirectInvite.pending_key == pending_key,
            OrgDirectInvite.status == MemberInviteStatus.PENDING.value,
        )
        if for_update:
            query = query.with_for_update()
        return query.first()

