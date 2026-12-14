from enum import Enum
class EmailScene(str, Enum):
    """邮箱场景类型"""

    REGISTER = "register"  # 注册
    INVITE = "invite"  # 邀请
    FORGOT_PASSWORD = "forgot_password"  # 忘记密码
    RESET_PASSWORD = "reset_password"  # 重置密码
    CHANGE_EMAIL = "change_email"  # 修改邮箱
