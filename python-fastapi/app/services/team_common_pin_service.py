from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi import HTTPException, status
from app.common.enums import CommonPinTargetType
from app.common.utils import is_duplicate_entry, next_order_index
from app.models.knowledge import Knowledge
from app.models.common_pin import CommonPin
from app.models.team import Team
from app.models.team_member import TeamMember
from app.schemas.team import TeamListItemResponse, TeamResponse
from app.schemas.team_common_pin import TeamCommonPinResponse


class TeamCommonPinService:
    """常用团队 Pin 服务（复用多态 common_pin 表）"""

    TARGET_TYPE = CommonPinTargetType.TEAM.value

    def __init__(self, db: Session):
        self.db = db

    def _build_team_item(
        self,
        *,
        team: Team,
        role,
        member_count: int,
        knowledge_count: int,
    ) -> TeamListItemResponse:
        base_team = TeamResponse.model_validate(team)
        return TeamListItemResponse(
            **base_team.model_dump(),
            my_role=role,
            member_count=member_count,
            knowledge_count=knowledge_count,
            is_joined=True,
            is_pinned=True,
        )

    def _build_response(
        self,
        *,
        pin: CommonPin,
        team: Team,
        role,
        member_count: int,
        knowledge_count: int,
    ) -> TeamCommonPinResponse:
        return TeamCommonPinResponse(
            id=pin.id,
            team_id=pin.target_id,
            user_id=pin.user_id,
            order_index=pin.order_index,
            created_at=pin.created_at,
            updated_at=pin.updated_at,
            team=self._build_team_item(
                team=team,
                role=role,
                member_count=member_count,
                knowledge_count=knowledge_count,
            ),
        )

    def get_by_team_id_and_user_id(
        self, team_id: str, user_id: int
    ) -> CommonPin | None:
        return (
            self.db.query(CommonPin)
            .filter(
                CommonPin.target_type == self.TARGET_TYPE,
                CommonPin.target_id == team_id,
                CommonPin.user_id == user_id,
            )
            .first()
        )

    def create(
        self, *, team_id: str, user_id: int, space_id: str, commit: bool = True
    ) -> TeamCommonPinResponse:
        """设为常用团队（要求当前用户是该团队成员且属于当前空间）"""
        row = (
            self.db.query(Team, TeamMember.role)
            .join(TeamMember, TeamMember.team_id == Team.id)
            .filter(
                Team.id == team_id,
                Team.space_id == space_id,
                Team.deleted_at.is_(None),
                TeamMember.user_id == user_id,
            )
            .first()
        )
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="团队不存在或你不是团队成员"
            )
        team, role = row
        member_count = (
            self.db.query(TeamMember).filter(TeamMember.team_id == team.id).count()
        )
        knowledge_count = (
            self.db.query(Knowledge)
            .filter(Knowledge.team_id == team.id, Knowledge.deleted_at.is_(None))
            .count()
        )

        existing = self.get_by_team_id_and_user_id(team.id, user_id)
        if existing is not None:
            return self._build_response(
                pin=existing,
                team=team,
                role=role,
                member_count=member_count,
                knowledge_count=knowledge_count,
            )

        new_record = CommonPin(
            target_type=self.TARGET_TYPE,
            target_id=team.id,
            user_id=user_id,
            order_index=next_order_index(
                self.db,
                CommonPin,
                user_id=user_id,
                target_type=self.TARGET_TYPE,
            ),
        )
        self.db.add(new_record)
        if not commit:
            self.db.flush()
            return self._build_response(
                pin=new_record,
                team=team,
                role=role,
                member_count=member_count,
                knowledge_count=knowledge_count,
            )
        try:
            self.db.commit()
        except IntegrityError as e:
            self.db.rollback()
            if not is_duplicate_entry(e):
                raise
            existing = self.get_by_team_id_and_user_id(team.id, user_id)
            if existing is None:
                raise
            return self._build_response(
                pin=existing,
                team=team,
                role=role,
                member_count=member_count,
                knowledge_count=knowledge_count,
            )
        self.db.refresh(new_record)
        return self._build_response(
            pin=new_record,
            team=team,
            role=role,
            member_count=member_count,
            knowledge_count=knowledge_count,
        )

    def get_list_by_user_id(
        self, user_id: int, *, space_id: str
    ) -> list[TeamCommonPinResponse]:
        """获取当前空间下用户的常用团队列表"""
        rows = (
            self.db.query(CommonPin, Team, TeamMember.role)
            .join(Team, CommonPin.target_id == Team.id)
            .join(TeamMember, TeamMember.team_id == Team.id)
            .filter(
                CommonPin.target_type == self.TARGET_TYPE,
                CommonPin.user_id == user_id,
                Team.space_id == space_id,
                Team.deleted_at.is_(None),
                TeamMember.user_id == user_id,
            )
            .order_by(CommonPin.order_index.asc())
            .all()
        )
        if not rows:
            return []

        team_ids = [team.id for _, team, _ in rows]
        member_counts = dict(
            self.db.query(TeamMember.team_id, func.count(TeamMember.id))
            .filter(TeamMember.team_id.in_(team_ids))
            .group_by(TeamMember.team_id)
            .all()
        )
        knowledge_counts = dict(
            self.db.query(Knowledge.team_id, func.count(Knowledge.id))
            .filter(Knowledge.team_id.in_(team_ids), Knowledge.deleted_at.is_(None))
            .group_by(Knowledge.team_id)
            .all()
        )
        return [
            self._build_response(
                pin=pin,
                team=team,
                role=role,
                member_count=member_counts.get(team.id, 0),
                knowledge_count=knowledge_counts.get(team.id, 0),
            )
            for pin, team, role in rows
        ]

    def delete_by_team_id_and_user_id(self, team_id: str, user_id: int) -> bool:
        """取消常用团队"""
        record = self.get_by_team_id_and_user_id(team_id, user_id)
        if not record:
            return False
        self.db.delete(record)
        self.db.commit()
        return True
