from enum import Enum


class InvitationStatus(str, Enum):
    """邀请链接状态"""

    ACTIVE = "active"  # 正常
    REVOKED = "revoked"  # 已撤销

class OrgType(str,Enum):
    """组织类型"""
    SPACE = "space"  # 空间
    TEAM = "team"  # 团队
    
class InvitationType(str,Enum):
    """邀请类型"""
    LINK = "link"  # 邀请链接
    DIRECT = "direct"  # 直接邀请    

class OrgInvitationUserStatus(str,Enum):
    """登录人在受邀组织中的状态"""
    JOINED = "joined"  # 已加入
    PENDING = "pending"  # 审批中
    EXTERNAL = "external"  # 外部联系人    
    NOT_JOINED = "not_joined" # 还未加入的普通平台人员

class MemberInviteStatus(str,Enum):
    """成员定向邀请状态（手机号/邮箱）"""
    PENDING = "pending" # 待处理
    ACCEPTED = "accepted" # 已接受
    CANCELED = "canceled" # 已撤销
    EXPIRED = "expired" # 已过期 （这里为7天有效期）
        