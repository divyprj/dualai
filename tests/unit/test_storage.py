"""Unit tests for atomic file storage, locking, concurrency, and claim semantics."""

from __future__ import annotations

import os
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from dualai.protocol import (
    ConversationRef,
    InvalidStateTransitionError,
    RequestEnvelope,
    RequestStatus,
)
from dualai.storage import StateStore, atomic_write_json, locked_read_json, locked_update_json


def test_atomic_write_and_locked_update_concurrency(tmp_path: Path) -> None:
    target = tmp_path / "counter.json"
    atomic_write_json(target, {"count": 0})

    def _increment(_: int) -> None:
        locked_update_json(
            target,
            lambda cur: {"count": int((cur or {}).get("count", 0)) + 1},
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_increment, range(40)))

    final = locked_read_json(target)
    assert final == {"count": 40}


def test_state_store_single_claim_under_concurrency(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state")
    req = RequestEnvelope(target_agent="cursor", prompt="Review PR")
    store.save_request(req)

    def _try_claim(_: int) -> str | None:
        claimed = store.claim_next_queued_request("cursor")
        return claimed.request_id if claimed else None

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_try_claim, range(6)))

    winners = [res for res in results if res is not None]
    assert winners == [req.request_id]
    assert store.get_request(req.request_id).status == RequestStatus.RUNNING


def test_state_store_rejects_invalid_transition_and_supports_idempotency(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state")
    req = RequestEnvelope(
        target_agent="mock",
        prompt="Hello",
        idempotency_key="idem-key-1",
    )
    store.save_request(req)
    assert store.find_by_idempotency_key("idem-key-1") is not None

    store.transition_request_status(req.request_id, RequestStatus.COMPLETED)
    with pytest.raises(InvalidStateTransitionError):
        store.transition_request_status(req.request_id, RequestStatus.RUNNING)
    with pytest.raises(InvalidStateTransitionError):
        store.transition_request_status(req.request_id, RequestStatus.COMPLETED)


def test_non_private_write_does_not_chmod_parent_and_claims_beyond_100(tmp_path: Path) -> None:
    if os.name == "posix":
        parent = tmp_path / "public_parent"
        parent.mkdir(mode=0o755)
        parent.chmod(0o755)
        target = parent / "config.json"
        atomic_write_json(target, {"a": 1}, private=False)
        assert stat.S_IMODE(parent.stat().st_mode) == 0o755
        assert stat.S_IMODE(target.stat().st_mode) == 0o644

    store = StateStore(tmp_path / "many_state")
    created_ids: list[str] = []
    for idx in range(105):
        req = RequestEnvelope(target_agent="cursor", prompt=f"Task {idx}")
        store.save_request(req)
        created_ids.append(req.request_id)

    claimed = store.claim_next_queued_request("cursor")
    assert claimed is not None
    assert claimed.request_id == created_ids[0]


def test_atomic_conversation_turn_increment_concurrency(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "conv_state")
    conv = ConversationRef(conversation_id="conv_123", agent_id="mock")
    store.save_conversation(conv)

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda _: store.increment_conversation_turn("conv_123"), range(18)))

    loaded = store.get_conversation("conv_123")
    assert loaded is not None
    assert loaded.turn_count == 18
