from sqlalchemy.orm import Session
from sqlalchemy import or_, and_, func
from sqlalchemy.orm import joinedload
from typing import Optional
from app.models.document import Document
from app.common.enums import NotificationListType
from app.schemas.response import (
    PaginationResponse,
    PaginationQuery,
)
from app.common.pagination import paginate_query, paginate_response
from app.models.notification import Notification
from fastapi import HTTPException, status
from app.schemas.notification import NotificationResponse, NotificationSearch
from app.services.document_service import DocumentService
from app.services.knowledge_service import KnowledgeService
from datetime import datetime
from app.common.enums import NotificationBizType, ResourceType
from app.models.knowledge import Knowledge
from app.services.collaborator_service import CollaboratorService
from app.schemas.collaborator import CollaboratorResponse
import logging
import httpx
import uuid
from app.core.config import settings
from app.common.enums import NotificationBizType
logger = logging.getLogger(__name__)

class NotificationService:
    """通知服务"""

    def __init__(self, db: Session):
        self.db = db
        self.document_service = DocumentService(db)
        self.knowledge_service = KnowledgeService(db)
        self.collaborator_service = CollaboratorService(db)
    
    def send_notification_to_node(
        self, *,mentioned_user_id: int, actor_user_id: int, biz_type: NotificationBizType,biz_id:str ,payload: dict |None = None
    ) -> bool:
        """发送站内信通知给用户(这里调用nodejs服务发送站内信通知)"""
        try:
            # 获取服务调用token
            nodejs_service_url = settings.NODEJS_SERVICE_URL
            url = f"{nodejs_service_url}/notification/send"
            body = {
                "mentionedUserId": mentioned_user_id,
                "actorUserId": actor_user_id,
                "bizType": biz_type,
                "bizId": biz_id,
                "payload": payload or {},
            }
            headers = {
                "X-Internal-Token": settings.INTERNAL_SERVICE_TOKEN,
                "Idempotency-Key": f"{biz_type.value}:{biz_id}",
                "X-Request-Id": str(uuid.uuid4()),
            }
            with httpx.Client(timeout=10.0, trust_env = False) as client:
                response = client.post(url, json=body, headers=headers)
                response.raise_for_status()
                logger.info(
                    f"Send notification to user by nodejs success:biz_id={biz_id},biz_type={biz_type}"
                )
        except httpx.HTTPStatusError as e:
            logger.error(e.response.text)
            logger.error(
                f"Send notification to user by nodejs failed:biz_id={biz_id},biz_type={biz_type},error={e}",
                exc_info=True,
            )
        except Exception as e:
            logger.error(
                f"Send notification to user by nodejs failed:biz_id={biz_id},biz_type={biz_type},error={e}", exc_info= True
            )
    

    def get_notification_list(
        self, query_in: NotificationSearch
    ) -> PaginationResponse[NotificationResponse]:
        """获取通知列表"""

        query = (
            self.db.query(Notification)
            .filter(Notification.mentioned_user_id == query_in.user_id)
            .options(
                joinedload(Notification.actor_user),
                joinedload(Notification.mentioned_user),
            )
        )
        filter_conditions = []

        if query_in.list_type:
            filter_conditions.append(Notification.list_type == query_in.list_type)
        if query_in.type == "unread":
            filter_conditions.append(Notification.read_at.is_(None))
        elif query_in.type == "read":
            filter_conditions.append(Notification.read_at.is_not(None))
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"异常参数type: {query_in.type}",
            )
        if filter_conditions:
            query = query.filter(*filter_conditions)

        # 进行分页查询
        items, total, has_more = paginate_query(
            query, PaginationQuery(page=query_in.page, page_size=query_in.page_size)
        )  # 返回数据和总条数
        # 内容组合
        response_items = []
        # 先批量拿回文档路由上下文
        document_ids = list(
            {
                item.payload.get("document_id")
                for item in items
                if item.payload and item.payload.get("document_id")
            }
        )

        knowledge_ids = list(
            {
                item.payload.get("knowledge_id")
                for item in items
                if item.payload and item.payload.get("knowledge_id")
            }
        )

        for item in items:
            base_payload = item.payload or {}
            merged_payload = dict(base_payload)
            # 区分不同业务类型，设置不同的负载
            if item.biz_type == NotificationBizType.MENTION:
                # 查询文档相关信息
                document_route_contexts = (
                    self.document_service.get_document_route_context_multiple(
                        document_ids
                    )
                )
                doc_id = item.payload.get("document_id")
                if doc_id:
                    route_context = document_route_contexts.get(doc_id)
                    if route_context:
                        merged_payload["document_route"] = route_context.model_dump()
            elif (
                item.biz_type == NotificationBizType.APPLY_COLLABORATOR
                or item.biz_type == NotificationBizType.JOIN_COLLABORATOR
            ):
                # 申请加入 或者 已经加入，返回协作信息，知识库信息，或者文档信息
                collaborator_id = item.payload.get("collaborator_id")
                if collaborator_id:
                    collaborator = self.collaborator_service.get_by_id(collaborator_id)
                    if collaborator:
                        # 赋值协作记录信息
                        merged_payload["collaborator"] = (
                            CollaboratorResponse.model_validate(
                                collaborator
                            ).model_dump()
                        )
                    else:
                        merged_payload["collaborator"] = None
                    # 区分内容
                    if collaborator.target_type == ResourceType.DOCUMENT:
                        document_route_contexts = (
                            self.document_service.get_document_route_context_multiple(
                                document_ids
                            )
                        )
                        doc_id = collaborator.document_id
                        if doc_id:
                            route_context = document_route_contexts.get(doc_id)
                            if route_context:
                                merged_payload["document_route"] = (
                                    route_context.model_dump()
                                )
                    elif collaborator.target_type == ResourceType.KNOWLEDGE:
                        knowledge_route_contexts = (
                            self.knowledge_service.get_knowledge_route_context_multiple(
                                knowledge_ids
                            )
                        )
                        knowledge_id = collaborator.knowledge_id
                        if knowledge_id:
                            route_context = knowledge_route_contexts.get(knowledge_id)
                            if route_context:
                                merged_payload["knowledge_route"] = (
                                    route_context.model_dump()
                                )
            response_item = NotificationResponse.model_validate(item).model_copy(
                update={"payload": merged_payload}
            )
            response_items.append(response_item)
        return paginate_response(response_items, total, has_more, query_in)

    def change_read_status(self, notification_id: str) -> bool:
        """修改通知已读状态"""
        notification = (
            self.db.query(Notification)
            .filter(Notification.id == notification_id)
            .first()
        )
        if not notification:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"通知不存在: {notification_id}",
            )
        notification.read_at = datetime.now()
        self.db.commit()
        return True

    def change_read_status_by_list_type(
        self, user_id: int, list_type: NotificationListType
    ) -> bool:
        """修改指定列表类型的为已读"""
        self.db.query(Notification).filter(
            Notification.mentioned_user_id == user_id,
            Notification.list_type == list_type,
            Notification.read_at.is_(None),
        ).update({"read_at": datetime.now()})
        self.db.commit()
        return True

    def mark_all_as_read(self, user_id: int) -> bool:
        """标记所有为已读"""
        self.db.query(Notification).filter(
            Notification.mentioned_user_id == user_id,
            Notification.read_at.is_(None),
        ).update({"read_at": datetime.now()})
        self.db.commit()
        return True

    def count_unread_notifications_with_list_type(
        self, user_id: int, list_type: Optional[NotificationListType] = None
    ) -> dict[NotificationListType, int] | int | None:
        """统计未读通知数量(按列表类型返回)"""
        if list_type is not None:
            return (
                self.db.query(Notification)
                .filter(
                    Notification.mentioned_user_id == user_id,
                    Notification.read_at.is_(None),
                    Notification.list_type == list_type,
                )
                .count()
            )
        else:
            unread_rows = (
                self.db.query(Notification.list_type, func.count(Notification.id))
                .filter(
                    Notification.mentioned_user_id == user_id,
                    Notification.read_at.is_(None),
                )
                .group_by(Notification.list_type)
                .all()
            )
            result = {list_type: 0 for list_type in NotificationListType}
            for list_type, count in unread_rows:
                result[list_type] = count
            return result
