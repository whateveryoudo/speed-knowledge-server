from enum import Enum
from typing import Union, TypeAlias
from .knowledge import KnowledgeAbility
from .document import DocumentAbility
from .space import SpaceAbility


class PermissionScopeType(str, Enum):
    """权限作用域类型"""

    KNOWLEDGE = "knowledge"  # 知识库
    DOCUMENT = "document"  # 文档
    SPACE = "space"  # 空间
    TEAM = "team"  # 团队


class CommonPinTargetType(str, Enum):
    """常用 Pin 目标类型"""

    KNOWLEDGE = "knowledge"  # 知识库
    TEAM = "team"  # 团队


AbilityKey: TypeAlias = KnowledgeAbility | DocumentAbility | SpaceAbility
