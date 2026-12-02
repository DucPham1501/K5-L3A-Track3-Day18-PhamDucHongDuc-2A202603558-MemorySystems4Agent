from __future__ import annotations

from pathlib import Path

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import CompactMemoryManager, UserProfileStore


def make_config(tmp_path: Path):
    config = load_config(tmp_path)
    config.state_dir = tmp_path / "memory"
    config.compact_threshold_tokens = 72
    config.compact_keep_messages = 2
    return config


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path / "profiles")
    path = store.write_text("an", "Huế và Huế")
    store.write_text("binh", "Nha Trang")
    assert path.name == "User.md" and path.is_file()
    assert store.edit_text("an", "Huế", "Cần Thơ")
    assert not store.edit_text("an", "Hà Nội", "Vinh")
    reopened = UserProfileStore(store.root_dir)
    assert reopened.read_text("an") == "Cần Thơ và Huế"
    assert reopened.read_text("binh") == "Nha Trang"


def test_compact_trigger(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    memory = CompactMemoryManager(config.compact_threshold_tokens, config.compact_keep_messages)
    memory.append("main", "user", "Mình tên là Mai Chi.")
    for index in range(8):
        memory.append("main", "user", "Ghi chú về phần kiểm thử. " * 14 + str(index))
    memory.append("main", "assistant", "Tin nhắn gần nhất.")
    context = memory.context("main")
    assert context["compactions"] >= 2
    assert "Mai Chi" in context["summary"]
    assert len(context["messages"]) == config.compact_keep_messages
    assert context["messages"][-1] == {"role": "assistant", "content": "Tin nhắn gần nhất."}
    assert memory.compaction_count("fresh") == 0


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    for agent in (baseline, advanced):
        agent.reply("an", "learn", "Mình tên là Mai Chi. Mình sống ở Cần Thơ.")
        agent.reply("an", "learn", "Mình không còn ở Cần Thơ, giờ mình sống ở Vinh.")
    question = "Mình tên gì và hiện tại mình sống ở đâu?"
    assert "Mai Chi" in baseline.reply("an", "learn", question)["response"]
    assert "Mai Chi" not in baseline.reply("an", "fresh", question)["response"]
    reopened = AdvancedAgent(config, force_offline=True)
    answer = reopened.reply("an", "fresh", question)["response"]
    assert "Mai Chi" in answer and "Vinh" in answer and "Cần Thơ" not in answer
    assert "Mai Chi" not in reopened.reply("binh", "fresh", question)["response"]


def test_temporary_trip_does_not_replace_location_on_reused_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    question = "Tên mình và nơi mình đang sống là gì?"
    for agent in (BaselineAgent(config, force_offline=True), AdvancedAgent(config, force_offline=True)):
        agent.reply("an", "shared", "Mình tên là An Vy. Mình sống tại Vinh.")
        agent.reply("an", "shared", "Mình đang ở Đà Lạt, chỉ đi họp với đối tác.")
        agent.reply("binh", "shared", "Mình tên là Bá Bình. Mình ở Hội An.")
        answer = agent.reply("an", "shared", question)["response"]
        assert "An Vy" in answer and "Vinh" in answer
        assert all(other not in answer for other in ("Đà Lạt", "Bá Bình", "Hội An"))


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    for index in range(14):
        message = "Bối cảnh kỹ thuật cho buổi rà soát cấu hình. " * 16 + str(index)
        for agent in (baseline, advanced):
            agent.reply("reader", "long", message)
    assert advanced.compaction_count("long") > 0
    assert 0 < advanced.prompt_token_usage("long") < baseline.prompt_token_usage("long")
    assert advanced.token_usage("long") == baseline.token_usage("long")
