"""Define the frontend service port and its HTTP implementation."""

from typing import Any, BinaryIO, Protocol, TypeVar
from uuid import UUID

import httpx
from pydantic import BaseModel, ValidationError

from contracts.schemas import (
    LIST_LIMIT,
    Category,
    ConversationDetail,
    ConversationList,
    DocumentList,
    ErrorResponse,
    QueryRequest,
    QueryResponse,
    UploadResponse,
)

Model = TypeVar("Model", bound=BaseModel)


class GatewayError(Exception):
    """Represent a transport, service or wire-contract failure."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RagGateway(Protocol):
    """Operations needed by the presentation layer."""

    def query(self, request: QueryRequest) -> QueryResponse: ...

    def conversations(self) -> ConversationList: ...

    def conversation(self, conversation_id: UUID) -> ConversationDetail: ...

    def documents(self) -> DocumentList: ...

    def upload(
        self,
        filename: str,
        content: BinaryIO,
        media_type: str,
        category: Category | None,
    ) -> UploadResponse: ...


class HttpGateway:
    """Translate service calls into HTTP requests and validate responses."""

    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def _request(
        self, model: type[Model], method: str, path: str, **kwargs: Any
    ) -> Model:
        try:
            response = self._client.request(method, path, **kwargs)
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise GatewayError(
                "The service timed out. The operation may have completed."
            ) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            try:
                detail = ErrorResponse.model_validate_json(exc.response.content)
                message = detail.detail.message
            except ValidationError:
                message = f"The API returned HTTP {status}."
            raise GatewayError(message, status) from exc
        except httpx.RequestError as exc:
            raise GatewayError("Could not communicate with the API.") from exc

        try:
            return model.model_validate_json(response.content)
        except ValidationError as exc:
            raise GatewayError("The API returned an invalid response.") from exc

    def query(self, request: QueryRequest) -> QueryResponse:
        response = self._request(
            QueryResponse,
            "POST",
            "/api/v1/query",
            json=request.model_dump(mode="json"),
        )
        if (
            response.conversation_id != request.conversation_id
            or response.turn.request_id != request.request_id
            or response.turn.question != request.question
        ):
            raise GatewayError("The response does not match the submitted query.")
        return response

    def conversations(self) -> ConversationList:
        return self._request(
            ConversationList,
            "GET",
            "/api/v1/conversations",
            params={"limit": LIST_LIMIT},
        )

    def conversation(self, conversation_id: UUID) -> ConversationDetail:
        result = self._request(
            ConversationDetail, "GET", f"/api/v1/conversations/{conversation_id}"
        )
        if result.conversation_id != conversation_id:
            raise GatewayError("The API returned the wrong conversation.")
        return result

    def documents(self) -> DocumentList:
        return self._request(
            DocumentList,
            "GET",
            "/api/v1/documents",
            params={"limit": LIST_LIMIT},
        )

    def upload(
        self,
        filename: str,
        content: BinaryIO,
        media_type: str,
        category: Category | None,
    ) -> UploadResponse:
        content.seek(0)
        return self._request(
            UploadResponse,
            "POST",
            "/api/v1/documents",
            files={"file": (filename, content, media_type)},
            data={"category": category} if category else {},
        )
