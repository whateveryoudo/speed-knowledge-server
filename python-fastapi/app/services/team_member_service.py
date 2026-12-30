from typing import Sequence
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from app.common.enums import SpaceMemberRole, TeamMemberRole
from app.common.utils import to_enum_value, to_enum_values
from app.models.space_department import SpaceDepartment, SpaceDepartmentMember
from app.models.space_member import SpaceMember
from app.models.team_member import TeamMember
from app.repositories import TeamMemberRepository
from app.repositories.space_department_repository import SpaceDepartmentRepository
from app.schemas.team_member import (
    TeamMemberBatchAdd,
    TeamMemberCreate,
    TeamMemberItemResponse,
    TeamMemberListResponse,
    TeamMemberQuery,
    TeamMemberResponse,
)
from app.schemas.user import UserBrief


class TeamMemberService:
    """团队成员服务(这里不添加软删除)"""

    def __init__(self, db: Session):
        self.db = db
        self.repo = TeamMemberRepository(db)
        self.space_dept_repo = SpaceDepartmentRepository(db)

    def add_member(
        self, team_member_create: TeamMemberCreate, *, commit: bool = True
    ) -> TeamMemberResponse:
        team_member_row = TeamMember(**team_member_create.model_dump())
        self.db.add(team_member_row)
        self.db.flush()
        if commit:
            self.db.commit()
            self.db.refresh(team_member_row)
        return team_member_row

    def ensure_member_role(
        self,
        *,
        team_id: str,
        user_id: int,
        allow_roles: Sequence[TeamMemberRole] | TeamMemberRole | None = None,
    ) -> TeamMember:
        """校验团队成员以及角色权限"""
        member = self.repo.get_by_team_and_user(team_id, user_id)
        if member is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="你不是团队成员")
        if allow_roles is not None:
            allowed_set = to_enum_values(allow_roles)
            if to_enum_value(member.role) not in allowed_set:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN, detail="你无权执行此操作"
                )
        return member

    def list_members(
        self, *, team_id: str, space_id: str, query_in: TeamMemberQuery
    ) -> TeamMemberListResponse:
        """分页查询团队成员列表（含空间所属部门名称）"""
        query = self.repo.build_members_query(
            team_id=team_id,
            roles=query_in.roles,
            keyword=query_in.keyword,
        )
        total = query.count()
        rows = (
            query.order_by(TeamMember.created_at.asc())
            .offset(query_in.skip)
            .limit(query_in.limit)
            .all()
        )

        user_ids = [r.user_id for r in rows]
        dept_rows = self.space_dept_repo.list_dept_rows_by_user_ids(
            space_id=space_id, user_ids=user_ids
        )
        dept_map: dict[int, list[str]] = {uid: [] for uid in user_ids}
        for uid, _dept_id, dept_name in dept_rows:
            dept_map[uid].append(dept_name)

        items = [
            TeamMemberItemResponse(
                id=r.id,
                role=r.role,
                user=UserBrief.model_validate(r.user),
                department_names=dept_map.get(r.user_id, []),
                created_at=r.created_at,
            )
            for r in rows
        ]
        return TeamMemberListResponse(
            items=items,
            total=total,
            has_more=(query_in.skip + len(items)) < total,
            page=query_in.page,
            page_size=query_in.page_size,
        )

    def _resolve_department_user_ids(
        self, *, space_id: str, department_ids: list[str]
    ) -> list[int]:
        """Resolve active non-external space user IDs under the given departments and their descendants."""
        unique_dept_ids = list(dict.fromkeys(department_ids))
        if not unique_dept_ids:
            return []

        valid_root_ids = [
            did
            for (did,) in self.db.query(SpaceDepartment.id)
            .filter(
                SpaceDepartment.space_id == space_id,
                SpaceDepartment.id.in_(unique_dept_ids),
            )
            .all()
        ]
        if not valid_root_ids:
            return []

        all_dept_ids: set[str] = set(valid_root_ids)
        for root_id in valid_root_ids:
            sub_ids = self.space_dept_repo.get_all_sub_dept_ids(
                space_id=space_id, root_dept_id=root_id
            )
            all_dept_ids.update(sub_ids)

        rows = (
            self.db.query(SpaceMember.user_id)
            .join(
                SpaceDepartmentMember,
                SpaceDepartmentMember.space_member_id == SpaceMember.id,
            )
            .filter(
                SpaceMember.space_id == space_id,
                SpaceMember.deleted_at.is_(None),
                SpaceMember.role != SpaceMemberRole.EXTERNAL,
                SpaceDepartmentMember.department_id.in_(all_dept_ids),
            )
            .distinct()
            .all()
        )
        return [uid for (uid,) in rows]

    def batch_add_members(
        self,
        *,
        team_id: str,
        space_id: str,
        data: TeamMemberBatchAdd,
        commit: bool = True,
    ) -> list[TeamMember]:
        """Batch add active space members (by user IDs and/or department IDs) to the team, skipping existing members."""
        if data.role == TeamMemberRole.OWNER:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="不能直接添加为团队所有者"
            )
        dept_user_ids = self._resolve_department_user_ids(
            space_id=space_id, department_ids=data.department_ids
        )
        unique_user_ids = list(dict.fromkeys([*data.user_ids, *dept_user_ids]))
        if not unique_user_ids:
            return []

        valid_user_ids = {
            uid
            for (uid,) in self.db.query(SpaceMember.user_id)
            .filter(
                SpaceMember.space_id == space_id,
                SpaceMember.deleted_at.is_(None),
                SpaceMember.user_id.in_(unique_user_ids),
            )
            .all()
        }
        existing_user_ids = self.repo.list_existing_user_ids(
            team_id=team_id, user_ids=list(valid_user_ids)
        )

        added: list[TeamMember] = []
        for uid in unique_user_ids:
            if uid not in valid_user_ids or uid in existing_user_ids:
                continue
            row = TeamMember(team_id=team_id, user_id=uid, role=data.role)
            self.db.add(row)
            added.append(row)

        if commit:
            self.db.commit()
        else:
            self.db.flush()
        return added

    def update_role(
        self, *, team_id: str, member_id: str, new_role: TeamMemberRole
    ) -> TeamMember:
        member = self.repo.get_by_id_and_team(member_id, team_id)
        if member is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="团队成员不存在")
        if new_role == TeamMemberRole.OWNER:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="不能直接设置为团队所有者"
            )
        if member.role == TeamMemberRole.OWNER:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="团队所有者不能直接降级"
            )
        member.role = new_role
        self.db.commit()
        self.db.refresh(member)
        return member

    def remove_member(
        self, *, team_id: str, member_id: str, operator_user_id: int
    ) -> bool:
        member = self.repo.get_by_id_and_team(member_id, team_id)
        if member is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="团队成员不存在")
        if member.role == TeamMemberRole.OWNER:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="团队所有者不能直接退出或被移除"
            )
        if member.user_id != operator_user_id:
            self.ensure_member_role(
                team_id=team_id,
                user_id=operator_user_id,
                allow_roles=[TeamMemberRole.OWNER, TeamMemberRole.ADMIN],
            )
        self.db.delete(member)
        self.db.commit()
        return True
