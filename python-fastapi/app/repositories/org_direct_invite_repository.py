from app.common.enums import MemberInviteStatus, OrgType
from sqlalchemy.orm import Session
from app.models.org_direct_invite import OrgDirectInvite
from typing import Optional, Sequence


class OrgDirectInviteRepository:
    """组织定向邀请请求数据访问层"""

    def __init__(self, db: Session):
        self.db = db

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
