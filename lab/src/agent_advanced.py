from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_baseline import thread_key
from config import LabConfig, load_config
from memory_store import (
    CompactMemoryManager,
    UserProfileStore,
    estimate_tokens,
    extract_profile_updates,
    read_facts,
    recall_response,
)


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


class AdvancedAgent:
    """Offline agent with a durable profile, summary and recent history."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            keep_messages=self.config.compact_keep_messages,
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self._thread_keys: dict[str, set[str]] = {}

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        result = self._reply_offline(user_id, thread_id, message)
        self._thread_keys.setdefault(thread_id, set()).add(thread_key(user_id, thread_id))
        return result

    def token_usage(self, thread_id: str) -> int:
        return self.thread_tokens.get(thread_id, 0)

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.thread_prompt_tokens.get(thread_id, 0)

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(self.compact_memory.compaction_count(key) for key in self._thread_keys.get(thread_id, ()))

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        self.profile_store.update_facts(user_id, extract_profile_updates(message))
        key = thread_key(user_id, thread_id)
        self.compact_memory.append(key, "user", message)
        prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id)
        # With keep_messages=0 the active message can already be in the summary.
        if not self.compact_memory.context(key)["messages"]:
            prompt_tokens += estimate_tokens(message)
        answer = self._offline_response(user_id, thread_id, message)
        self.compact_memory.append(key, "assistant", answer)
        self.thread_tokens[thread_id] = self.token_usage(thread_id) + estimate_tokens(message) + estimate_tokens(answer)
        self.thread_prompt_tokens[thread_id] = self.prompt_token_usage(thread_id) + prompt_tokens
        return {"response": answer}

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        context = self.compact_memory.context(thread_key(user_id, thread_id))
        return (
            estimate_tokens(self.profile_store.read_text(user_id))
            + estimate_tokens(context["summary"])
            + sum(estimate_tokens(item["content"]) for item in context["messages"])
        )

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        context = self.compact_memory.context(thread_key(user_id, thread_id))
        facts = read_facts(context["summary"])
        for item in context["messages"]:
            if item["role"] == "user":
                facts.update(extract_profile_updates(item["content"]))
        facts.update(read_facts(self.profile_store.read_text(user_id)))
        return recall_response(message, facts)

    def _maybe_build_langchain_agent(self):
        """Live provider integration is optional."""
        raise NotImplementedError
