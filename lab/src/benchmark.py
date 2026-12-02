from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from typing import Any

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def recall_points(answer: str, expected: list[str]) -> float:
    normalized = unicodedata.normalize("NFC", answer).casefold()
    matches = sum(unicodedata.normalize("NFC", fact).casefold() in normalized for fact in expected)
    if not matches:
        return 0.0
    return 1.0 if matches == len(expected) else 0.5


def heuristic_quality(answer: str, expected: list[str]) -> float:
    """Award up to four points for recall, and one for a concise recall answer."""
    points = recall_points(answer, expected)
    concise = 0 < len(answer.split()) <= 60
    return 4 * points + float(concise and points > 0)


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    users = dict.fromkeys(conversation["user_id"] for conversation in conversations)
    memory_before = sum(agent.memory_file_size(user) for user in users)
    threads = []
    recall_scores = []
    quality_scores = []
    for index, conversation in enumerate(conversations):
        user = conversation["user_id"]
        training = f"conversation:{index}"
        threads.append(training)
        for turn in conversation["turns"]:
            agent.reply(user, training, turn)
        for question_index, question in enumerate(conversation["recall_questions"]):
            thread = f"recall:{index}:{question_index}"
            threads.append(thread)
            answer = agent.reply(user, thread, question["question"])["response"]
            expected = question["expected_contains"]
            recall_scores.append(recall_points(answer, expected))
            quality_scores.append(heuristic_quality(answer, expected))
    return BenchmarkRow(
        agent_name=agent_name,
        agent_tokens_only=sum(agent.token_usage(thread) for thread in threads),
        prompt_tokens_processed=sum(agent.prompt_token_usage(thread) for thread in threads),
        recall_score=mean(recall_scores) if recall_scores else 0.0,
        response_quality=mean(quality_scores) if quality_scores else 0.0,
        memory_growth_bytes=sum(agent.memory_file_size(user) for user in users) - memory_before,
        compactions=sum(agent.compaction_count(thread) for thread in threads),
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    labels = (
        "Agent", "Agent tokens only", "Prompt tokens processed", "Cross-session recall",
        "Response quality", "Memory growth (bytes)", "Compactions",
    )
    table = ["| " + " | ".join(labels) + " |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for row in rows:
        cells = (
            row.agent_name, str(row.agent_tokens_only), str(row.prompt_tokens_processed),
            f"{row.recall_score:.4f}", f"{row.response_quality:.4f}",
            str(row.memory_growth_bytes), str(row.compactions),
        )
        table.append("| " + " | ".join(cells) + " |")
    return "\n".join(table)


def main() -> None:
    config = load_config(Path(__file__).resolve().parents[2])
    suites = (
        ("Standard", "conversations.json"),
        ("Long-Context Stress", "advanced_long_context.json"),
    )
    for name, filename in suites:
        conversations = load_conversations(config.data_dir / filename)
        rows = []
        with TemporaryDirectory(prefix="lab18-") as state:
            for agent_name, agent_class in (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent)):
                isolated = replace(config, state_dir=Path(state) / agent_name)
                agent = agent_class(isolated, force_offline=True)
                rows.append(run_agent_benchmark(agent_name, agent, conversations, isolated))
        print(f"## {name}\n\n{format_rows(rows)}\n")


if __name__ == "__main__":
    main()
