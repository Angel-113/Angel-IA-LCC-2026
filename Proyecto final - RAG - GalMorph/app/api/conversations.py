"""Expose conversation repository read operations."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from contracts.backend_ports import ConversationRepository
from contracts.schemas import LIST_LIMIT, ConversationDetail, ConversationList


def create_conversation_router(repository: ConversationRepository) -> APIRouter:
    router = APIRouter(prefix="/api/v1/conversations", tags=["Conversations"])

    @router.get("", response_model=ConversationList)
    def conversations(
        limit: int = Query(default=LIST_LIMIT, ge=1, le=LIST_LIMIT),
    ) -> ConversationList:
        return repository.list(limit)

    @router.get("/{conversation_id}", response_model=ConversationDetail)
    def conversation(conversation_id: UUID) -> ConversationDetail:
        result = repository.get(conversation_id)
        if result is None:
            raise HTTPException(404, "Conversation not found.")
        return result

    return router
