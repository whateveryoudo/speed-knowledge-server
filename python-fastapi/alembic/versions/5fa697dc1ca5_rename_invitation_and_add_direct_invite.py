"""rename_invitation_and_add_direct_invite

Revision ID: 5fa697dc1ca5
Revises: c32b9248d488
Create Date: 2026-11-13 16:27:22.238620

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "5fa697dc1ca5"
down_revision: Union[str, None] = "c32b9248d488"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 表重名
    op.rename_table("org_invitation", "org_invite_link")
    # index重名
    op.execute(
        """
    alter table org_invite_link rename index uq_org_invitation_user to uq_org_invite_link_user
    """
    )
    op.execute(
        """
    alter table org_invite_link rename index ix_org_invitation_org_id to ix_org_invite_link_org_id
    """
    )
    # 重命名列
    op.alter_column(
        "org_join_request",
        "target_role",
        new_column_name="role",
        existing_type=sa.String(20),
        existing_nullable=False,
        existing_comment="申请加入的模板角色（这里包含了团队和空间的）",
    )
    # 3. 创建全新的定向邀请表 org_direct_invite
    op.create_table(
        'org_direct_invite',
        sa.Column('id', sa.String(length=36), primary_key=True, comment='主键ID'),
        sa.Column('org_type', sa.String(length=20), nullable=False, comment='组织类型：space - 空间，team-团队'),
        sa.Column('org_id', sa.String(length=36), nullable=False, index=True, comment='所属组织ID'),
        sa.Column('invitee_email', sa.String(length=100), nullable=False, comment='被邀请人的邮箱'),
        sa.Column('invitee_user_id', sa.Integer(), nullable=True, index=True, comment='被邀请人的用户ID'),
        sa.Column('inviter_id', sa.Integer(), nullable=False, comment='邀请人ID'),
        sa.Column('role', sa.String(length=10), nullable=False, comment='邀请人类型'),
        sa.Column('department_id', sa.String(length=36), nullable=True, index=True, comment='邀请部门ID'),
        sa.Column('token', sa.String(length=64), nullable=False, index=True, comment='邀请码(以dir_开头)'),
        sa.Column('status', sa.String(length=10), nullable=False, server_default='pending', comment='状态'),
        sa.Column('pending_key', sa.String(length=100), nullable=True, comment='防重复防并发键'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False, comment='创建时间'),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP'), nullable=False, comment='更新时间'),
        sa.UniqueConstraint('pending_key', name='uq_org_direct_invite_pending_key'),
        comment='组织成员定向邀请（等待加入）'
    )


def downgrade() -> None:
    op.drop_table('org_direct_invite')
    op.alter_column(
        'org_join_request',
        'role',
        new_column_name='target_role',
        existing_type=sa.String(20),
        existing_nullable=False,
        existing_comment='申请加入目标角色'
    )
    op.execute("ALTER TABLE org_invite_link RENAME INDEX uq_org_invite_link_user TO uq_org_invitation_user")
    op.execute("ALTER TABLE org_invite_link RENAME INDEX ix_org_invite_link_org_id TO ix_org_invitation_org_id")
    op.rename_table('org_invite_link', 'org_invitation')
