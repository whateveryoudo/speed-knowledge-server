"""清理现有的知识库和文档权限

Revision ID: 3cf5718366fb
Revises: 5fa697dc1ca5
Create Date: 2026-12-21 16:27:51.628221

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "3cf5718366fb"
down_revision: Union[str, None] = "5fa697dc1ca5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 先删除能力表数据
    op.execute(
        """
        DELETE pa FROM permission_abilities pa INNER JOIN permission_groups pg ON pa.permission_group_id = pg.id WHERE pg.scope_type IN ('knowledge', 'document')
        """
    )
    # 清理权限组
    op.execute(
        """
        DELETE FROM permission_groups  
        WHERE scope_type IN ('knowledge', 'document')
        """
    )


def downgrade() -> None:
    pass
