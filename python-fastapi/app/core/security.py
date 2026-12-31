"""安全相关"""

import json
import secrets
from typing import Any, Optional
from fastapi import Request, Depends
from passlib.context import CryptContext
from app.core.config import settings
from app.core.redis_client import get_redis
from app.common.enums.auth import EmailScene
import redis

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """验证密码"""
    return pwd_context.verify(plain_password, hashed_password)


def get_client_ip(request: Request) -> str:
    """获取客户端 IP（nginx 等反代后优先 X-Forwarded-For）"""
    client_ip = request.client.host if request.client else ""
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        client_ip = forwarded_for.split(",")[0].strip()
    elif request.headers.get("X-Real-IP"):
        client_ip = request.headers.get("X-Real-IP", client_ip).strip()
    return client_ip


def get_login_fail_count(
    redis_client: redis.Redis, client_ip: str, user_name: str
) -> int:
    """获取登录失败次数,返回最大值"""
    ip_fail_count = int(redis_client.get(name=f"login:fail:ip:{client_ip}") or 0)
    user_name_fail_count = int(
        redis_client.get(name=f"login:fail:user_name:{user_name}") or 0
    )
    return max(ip_fail_count, user_name_fail_count)


def need_login_captcha(
    redis_client: redis.Redis, client_ip: str, user_name: str
) -> bool:
    """是否需要登录验证码"""
    fail_count = get_login_fail_count(redis_client, client_ip, user_name)
    return fail_count >= settings.LOGIN_FAIL_THRESHOLD


def record_login_failure(
    redis_client: redis.Redis, client_ip: str, user_name: str
) -> None:
    """记录登录失败"""
    for key in (f"login:fail:ip:{client_ip}", f"login:fail:user_name:{user_name}"):
        count = redis_client.incr(name=key)
        if count == 1:
            redis_client.expire(name=key, time=settings.LOGIN_FAIL_WINDOW_SECONDS)


def clear_login_failure(
    redis_client: redis.Redis, client_ip: str, user_name: str
) -> None:
    """清除登录失败记录"""
    redis_client.delete(
        f"login:fail:ip:{client_ip}", f"login:fail:user_name:{user_name}"
    )


class RateLimitByIP:
    """IP限流装饰器"""

    def __init__(self, *, key_prefix: str, limit: int, window_seconds: int):
        self.key_prefix = key_prefix
        self.limit = limit
        self.window_seconds = window_seconds
        self.window_seconds = window_seconds

    def __call__(
        self, request: Request, redis_client: redis.Redis = Depends(get_redis)
    ) -> None:
        """限流检查"""
        client_ip = get_client_ip(request)
        key = f"{self.key_prefix}:{client_ip}"
        count = redis_client.incr(key)
        if count == 1:
            redis_client.expire(key, self.window_seconds)
        if count > self.limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="请求过于频繁"
            )


class MinIntervalByIP:
    """IP最小间隔装饰器"""

    def __init__(self, *, key_prefix: str, interval_seconds: int = 1):
        self.key_prefix = key_prefix
        self.interval_seconds = interval_seconds

    def __call__(
        self, request: Request, redis_client: redis.Redis = Depends(get_redis)
    ) -> None:
        """最小间隔检查"""
        client_ip = get_client_ip(request)
        key = f"{self.key_prefix}:{client_ip}"
        ok = redis_client.set(key, "1", nx=True, ex=self.interval_seconds)
        if not ok:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="操作太频繁，请稍后再试",
            )


def get_password_hash(plain_passord: str) -> str:
    """密码hash处理"""
    print(plain_passord)
    return pwd_context.hash(plain_passord)


SESSION_REDIS_PREFIX = "auth:session:"
TICKET_REDIS_PREFIX = "auth:ticket:"


def create_session(
    redis_client: redis.Redis,
    user_id: int,
    expires_minutes: Optional[int] = None,
) -> tuple[str, str]:
    """Create an opaque Redis-backed session and a paired CSRF token."""
    session_id = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    ttl_seconds = (expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES) * 60
    redis_client.setex(f"{SESSION_REDIS_PREFIX}{session_id}", ttl_seconds, str(user_id))
    return session_id, csrf_token


def get_session_user_id(redis_client: redis.Redis, session_id: str) -> Optional[int]:
    """Look up the user ID associated with an active Redis session."""
    if not session_id:
        return None
    raw = redis_client.get(f"{SESSION_REDIS_PREFIX}{session_id}")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def revoke_session(redis_client: redis.Redis, session_id: str) -> None:
    """Revoke an active Redis session immediately."""
    if session_id:
        redis_client.delete(f"{SESSION_REDIS_PREFIX}{session_id}")


def create_ticket(
    redis_client: redis.Redis,
    scope: str,
    payload: dict[str, Any],
    ttl_seconds: int = 120,
) -> str:
    """Create a short-lived opaque ticket stored in Redis for WebSocket or OnlyOffice access."""
    ticket = secrets.token_urlsafe(32)
    redis_client.setex(
        f"{TICKET_REDIS_PREFIX}{scope}:{ticket}",
        ttl_seconds,
        json.dumps(payload),
    )
    return ticket


def verify_ticket(
    redis_client: redis.Redis,
    scope: str,
    ticket: str,
    *,
    consume: bool = False,
) -> Optional[dict[str, Any]]:
    """Verify a short-lived Redis ticket and return its payload if valid."""
    if not ticket:
        return None
    key = f"{TICKET_REDIS_PREFIX}{scope}:{ticket}"
    raw = redis_client.getdel(key) if consume else redis_client.get(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def verify_captcha(
    captcha_id: str, captcha_value: str, client_ip: str, redis_client: redis.Redis
):
    """图形验证码校验

    Args:
        captcha_id (str): _description_
        captcha_value (str): _description_
        client_ip (str): _description_
        redis_client (redis.Redis): _description_
    """
    captcha_key = f"captcha_{captcha_id}"
    captcha_ip_key = f"captcha_ip_{captcha_id}"

    stored_value = redis_client.getex(name=captcha_key)
    if not stored_value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="验证码不存在或已过期"
        )

    stored_ip = redis_client.get(name=captcha_ip_key)
    if not stored_ip:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="验证码IP绑定信息不存在"
        )

    if isinstance(stored_value, bytes):
        stored_value = stored_value.decode("utf-8")
    if isinstance(stored_ip, bytes):
        stored_ip = stored_ip.decode("utf-8")

    if stored_ip != client_ip:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="IP地址不匹配，校验失败"
        )

    if stored_value.lower() != captcha_value.lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="验证码错误"
        )

    redis_client.delete(captcha_key, captcha_ip_key)

    return True


def verify_email_code(*, scene: EmailScene, email: str, code: str, redis_client: redis.Redis) -> bool:
    """验证邮箱验证码"""
    email_key = f"email_code:{scene.value}:{email.lower()}"
    stored_code = redis_client.get(name=email_key)
    if not stored_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="邮箱验证码不存在或已过期"
        )

    if isinstance(stored_code, bytes):
        stored_code = stored_code.decode("utf-8")

    if stored_code != code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="邮箱验证码错误"
        )

    redis_client.delete(email_key)
    return True
