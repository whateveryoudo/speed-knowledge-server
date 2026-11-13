from sqlalchemy.orm import joinedload
from app.common.enums import OrgType
from sqlalchemy.orm import Session
from app.models.org_invite_link import OrgInviteLink
from typing import Optional


class OrgInviteLinkRepository:
    """组织邀请数据访问层"""

    def __init__(self, db: Session):
        self.db = db

    def get_by_user(
        self,
        *,
        org_type: OrgType,
        org_id: str,
        inviter_id: int,
        for_update: bool = False,
    ) -> Optional[OrgInviteLink]:
        query = self.db.query(OrgInviteLink).filter(
            OrgInviteLink.org_id == org_id,
            OrgInviteLink.org_type == org_type.value,
            OrgInviteLink.inviter_id == inviter_id,
        )
        if for_update:
            query = query.with_for_update()
        return query.first()

    def get_by_token(
        self, token: str, for_update: bool = False
    ) -> Optional[OrgInviteLink]:
        query = (
            self.db.query(OrgInviteLink)
            .options(joinedload(OrgInviteLink.inviter))
            .filter(OrgInviteLink.token == token)
        )
        if for_update:
            query = query.with_for_update()
        return query.first()

    def add(self, invitation: OrgInviteLink) -> OrgInviteLink:
        self.db.add(invitation)
        self.db.flush()
        return invitation
