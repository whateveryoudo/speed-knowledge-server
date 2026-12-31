from pydantic_settings import BaseSettings
from typing import List


# 结合env配置文件，同名属性会自动从环境变量中获取
class Settings(BaseSettings):
    """应用设置"""

    APP_NAME: str
    API_V1_STR: str
    PORT: int
    APP_DEBUG: bool
    DOMAIN: str

    # 登录失败次数和窗口时间
    LOGIN_FAIL_THRESHOLD: int
    LOGIN_FAIL_WINDOW_SECONDS: int

    # CORS配置
    CORS_ORIGINS_RAW: str = "*"

    @property
    def CORS_ORIGINS(self) -> List[str]:
        if not self.CORS_ORIGINS_RAW or self.CORS_ORIGINS_RAW == "*":
            return ["*"]
        # 按逗号分割，并去除每个 URL 前后的空格
        return [origin.strip() for origin in self.CORS_ORIGINS_RAW.split(",")]

    # Redis配置

    REDIS_HOST: str
    REDIS_PORT: int
    REDIS_DB: int
    REDIS_PASSWORD: str
    REDIS_DECODE_RESPONSES: bool

    # 数据库配置
    DATABASE_URL: str
    # MinIO链接配置(注意：这里的endpoint不要携带协议头)
    MINIO_ENDPOINT: str
    MINIO_ACCESS_KEY: str
    MINIO_SECRET_KEY: str
    MINIO_BUCKET_NAME: str
    MINIO_USE_SSL: bool
    # jwt (OnlyOffice signing uses ONLYOFFICE_JWT_SECRET; user auth uses Redis session cookies)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 10080

    # Session & CSRF cookie settings
    SESSION_COOKIE_NAME: str = "session_id"
    CSRF_COOKIE_NAME: str = "csrf_token"
    CSRF_HEADER_NAME: str = "X-CSRF-TOKEN"
    COOKIE_DOMAIN: str | None = None
    COOKIE_SECURE: bool | None = None
    ALLOWED_ORIGIN_REGEX: str = (
        r"^https?://([a-zA-Z0-9-]+\.)*(speeddoc\.cn|speed\.localhost|localhost|127\.0\.0\.1)(:\d+)?$"
    )

    # nodejs服务地址
    NODEJS_SERVICE_URL: str
    # 内部服务调用token
    INTERNAL_SERVICE_TOKEN: str

    # 阿里云Direct Mail配置
    ALIYUN_DM_USE_ECS_RAM_ROLE: bool
    ALIYUN_DM_ACCESS_KEY_ID: str
    ALIYUN_DM_ACCESS_KEY_SECRET: str 
    ALIYUN_DM_ACCOUNT_NAME: str
    ALIYUN_DM_FROM_ALIAS: str
    ALIYUN_DM_REGION: str
    EMAIL_CODE_EXPIRE_SECONDS: int
    EMAIL_CODE_COOLDOWN_SECONDS: int
     # 用户注册邮件模板
    ALIYUN_DM_REGISTER_TEMPLATE_ID: str
    # 直邀用户邮件模板
    ALIYUN_DM_INVITE_TEMPLATE_ID: str
    # mq队列

    RABBITMQ_URL: str
    RABBITMQ_ROUTING_KEY: str
    RABBITMQ_EXCHANGE: str

    RABBITMQ_QUEUE: str
    # 重试
    RABBITMQ_RETRY_QUEUE: str
    # 死信
    RABBITMQ_DLQ_QUEUE: str

    # 重试次数和间隔
    RABBITMQ_MAX_RETRIES: int
    RABBITMQ_RETRY_DELAY_MS: int

    # 文档更新后 MQ 同步向量索引（需 Qdrant + embedding，默认关闭）
    ENABLE_VECTOR_SYNC: bool = False

    # AI 路由（doubao / robot）；依赖 uv sync --group ai，生产默认关闭
    ENABLE_AI: bool = False

    # onlyoffice配置
    ONLYOFFICE_JWT_SECRET: str
    ONLYOFFICE_SERVER_URL: str

    # 火山引擎配置
    VOLC_API_KEY: str
    VOLC_ENDPOINT: str
    # sdk自动填入了端点id
    VOLC_MODEL: str

    class Config:
        env_file = ".env"
        case_sensitive = True
        extra = "allow"


settings = Settings()
