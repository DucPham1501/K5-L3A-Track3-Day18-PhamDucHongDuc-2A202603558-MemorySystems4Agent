from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config import LabConfig, load_config
from memory_store import estimate_tokens, extract_profile_updates, recall_response


@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    token_usage: int = 0
    prompt_tokens_processed: int = 0


def thread_key(user_id: str, thread_id: str) -> str:
    """Frame the user ID so that two pairs cannot produce the same key."""
    return f"{len(user_id)}:{user_id}{thread_id}"


class BaselineAgent:
    """Offline agent with complete in-memory history for the active thread."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.sessions: dict[str, SessionState] = {}
        self._thread_keys: dict[str, set[str]] = {}

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        key = thread_key(user_id, thread_id)
        result = self._reply_offline(key, message)
        self._thread_keys.setdefault(thread_id, set()).add(key)
        return result

    def token_usage(self, thread_id: str) -> int:
        return sum(self.sessions[key].token_usage for key in self._thread_keys.get(thread_id, ()))

    def prompt_token_usage(self, thread_id: str) -> int:
        return sum(self.sessions[key].prompt_tokens_processed for key in self._thread_keys.get(thread_id, ()))

    def compaction_count(self, thread_id: str) -> int:
        return 0

    def memory_file_size(self, user_id: str) -> int:
        return 0

    def _reply_offline(self, thread_id: str, message: str) -> dict[str, Any]:
        session = self.sessions.setdefault(thread_id, SessionState())
        session.messages.append({"role": "user", "content": message})
        prompt_tokens = sum(estimate_tokens(item["content"]) for item in session.messages)
        facts = {}
        for item in session.messages:
            if item["role"] == "user":
                facts.update(extract_profile_updates(item["content"]))
        answer = recall_response(message, facts)
        session.messages.append({"role": "assistant", "content": answer})
        session.token_usage += estimate_tokens(message) + estimate_tokens(answer)
        session.prompt_tokens_processed += prompt_tokens
        return {"response": answer}

    def _maybe_build_langchain_agent(self):
        """Live provider integration is optional."""
        raise NotImplementedError
