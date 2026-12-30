"""common_pin_polymorphic

Revision ID: 4a8b2c9d1e0f
Revises: 3cf5718366fb
Create Date: 2026-12-30 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "4a8b2c9d1e0f"
down_revision: Union[str, None] = "3cf5718366fb"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. 重命名表 knowledge_common_pin -> common_pin
    op.rename_table("knowledge_common_pin", "common_pin")

    # 2. 新增多态列（先允许为空，便于回填历史数据）
    op.add_column(
        "common_pin",
        sa.Column(
            "target_type",
            sa.String(length=20),
            nullable=True,
            comment="目标类型: knowledge/team",
        ),
    )
    op.add_column(
        "common_pin",
        sa.Column(
            "target_id",
            sa.String(length=36),
            nullable=True,
            comment="目标ID",
        ),
    )

    # 3. 回填旧数据
    op.execute(
        """
        UPDATE common_pin
        SET target_type = 'knowledge', target_id = knowledge_id
        WHERE knowledge_id IS NOT NULL
        """
    )

    # 4. 收紧为非空
    op.alter_column(
        "common_pin",
        "target_type",
        existing_type=sa.String(length=20),
        nullable=False,
    )
    op.alter_column(
        "common_pin",
        "target_id",
        existing_type=sa.String(length=36),
        nullable=False,
    )

    # 5. 动态查找并删除 knowledge_id 外键，移除旧唯一约束和索引
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for fk in inspector.get_foreign_keys("common_pin"):
        if "knowledge_id" in (fk.get("constrained_columns") or []) and fk.get("name"):
            op.drop_constraint(fk["name"], "common_pin", type_="foreignkey")

    op.drop_constraint("uix_user_knowledge", "common_pin", type_="unique")
    op.drop_index(
        op.f("ix_knowledge_common_pin_knowledge_id"),
        table_name="common_pin",
    )
    op.drop_column("common_pin", "knowledge_id")

    # 6. 创建新多态唯一约束与索引
    op.create_unique_constraint(
        "uq_common_pin_user_target",
        "common_pin",
        ["user_id", "target_type", "target_id"],
    )
    op.create_index(
        "ix_common_pin_target",
        "common_pin",
        ["target_type", "target_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_common_pin_target_type"),
        "common_pin",
        ["target_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_common_pin_target_id"),
        "common_pin",
        ["target_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_common_pin_target_id"), table_name="common_pin")
    op.drop_index(op.f("ix_common_pin_target_type"), table_name="common_pin")
    op.drop_index("ix_common_pin_target", table_name="common_pin")
    op.drop_constraint("uq_common_pin_user_target", "common_pin", type_="unique")

    op.add_column(
        "common_pin",
        sa.Column(
            "knowledge_id",
            sa.String(length=36),
            nullable=True,
            comment="知识库ID",
        ),
    )
    op.execute(
        """
        DELETE FROM common_pin WHERE target_type != 'knowledge'
        """
    )
    op.execute(
        """
        UPDATE common_pin SET knowledge_id = target_id WHERE target_type = 'knowledge'
        """
    )
    op.alter_column(
        "common_pin",
        "knowledge_id",
        existing_type=sa.String(length=36),
        nullable=False,
    )
    op.create_index(
        op.f("ix_knowledge_common_pin_knowledge_id"),
        "common_pin",
        ["knowledge_id"],
        unique=False,
    )
    op.create_unique_constraint(
        "uix_user_knowledge", "common_pin", ["user_id", "knowledge_id"]
    )
    op.create_foreign_key(
        None,
        "common_pin",
        "knowledge_base",
        ["knowledge_id"],
        ["id"],
    )

    op.drop_column("common_pin", "target_id")
    op.drop_column("common_pin", "target_type")
    op.rename_table("common_pin", "knowledge_common_pin")
