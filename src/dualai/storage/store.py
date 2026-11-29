"""Persistent, lock-safe JSON state store for requests, responses, agents, and conversations."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from filelock import FileLock

from dualai.protocol.errors import (
    InvalidStateTransitionError,
    RequestNotFoundError,
    StorageError,
)
from dualai.protocol.models import (
    TERMINAL_STATUSES,
    AgentRecord,
    ConversationRef,
    RequestEnvelope,
    RequestStatus,
    ResponseEnvelope,
    can_transition,
    utc_now,
)
from dualai.security.guard import ensure_private_dir, sanitize_identifier
from dualai.storage.atomic import (
    atomic_write_json,
    locked_read_json,
    locked_update_json,
)


class StateStore:
    """Manages DualAI protocol state safely on the local filesystem."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir
        self.requests_dir = ensure_private_dir(state_dir / "requests")
        self.responses_dir = ensure_private_dir(state_dir / "responses")
        self.agents_dir = ensure_private_dir(state_dir / "agents")
        self.conversations_dir = ensure_private_dir(state_dir / "conversations")
        self.idempotency_dir = ensure_private_dir(state_dir / "idempotency")

    def _request_path(self, request_id: str) -> Path:
        safe_id = sanitize_identifier(request_id, field_name="request_id")
        return self.requests_dir / f"{safe_id}.json"

    def _response_path(self, request_id: str) -> Path:
        safe_id = sanitize_identifier(request_id, field_name="request_id")
        return self.responses_dir / f"{safe_id}.json"

    def _agent_path(self, agent_id: str) -> Path:
        safe_id = sanitize_identifier(agent_id, field_name="agent_id")
        return self.agents_dir / f"{safe_id}.json"

    def _conversation_path(self, conversation_id: str) -> Path:
        safe_id = sanitize_identifier(conversation_id, field_name="conversation_id")
        return self.conversations_dir / f"{safe_id}.json"

    def _idempotency_path(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
        return self.idempotency_dir / f"{digest}.json"

    def idempotency_lock(self, key: str) -> FileLock:
        """Return a dedicated transaction lock serializing check-and-insert for `key`."""
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
        ensure_private_dir(self.idempotency_dir)
        return FileLock(str(self.idempotency_dir / f"{digest}.txn.lock"), timeout=10.0)

    def save_request(self, request: RequestEnvelope) -> RequestEnvelope:
        """Persist a request envelope and optional idempotency mapping."""
        req_path = self._request_path(request.request_id)
        atomic_write_json(req_path, request.model_dump(mode="json"), private=True)
        if request.idempotency_key:
            atomic_write_json(
                self._idempotency_path(request.idempotency_key),
                {"request_id": request.request_id, "idempotency_key": request.idempotency_key},
                private=True,
            )
        return request

    def find_by_idempotency_key(self, idempotency_key: str) -> RequestEnvelope | None:
        """Look up an existing request previously submitted with `idempotency_key`."""
        data = locked_read_json(self._idempotency_path(idempotency_key))
        if not isinstance(data, dict):
            return None
        req_id = data.get("request_id")
        if not isinstance(req_id, str):
            return None
        try:
            return self.get_request(req_id)
        except RequestNotFoundError:
            return None

    def get_request(self, request_id: str) -> RequestEnvelope:
        """Load a request envelope or raise RequestNotFoundError."""
        data = locked_read_json(self._request_path(request_id))
        if data is None:
            raise RequestNotFoundError(request_id)
        return RequestEnvelope.model_validate(data)

    def transition_request_status(
        self,
        request_id: str,
        target_status: RequestStatus,
        *,
        expected_current: RequestStatus | None = None,
        metadata_updates: dict[str, Any] | None = None,
    ) -> RequestEnvelope:
        """Atomically validate and apply a request lifecycle transition."""
        req_path = self._request_path(request_id)

        def _updater(current_data: dict[str, Any] | None) -> dict[str, Any]:
            if current_data is None:
                raise RequestNotFoundError(request_id)
            req = RequestEnvelope.model_validate(current_data)
            if expected_current is not None and req.status != expected_current:
                raise InvalidStateTransitionError(
                    request_id, req.status.value, target_status.value
                )
            if req.status in TERMINAL_STATUSES or not can_transition(req.status, target_status):
                raise InvalidStateTransitionError(
                    request_id, req.status.value, target_status.value
                )
            now = utc_now()
            updates: dict[str, Any] = {
                "status": target_status,
                "updated_at": now,
            }
            if target_status == RequestStatus.RUNNING and req.started_at is None:
                updates["started_at"] = now
            if target_status in {
                RequestStatus.COMPLETED,
                RequestStatus.FAILED,
                RequestStatus.TIMED_OUT,
                RequestStatus.CANCELLED,
            }:
                updates["completed_at"] = now
            if metadata_updates:
                merged_meta = dict(req.metadata)
                merged_meta.update(metadata_updates)
                updates["metadata"] = merged_meta
            updated = req.model_copy(update=updates)
            return updated.model_dump(mode="json")

        saved = locked_update_json(req_path, _updater, private=True)
        return RequestEnvelope.model_validate(saved)

    def list_requests(
        self,
        *,
        status: RequestStatus | None = None,
        target_agent: str | None = None,
        limit: int | None = 50,
        ascending: bool = False,
    ) -> list[RequestEnvelope]:
        """List stored requests ordered newest-first (or oldest-first when `ascending=True`)."""
        items: list[RequestEnvelope] = []
        for path in self.requests_dir.glob("*.json"):
            if path.name.endswith(".lock.json"):
                continue
            try:
                data = locked_read_json(path)
                if data is None:
                    continue
                req = RequestEnvelope.model_validate(data)
            except (StorageError, ValueError):
                continue
            if status is not None and req.status != status:
                continue
            if target_agent is not None and req.target_agent != target_agent:
                continue
            items.append(req)
        items.sort(key=lambda item: item.created_at, reverse=not ascending)
        return items if limit is None else items[:limit]

    def claim_next_queued_request(self, target_agent: str) -> RequestEnvelope | None:
        """Atomically claim the oldest queued request for `target_agent`."""
        queued = self.list_requests(
            status=RequestStatus.QUEUED,
            target_agent=target_agent,
            limit=None,
            ascending=True,
        )
        for candidate in queued:
            try:
                return self.transition_request_status(
                    candidate.request_id,
                    RequestStatus.RUNNING,
                    expected_current=RequestStatus.QUEUED,
                    metadata_updates={"claimed_by": target_agent},
                )
            except InvalidStateTransitionError:
                continue
        return None

    def save_response(self, response: ResponseEnvelope) -> ResponseEnvelope:
        """Persist a response envelope."""
        atomic_write_json(
            self._response_path(response.request_id),
            response.model_dump(mode="json"),
            private=True,
        )
        return response

    def get_response(self, request_id: str) -> ResponseEnvelope | None:
        """Load a stored response envelope if present."""
        data = locked_read_json(self._response_path(request_id))
        if data is None:
            return None
        return ResponseEnvelope.model_validate(data)

    def upsert_agent(self, record: AgentRecord) -> AgentRecord:
        """Persist or update an agent registry record."""
        atomic_write_json(
            self._agent_path(record.agent_id),
            record.model_dump(mode="json"),
            private=True,
        )
        return record

    def get_agent(self, agent_id: str) -> AgentRecord | None:
        """Load a stored agent record if present."""
        data = locked_read_json(self._agent_path(agent_id))
        if data is None:
            return None
        return AgentRecord.model_validate(data)

    def list_agents(self) -> list[AgentRecord]:
        """List all persisted agent records."""
        records: list[AgentRecord] = []
        for path in self.agents_dir.glob("*.json"):
            try:
                data = locked_read_json(path)
                if data is not None:
                    records.append(AgentRecord.model_validate(data))
            except (StorageError, ValueError):
                continue
        records.sort(key=lambda rec: rec.agent_id)
        return records

    def save_conversation(self, conversation: ConversationRef) -> ConversationRef:
        """Persist a conversation reference."""
        atomic_write_json(
            self._conversation_path(conversation.conversation_id),
            conversation.model_dump(mode="json"),
            private=True,
        )
        return conversation

    def get_conversation(self, conversation_id: str) -> ConversationRef | None:
        """Retrieve a conversation reference if present."""
        data = locked_read_json(self._conversation_path(conversation_id))
        if data is None:
            return None
        return ConversationRef.model_validate(data)

    def increment_conversation_turn(
        self,
        conversation_id: str,
        *,
        external_ref: str | None = None,
    ) -> ConversationRef | None:
        """Atomically increment conversation turn count and optionally update external_ref."""
        conv_path = self._conversation_path(conversation_id)
        if not conv_path.exists():
            return None

        def _updater(current: dict[str, Any] | None) -> dict[str, Any]:
            if current is None:
                raise StorageError(f"Conversation '{conversation_id}' vanished during update.")
            conv = ConversationRef.model_validate(current)
            updated = conv.model_copy(
                update={
                    "turn_count": conv.turn_count + 1,
                    "external_ref": external_ref or conv.external_ref,
                    "updated_at": utc_now(),
                }
            )
            return updated.model_dump(mode="json")

        saved = locked_update_json(conv_path, _updater, private=True)
        return ConversationRef.model_validate(saved)
