from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

from vi_text import normalize_text, split_sentences


PROFILE_FIELDS = {
    "name": "Tên",
    "location": "Nơi ở hiện tại",
    "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời mong muốn",
    "interests": "Mối quan tâm kỹ thuật",
    "favorite_drink": "Đồ uống yêu thích",
    "favorite_food": "Món ăn yêu thích",
    "pet": "Thú cưng",
}

_PERSON = r"(?:mình|tôi|em)"
_SUBJECT = rf"(?:{_PERSON}\s+)?"
_START = rf"^(?:(?:à|chào bạn|thứ nhất|thứ hai|thứ ba|dài hạn|giờ|hiện tại)[,:]?\s+)*"
_FACT_PATTERNS = {
    "name": rf"{_START}(?:{_SUBJECT}tên(?:\s+(?:của\s+)?{_PERSON})?\s+(?:là\s+)?)(.+)",
    "location": (
        rf"{_START}(?:{_PERSON}\s+(?:(?:vẫn|hiện|đang|giờ)\s+)*"
        r"(?:chuyển\s+(?:(?:sang\s+)?sống\s+(?:ở\s+)?|(?:đến|về|nhà đến)\s+)|"
        r"(?:(?:sống|sinh sống|cư trú)\s+(?:ở|tại)\s+|ở\s+))"
        r"|giờ\s+chuyển\s+(?:(?:sang\s+)?sống\s+(?:ở\s+)?|(?:đến|về)\s+)"
        rf"|nơi ở(?: hiện tại)?(?: của {_PERSON})?\s+(?:là\s+|đã cập nhật từ .+?\s+sang\s+))(.+)"
    ),
    "profession": (
        rf"{_START}(?:{_PERSON}\s+(?:(?:vẫn|hiện|đang|giờ)\s+)*làm\s+(?:nghề\s+)?"
        rf"|giờ\s+chuyển\s+sang\s+(?:làm\s+)?"
        rf"|(?:nghề(?: nghiệp)?|công việc)(?: hiện tại)?(?: của {_PERSON})?"
        r"\s+(?:(?:thì|vẫn)\s+)*là\s+)(.+)"
    ),
    "response_style": (
        rf"{_START}(?:{_SUBJECT}(?:vẫn\s+)?muốn\s+(?:bạn\s+)?"
        r"(?:câu trả lời|style trả lời|kiểu trả lời|(?:bạn\s+)?trả lời)\s+"
        r"|(?:hãy\s+)?trả lời\s+|style trả lời\s+(?:cũng\s+)?(?:vẫn\s+)?"
        r"(?:giữ nguyên\s*:\s*|là\s+))(.+)"
    ),
    "interests": rf"{_START}{_PERSON}\s+(?:vẫn\s+)?(?:đang\s+)?(?:quan tâm(?: nhiều)? đến|thích|đam mê)\s+(.+)",
    "favorite_drink": rf"{_START}{_SUBJECT}(?:đồ uống|thức uống)(?: yêu thích| ưa thích)(?: của {_PERSON})?\s+là\s+(.+)",
    "favorite_food": rf"{_START}{_SUBJECT}món ăn(?: yêu thích| ưa thích)(?: của {_PERSON})?\s+là\s+(.+)",
    "pet": rf"{_START}{_PERSON}\s+(?:đang\s+)?nuôi\s+(?:(?:một\s+)?(?:bé|con|chú)\s+)?(.+)",
}
_FACT_PATTERNS = {key: re.compile(pattern, re.IGNORECASE) for key, pattern in _FACT_PATTERNS.items()}
_QUESTION = re.compile(
    r"\?|(?:\b(?:là gì|tên gì|nghề gì|ở đâu|con gì|như thế nào|phải không|hay không)\b)"
    r"|^(?:nhắc lại|tóm tắt|bạn có (?:thể|biết))\b",
    re.IGNORECASE,
)
_LOCATION_END = re.compile(
    r"\s+(?:và\s+(?:đang\s+)?làm|chứ|dù|mỗi ngày|trong giai đoạn|chưa chuyển|để|từ tuần)\b", re.IGNORECASE,
)
_PROFESSION_END = re.compile(r"\s+(?:cho|chứ|tại|để|ở)\s+|,\s*(?:không đổi|vẫn|nghề)\b", re.IGNORECASE)
_NOISE = re.compile(
    r"\b(?:chỉ là (?:câu đùa|nơi|chỗ)|chỉ (?:đi|đến|ở).*?(?:họp|công tác|du lịch)"
    r"|(?:đi|để) (?:họp|công tác|du lịch)|không phải nơi ở|hay là|giả sử)\b", re.IGNORECASE,
)
_CLAUSE_BOUNDARY = re.compile(r",|\b(?:nhưng|chứ|dù)\b", re.IGNORECASE)
_CORRECTION_INTRO = re.compile(r"^(?:(?:mình|tôi|em)\s+)?(?:xin\s+)?đính chính[^:]*:\s*", re.IGNORECASE)
_QUERY_FIELDS = {
    "name": r"\btên\b|\blà ai\b",
    "location": (
        rf"\bnơi ở\b|\bở đâu\b|\bsống (?:ở|tại) đâu\b"
        rf"|\bnơi\s+{_SUBJECT}(?:đang\s+)?(?:sống|ở)\b|\b(?:còn|đang|có)\s+(?:sống\s+)?ở\b"
    ),
    "profession": r"\bnghề\b|\blàm (?:công việc )?gì\b|\bcông việc\b",
    "response_style": r"\b(?:style|kiểu|cách|phong cách) trả lời\b|\btrả lời.{0,28}như thế nào\b",
    "interests": r"\bmối quan tâm\b|\bsở thích\b|\bquan tâm\b|\bđam mê\b|\bthích gì\b",
    "favorite_drink": r"\b(?:đồ uống|thức uống)\b|\b(?:thích|hay) uống gì\b",
    "favorite_food": r"\bmón ăn\b|\b(?:thích|hay) ăn gì\b",
    "pet": r"\b(?:nuôi|thú cưng)\b",
}
_RECALL_REQUEST = re.compile(r"\b(?:nhắc lại|nhớ lại|tóm tắt|mô tả|nhắc ngắn gọn)\b", re.IGNORECASE)
_PROFILE_LOCK = RLock()


def estimate_tokens(text: str) -> int:
    """Estimate from stripped Unicode characters, in groups of four."""
    return (len(text.strip()) + 3) // 4


@dataclass
class UserProfileStore:
    """Store one UTF-8 Markdown file per user."""

    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        if not user_id or any(char in "/\\:" or ord(char) < 32 for char in user_id):
            raise ValueError("Invalid profile user ID")
        raw_path = self.root_dir / user_id
        if re.fullmatch(r"[a-z0-9_-]{1,60}", user_id) and not raw_path.is_reserved():
            folder = user_id
        else:
            encoded = user_id.encode("utf-8").hex()
            if len(encoded) > 240:
                raise ValueError("Profile user ID is too long")
            folder = f"~{encoded}"
        path = self.root_dir / folder / "User.md"
        if path.resolve() != self.root_dir.resolve() / folder / "User.md":
            raise ValueError("Profile path redirects outside the user's own profile")
        return path

    def read_text(self, user_id: str) -> str:
        try:
            with self.path_for(user_id).open(encoding="utf-8", newline="") as profile:
                return profile.read()
        except FileNotFoundError:
            return ""

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        temporary_path = None
        with _PROFILE_LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with NamedTemporaryFile(
                    mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False,
                ) as temporary:
                    temporary_path = Path(temporary.name)
                    temporary.write(content)
                temporary_path.replace(path)
            finally:
                if temporary_path is not None:
                    temporary_path.unlink(missing_ok=True)
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        with _PROFILE_LOCK:
            text = self.read_text(user_id)
            if not search_text or search_text not in text:
                return False
            self.write_text(user_id, text.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        try:
            return self.path_for(user_id).stat().st_size
        except FileNotFoundError:
            return 0

    def update_facts(self, user_id: str, updates: dict[str, str]) -> None:
        if not updates:
            return
        with _PROFILE_LOCK:
            previous = self.read_text(user_id)
            facts = read_facts(previous)
            updated = {**facts, **updates}
            if updated != facts:
                notes = "\n".join(
                    line for line in previous.splitlines()
                    if line != "# Hồ sơ người dùng" and not read_facts(line)
                ).strip()
                sections = ["# Hồ sơ người dùng", format_facts(updated)]
                if notes:
                    sections.append(notes)
                self.write_text(user_id, "\n\n".join(sections) + "\n")


def extract_profile_updates(message: str) -> dict[str, str]:
    """Extract explicit first-person facts, applying later assertions last."""
    facts = {}
    for sentence in split_sentences(message):
        if _QUESTION.search(sentence):
            continue
        sentence = sentence.rstrip(".! ")
        # Keep positive clauses of explicit corrections; old facts are not promoted.
        parts = _CLAUSE_BOUNDARY.split(sentence)
        clauses = [sentence]
        for index, part in enumerate(parts[1:], start=1):
            qualification = re.match(
                r"\s*(?:đó\s+)?(?:chỉ là|chỉ đi|chỉ đến|chỉ ở|không phải)\b", part, re.IGNORECASE,
            )
            if index == 1 and qualification:
                clauses.clear()
            part = re.sub(
                r"^\s*(?:thực ra\s+|từ (?:tuần|tháng|hôm) này\s+|giờ\s+(?=mình|tôi|em))*",
                "", part, flags=re.IGNORECASE,
            )
            clauses.append(part.strip())
        for clause in clauses:
            clause = _CORRECTION_INTRO.sub("", clause)
            for key, pattern in _FACT_PATTERNS.items():
                match = pattern.match(clause)
                if match:
                    value = _fact_value(key, match.group(1))
                    if value:
                        facts[key] = value
    return facts


def _fact_value(key: str, value: str) -> str:
    if key == "name":
        value = re.split(r",|\s+và\s+|\s+nhưng\s+", value, maxsplit=1)[0]
    elif key == "location":
        location_clause = _CLAUSE_BOUNDARY.split(value, maxsplit=1)[0]
        if _NOISE.search(location_clause):
            return ""
        value = _LOCATION_END.split(value, maxsplit=1)[0].split(",", 1)[0]
    elif key == "profession":
        if re.match(r"^(?:việc|sống|đến|về|nhà|chỗ)\b", value, re.IGNORECASE):
            return ""
        value = _PROFESSION_END.split(value, maxsplit=1)[0].split(",", 1)[0]
    elif key == "interests":
        value = re.split(r",?\s+(?:và\s+)?cách (?:giải thích|trình bày)\b", value, maxsplit=1)[0]
        if re.search(r"\b(?:câu trả lời|cách giải thích|kiểu trả lời)\b", value, re.IGNORECASE):
            return ""
    elif key == "response_style":
        if not re.search(r"\b(?:ngắn|gọn|dài|chi tiết|ví dụ|bullet|gạch đầu dòng|bảng|trang trọng|súc tích|cấu trúc|thân thiện)\b", value, re.IGNORECASE):
            return ""
        value = re.sub(r"(?<!\w)ngắn(?!\s+gọn)\b", "ngắn gọn", value, flags=re.IGNORECASE)
    value = value.strip(" ,:;.")
    if _NOISE.search(value) or re.match(r"^(?:không|chỗ|quán|nhà hàng)\b", value, re.IGNORECASE):
        return ""
    return value if len(value) <= 180 else ""


def read_facts(text: str) -> dict[str, str]:
    facts = {}
    for line in text.splitlines():
        label, separator, value = line.removeprefix("- ").partition(": ")
        if line.startswith("- ") and separator and label in PROFILE_FIELDS and value:
            facts[label] = value
    return facts


def format_facts(facts: dict[str, str]) -> str:
    return "\n".join(f"- {key}: {facts[key]}" for key in PROFILE_FIELDS if key in facts)


def recall_response(message: str, facts: dict[str, str]) -> str:
    text = normalize_text(message).casefold()
    if not (_QUESTION.search(text) or _RECALL_REQUEST.search(text)):
        return "Mình đã nhận được tin nhắn."
    fields = [key for key, pattern in _QUERY_FIELDS.items() if re.search(pattern, text)]
    if not fields and _RECALL_REQUEST.search(text):
        fields = list(PROFILE_FIELDS)
    if not fields:
        return "Mình đã nhận được câu hỏi."
    known = [f"- {PROFILE_FIELDS[key]}: {facts[key]}" for key in fields if key in facts]
    missing = [PROFILE_FIELDS[key].lower() for key in fields if key not in facts]
    if missing:
        known.append("Mình chưa có thông tin về " + ", ".join(missing) + ".")
    return "\n".join(known)


def _merge_summary(previous: str, messages: list[dict[str, str]], max_items: int) -> str:
    facts = read_facts(previous)
    notes = [line.removeprefix("> ") for line in previous.splitlines() if line.startswith("> ")]
    for message in messages:
        if message["role"] != "user":
            continue
        content = message["content"]
        updates = extract_profile_updates(content)
        facts.update(updates)
        if not updates and not _QUESTION.search(content):
            note = normalize_text(content)[:100].rstrip()
            if note and note not in notes:
                notes.append(note)
    notes = notes[-max_items:] if max_items > 0 else []
    lines = [format_facts(facts), *(f"> {note}" for note in notes)]
    if not any(lines) and messages and max_items > 0:
        return "Hội thoại trước đã được rút gọn."
    return "\n".join(line for line in lines if line)


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    """Keep recognized facts and up to max_items short conversation excerpts."""
    return _merge_summary("", messages, max_items)


@dataclass
class CompactMemoryManager:
    """Keep recent messages and a bounded summary per thread."""

    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def append(self, thread_id: str, role: str, content: str) -> None:
        thread = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        messages = thread["messages"]
        messages.append({"role": role, "content": content})
        overflow = len(messages) - max(0, self.keep_messages)
        if overflow <= 0:
            return
        tokens = estimate_tokens(thread["summary"]) + sum(estimate_tokens(item["content"]) for item in messages)
        if tokens <= self.threshold_tokens:
            return
        thread["summary"] = _merge_summary(thread["summary"], messages[:overflow], max_items=2)
        del messages[:overflow]
        thread["compactions"] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        thread = self.state.get(thread_id, {"messages": [], "summary": "", "compactions": 0})
        return {**thread, "messages": [item.copy() for item in thread["messages"]]}

    def compaction_count(self, thread_id: str) -> int:
        return self.state.get(thread_id, {}).get("compactions", 0)
