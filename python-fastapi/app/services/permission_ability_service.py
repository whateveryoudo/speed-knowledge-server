from fastapi import HTTPException, status
from typing import List, Union
from sqlalchemy.orm import Session
from app.models.document import Document
from app.models.space import Space
from app.models.knowledge import Knowledge
from sqlalchemy.dialects.mysql import insert as mysql_insert
from app.common.enums import (
    ResourceRole,
    KnowledgeAbility,
    DocumentAbility,
    PermissionScopeType,
    AbilityKey,
    SpaceAbility,
    SpaceMemberRole,
)
from app.schemas.permission_ability import (
    PermissionAbilityCreateByRole,
)
from app.repositories.permission_group_repository import PermissionGroupRepository
from app.models.permission_ability import PermissionAbility
from uuid import uuid4


class PermissionAbilityService:
    """权限能力服务"""

    # 空间角色能力映射
    __default_space_abilities_dict = {
        SpaceMemberRole.OWNER: {
            SpaceAbility.CREATE_TEAM: True,
            SpaceAbility.INVITE_EXTERNAL_VIA_LINK: True,
        },
        SpaceMemberRole.ADMIN: {
            SpaceAbility.CREATE_TEAM: True,
            SpaceAbility.INVITE_EXTERNAL_VIA_LINK: True,
        },
        SpaceMemberRole.MEMBER: {
            SpaceAbility.CREATE_TEAM: True,
            SpaceAbility.INVITE_EXTERNAL_VIA_LINK: False,
        },
        SpaceMemberRole.EXTERNAL: {
            SpaceAbility.CREATE_TEAM: False,
            SpaceAbility.INVITE_EXTERNAL_VIA_LINK: False,
        },
    }
    # 角色权限能力映射(知识库本身能力)
    __default_knowledge_abilities_dict = {
        ResourceRole.ADMIN: {
            KnowledgeAbility.CREATE_BOOK: True,
            KnowledgeAbility.CREATE_BOOK_COLLABORATOR: True,
            KnowledgeAbility.EXPORT_BOOK: True,
            KnowledgeAbility.DELETE_BOOK: True,
            KnowledgeAbility.READ_BOOK: True,
            KnowledgeAbility.MODIFY_BOOK_SETTING: True,
            KnowledgeAbility.SHARE_BOOK: True,
            KnowledgeAbility.MODIFY_BOOK_PERMISSION: True,
            KnowledgeAbility.CREATE_DOCUMENT: True,
        },
        ResourceRole.EDIT: {
            KnowledgeAbility.CREATE_BOOK: False,
            KnowledgeAbility.CREATE_BOOK_COLLABORATOR: False,
            KnowledgeAbility.EXPORT_BOOK: True,
            KnowledgeAbility.DELETE_BOOK: False,
            KnowledgeAbility.READ_BOOK: True,
            KnowledgeAbility.MODIFY_BOOK_SETTING: False,
            KnowledgeAbility.SHARE_BOOK: True,
            KnowledgeAbility.MODIFY_BOOK_PERMISSION: False,
            KnowledgeAbility.CREATE_DOCUMENT: True,
        },
        ResourceRole.READ: {
            KnowledgeAbility.CREATE_BOOK: False,
            KnowledgeAbility.CREATE_BOOK_COLLABORATOR: False,
            KnowledgeAbility.EXPORT_BOOK: False,
            KnowledgeAbility.DELETE_BOOK: False,
            KnowledgeAbility.READ_BOOK: True,
            KnowledgeAbility.MODIFY_BOOK_SETTING: False,
            KnowledgeAbility.SHARE_BOOK: False,
            KnowledgeAbility.MODIFY_BOOK_PERMISSION: False,
            KnowledgeAbility.CREATE_DOCUMENT: False,
        },
    }
    # 这里拆分成两套矩阵能力
    __knowledge_document_abilities_dict = {
        ResourceRole.ADMIN: {
            DocumentAbility.DOC_READ: True,
            DocumentAbility.DOC_EDIT: True,
            DocumentAbility.DOC_DELETE: True,
            DocumentAbility.DOC_SHARE: True,
            DocumentAbility.DOC_COMMENT: True,
            DocumentAbility.DOC_EXPORT: True,
        },
        ResourceRole.EDIT: {
            DocumentAbility.DOC_READ: True,
            DocumentAbility.DOC_EDIT: True,
            DocumentAbility.DOC_DELETE: False,
            DocumentAbility.DOC_SHARE: True,
            DocumentAbility.DOC_COMMENT: True,
            DocumentAbility.DOC_EXPORT: True,
        },
        ResourceRole.READ: {
            DocumentAbility.DOC_READ: True,
            DocumentAbility.DOC_EDIT: False,
            DocumentAbility.DOC_DELETE: False,
            DocumentAbility.DOC_SHARE: False,
            DocumentAbility.DOC_COMMENT: True,
            DocumentAbility.DOC_EXPORT: False,
        },
    }
    # 单篇文档直接授权能力
    __direct_document_abilities_dict = {
        ResourceRole.EDIT: {
            DocumentAbility.DOC_READ: True,
            DocumentAbility.DOC_EDIT: True,
            DocumentAbility.DOC_DELETE: False,
            DocumentAbility.DOC_SHARE: False,
            DocumentAbility.DOC_COMMENT: True,
            DocumentAbility.DOC_EXPORT: True,
        },
        ResourceRole.READ: {
            DocumentAbility.DOC_READ: True,
            DocumentAbility.DOC_EDIT: False,
            DocumentAbility.DOC_DELETE: False,
            DocumentAbility.DOC_SHARE: False,
            DocumentAbility.DOC_COMMENT: True,
            DocumentAbility.DOC_EXPORT: False,
        },
    }

    CONFIGURABLE_KNOWLEDGE_EDIT_ABILITIES = {
        KnowledgeAbility.MODIFY_BOOK_PERMISSION,
        KnowledgeAbility.MODIFY_BOOK_SETTING,
        KnowledgeAbility.EXPORT_BOOK,
        KnowledgeAbility.SHARE_BOOK,
        DocumentAbility.DOC_SHARE,
        DocumentAbility.DOC_EXPORT,
    }
    CONFIGURABLE_SPACE_MEMBER_ABILITIES = {
        SpaceAbility.CREATE_TEAM,
        SpaceAbility.INVITE_EXTERNAL_VIA_LINK,
    }

    def __init__(self, db: Session):
        self.db = db
        self.permission_group_repo = PermissionGroupRepository(db)

    @classmethod
    def get_default_abilities(
        cls, *, scope_type: PermissionScopeType, role_key: ResourceRole
    ) -> dict:
        """获取基准权限字典（返回拷贝）"""
        if scope_type == PermissionScopeType.KNOWLEDGE:
            # 知识库需要合并知识库和文档的权限能力
            return {
                **cls.__default_knowledge_abilities_dict.get(role_key, {}),
                **cls.__knowledge_document_abilities_dict.get(role_key, {}),
            }

        if scope_type == PermissionScopeType.DOCUMENT:
            if role_key not in (ResourceRole.EDIT, ResourceRole.READ):
                return {}
            return dict(cls.__direct_document_abilities_dict.get(role_key, {}))
        if scope_type == PermissionScopeType.SPACE:
            return dict(cls.__default_space_abilities_dict.get(role_key, {}))
        return {}

    def _upsert_group_abilities(
        self,
        *,
        scope_type: PermissionScopeType,
        scope_id: str,
        role_key: str,
        group_name: str,
        updates: dict[AbilityKey, bool],
        configurable_abilities: set,
    ) -> None:
        """校验能力白名单 + 懒创建权限组+ 并发安全批量upsert"""
        invalid_keys = set(updates) - configurable_abilities
        if invalid_keys:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"存在不可配置的权限项：{[k.value for k in invalid_keys]}",
            )
        if not updates:
            return
        group = self.permission_group_repo.get_or_create_by_scope_role(
            scope_type=scope_type, scope_id=scope_id, role_key=role_key, name=group_name
        )
        rows = [
            {
                "id": str(uuid4()),
                "permission_group_id": group.id,
                "ability_key": ability_key.value,
                "enabled": enabled,
            }
            for ability_key, enabled in updates.items()
        ]
        stmt = mysql_insert(PermissionAbility).values(rows)
        stmt = stmt.on_duplicate_key_update(enabled=stmt.inserted.enabled)
        self.db.execute(stmt)
        self.db.flush()

    def update_knowledge_edit_abilities(
        self,
        *,
        knowledge: Knowledge,
        updates: dict[Union[KnowledgeAbility, DocumentAbility], bool],
    ) -> None:
        """更新知识库edit角色的可配置能力"""
        self._upsert_group_abilities(
            scope_type=PermissionScopeType.KNOWLEDGE,
            scope_id=str(knowledge.id),
            role_key=ResourceRole.EDIT.value,
            group_name=f"{knowledge.name}({knowledge.slug})-可编辑",
            updates=updates,
            configurable_abilities=self.CONFIGURABLE_KNOWLEDGE_EDIT_ABILITIES,
        )

    def update_space_member_abilities(
        self,
        *,
        space: Space,
        updates: dict[SpaceAbility, bool],
    ) -> None:
        """更新空间成员角色的可配置能力"""
        self._upsert_group_abilities(
            scope_type=PermissionScopeType.SPACE,
            scope_id=space.id,
            role_key=SpaceMemberRole.MEMBER.value,
            group_name=f"{space.name}-成员",
            updates=updates,
            configurable_abilities=self.CONFIGURABLE_SPACE_MEMBER_ABILITIES,
        )

    @classmethod
    def get_guest_readonly_abilities(cls) -> dict:
        """用于获取游客的权限能力(全部只读)"""
        return {
            **cls.__default_knowledge_abilities_dict[ResourceRole.READ],
            **cls.__knowledge_document_abilities_dict[ResourceRole.READ],
            # 游客不允许评论(这里是匿名游客)
            DocumentAbility.DOC_COMMENT: False,
        }


    def create_permission_abilities_by_role(
        self, permission_ability_in: PermissionAbilityCreateByRole
    ) -> None:
        """创建权限能力(通过角色)"""
        scope_type = permission_ability_in.scope_type
        try:
            role_key = ResourceRole(permission_ability_in.role_key)
        except ValueError as e:
            raise ValueError(f"不支持的角色标识: {permission_ability_in.role_key}") from e
        if scope_type == PermissionScopeType.KNOWLEDGE:
            # 知识库需要合并知识库和文档的权限能力
            permission_abilities = {
                **self.__default_knowledge_abilities_dict[role_key],
                **self.__knowledge_document_abilities_dict[role_key],
            }

        elif scope_type == PermissionScopeType.DOCUMENT:
            if role_key not in (ResourceRole.EDIT, ResourceRole.READ):
                raise ValueError("单篇文档仅支持read/edit角色")
            permission_abilities = self.__direct_document_abilities_dict[role_key]
        else:
            raise ValueError(f"不支持的作用域类型: {scope_type}")
        for ability_key, enabled in permission_abilities.items():
            permission_ability = PermissionAbility(
                permission_group_id=permission_ability_in.permission_group_id,
                ability_key=ability_key.value,
                enabled=enabled,
            )
            self.db.add(permission_ability)
        self.db.flush()

    def add_permission_ability_by_permission_group_id(
        self,
        permission_group_id: str,
        ability_key: AbilityKey,
        enabled: bool,
    ) -> None:
        """通过权限组id,添加权限能力"""
        permission_ability = PermissionAbility(
            permission_group_id=permission_group_id,
            ability_key=ability_key.value,
            enabled=enabled,
        )
        self.db.add(permission_ability)
        self.db.flush()

    def get_multiple_abilities_by_permission_group_ids(
        self, permission_group_ids: List[str]
    ) -> List[PermissionAbility]:
        """通过权限组id列表,批量获取权限能力集合"""
        return (
            self.db.query(PermissionAbility)
            .filter(PermissionAbility.permission_group_id.in_(permission_group_ids))
            .all()
        )

    def get_ability_by_permission_group_id(
        self, permission_group_id: str
    ) -> List[PermissionAbility]:
        """通过权限组id获取权限能力集合"""
        return (
            self.db.query(PermissionAbility)
            .filter(PermissionAbility.permission_group_id == permission_group_id)
            .all()
        )
