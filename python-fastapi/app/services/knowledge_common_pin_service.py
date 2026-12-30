from typing import List
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.common.enums import CommonPinTargetType
from app.common.utils import is_duplicate_entry, next_order_index
from app.models.knowledge import Knowledge
from app.models.common_pin import CommonPin
from app.schemas.knowledge import KnowledgeResponse
from app.schemas.knowledge_common_pin import KnowledgeCommonPinResponse
from app.services.permission_service import PermissionService


class KnowledgeCommonPinService:
    TARGET_TYPE = CommonPinTargetType.KNOWLEDGE.value

    def __init__(self, db: Session):
        self.db = db
        self.permission_service = PermissionService(db)

    def _build_response(
        self,
        *,
        pin: CommonPin,
        knowledge: Knowledge,
        ability_map: dict[str, dict],
    ) -> KnowledgeCommonPinResponse:
        """构建响应对象"""
        knowledge_response = KnowledgeResponse.model_validate(knowledge).model_copy(
            update={"ability": ability_map.get(knowledge.id, {}), "is_pinned": True}
        )
        return KnowledgeCommonPinResponse(
            id=pin.id,
            knowledge_id=pin.target_id,
            user_id=pin.user_id,
            order_index=pin.order_index,
            created_at=pin.created_at,
            updated_at=pin.updated_at,
            knowledge=knowledge_response,
        )

    def get_by_knowledge_id_and_user_id(
        self, knowledge_id: str, user_id: int
    ) -> CommonPin | None:
        """获取一条常用知识库记录"""
        return (
            self.db.query(CommonPin)
            .filter(
                CommonPin.target_type == self.TARGET_TYPE,
                CommonPin.target_id == knowledge_id,
                CommonPin.user_id == user_id,
            )
            .first()
        )

    def create(
        self, *, knowledge_id: str, creator_id: int, commit: bool = True
    ) -> KnowledgeCommonPinResponse:
        """创建一条常用知识库记录"""
        knowledge = self.permission_service.assert_knowledge_readable(
            user_id=creator_id, identifier=knowledge_id
        )
        ability_map = (
            self.permission_service.get_multiple_effective_knowledge_abilities(
                user_id=creator_id,
                knowledge_ids=[knowledge_id],
            )
        )
        existing_record = self.get_by_knowledge_id_and_user_id(knowledge_id, creator_id)
        if existing_record is not None:
            return self._build_response(
                pin=existing_record,
                knowledge=knowledge,
                ability_map=ability_map,
            )

        new_record = CommonPin(
            target_type=self.TARGET_TYPE,
            target_id=knowledge_id,
            order_index=next_order_index(
                self.db,
                CommonPin,
                user_id=creator_id,
                target_type=self.TARGET_TYPE,
            ),
            user_id=creator_id,
        )
        self.db.add(new_record)
        if not commit:
            self.db.flush()
            return self._build_response(
                pin=new_record,
                knowledge=knowledge,
                ability_map=ability_map,
            )
        try:
            self.db.commit()
        except IntegrityError as e:
            self.db.rollback()
            if not is_duplicate_entry(e):
                raise
            existing_record = self.get_by_knowledge_id_and_user_id(
                knowledge.id, creator_id
            )
            if existing_record is None:
                raise
            return self._build_response(
                pin=existing_record,
                knowledge=knowledge,
                ability_map=ability_map,
            )

        self.db.refresh(new_record)
        return self._build_response(
            pin=new_record,
            knowledge=knowledge,
            ability_map=ability_map,
        )

    def get_list_by_user_id(
        self, user_id: int, *, space_id: str
    ) -> List[KnowledgeCommonPinResponse]:
        """获取用户常用知识库记录列表（含知识库信息）"""
        pins = (
            self.db.query(CommonPin)
            .join(Knowledge, CommonPin.target_id == Knowledge.id)
            .filter(
                CommonPin.target_type == self.TARGET_TYPE,
                CommonPin.user_id == user_id,
                Knowledge.space_id == space_id,
                Knowledge.deleted_at.is_(None),
            )
            .order_by(CommonPin.order_index.asc())
            .all()
        )
        if not pins:
            return []
        readable_knowledge_by_id = {
            knowledge.id: knowledge
            for knowledge in self.permission_service.list_readable_knowledges_by_ids(
                user_id=user_id, knowledge_ids=[pin.target_id for pin in pins]
            )
        }
        ability_map = (
            self.permission_service.get_multiple_effective_knowledge_abilities(
                user_id=user_id,
                knowledge_ids=[
                    knowledge.id for knowledge in readable_knowledge_by_id.values()
                ],
            )
        )
        return [
            self._build_response(
                pin=pin,
                knowledge=readable_knowledge_by_id[pin.target_id],
                ability_map=ability_map,
            )
            for pin in pins
            if pin.target_id in readable_knowledge_by_id
        ]

    def change_order_index(
        self, knowledge_id: str, user_id: int, order_index: int
    ) -> bool:
        """修改常用知识库记录的排序索引（拖拽排序）"""
        move_record = self.get_by_knowledge_id_and_user_id(knowledge_id, user_id)
        if not move_record:
            return False
        old_index = move_record.order_index
        if old_index == order_index:
            return True
        if old_index < order_index:
            self.db.query(CommonPin).filter(
                CommonPin.target_type == self.TARGET_TYPE,
                CommonPin.user_id == user_id,
                CommonPin.order_index > old_index,
                CommonPin.order_index <= order_index,
            ).update(
                {CommonPin.order_index: CommonPin.order_index - 1}
            )
        else:
            self.db.query(CommonPin).filter(
                CommonPin.target_type == self.TARGET_TYPE,
                CommonPin.user_id == user_id,
                CommonPin.order_index < old_index,
                CommonPin.order_index >= order_index,
            ).update(
                {CommonPin.order_index: CommonPin.order_index + 1}
            )
        move_record.order_index = order_index
        self.db.commit()
        return True

    def delete_by_knowledge_id_and_user_id(
        self, knowledge_id: str, user_id: int
    ) -> bool:
        """取消常用（硬删 pin 记录）"""
        record = self.get_by_knowledge_id_and_user_id(knowledge_id, user_id)
        if not record:
            return False
        self.db.delete(record)
        self.db.commit()
        return True
