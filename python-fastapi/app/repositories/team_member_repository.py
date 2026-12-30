from typing import Optional
from sqlalchemy import or_
from sqlalchemy.orm import Query, Session, joinedload
from app.common.enums import TeamMemberRole
from app.models.team_member import TeamMember
from app.models.user import User
from app.repositories import BaseRepository


class TeamMemberRepository(BaseRepository[TeamMember]):
    def __init__(self, db: Session) -> None:
        super().__init__(db, TeamMember)

    def get_by_team_and_user(self, team_id: str, user_id: int) -> Optional[TeamMember]:
        return (
            self.db.query(TeamMember)
            .filter(
                TeamMember.team_id == team_id,
                TeamMember.user_id == user_id,
            )
            .first()
        )

    def get_by_id_and_team(self, member_id: str, team_id: str) -> Optional[TeamMember]:
        return (
            self.db.query(TeamMember)
            .filter(
                TeamMember.id == member_id,
                TeamMember.team_id == team_id,
            )
            .first()
        )

    def build_members_query(
        self,
        *,
        team_id: str,
        roles: list[TeamMemberRole] | None = None,
        keyword: str | None = None,
    ) -> Query:
        query = (
            self.db.query(TeamMember)
            .join(User, User.id == TeamMember.user_id)
            .options(joinedload(TeamMember.user))
            .filter(TeamMember.team_id == team_id)
        )
        if roles:
            query = query.filter(TeamMember.role.in_(roles))
        if keyword and keyword.strip():
            kw = f"%{keyword.strip()}%"
            query = query.filter(or_(User.username.like(kw), User.nickname.like(kw)))
        return query

    def list_existing_user_ids(self, *, team_id: str, user_ids: list[int]) -> set[int]:
        if not user_ids:
            return set()
        return {
            uid
            for (uid,) in self.db.query(TeamMember.user_id)
            .filter(
                TeamMember.team_id == team_id,
                TeamMember.user_id.in_(user_ids),
            )
            .all()
        }
