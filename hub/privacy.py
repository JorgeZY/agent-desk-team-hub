"""Offline checks shared with the plugin. Never put rejected text in an error."""

import json
import re
import unicodedata
from pathlib import Path

_RULES = Path(__file__).resolve().parents[1] / "plugins" / "hub" / "lib" / "sensitive.json"
_PATTERNS = [
    (category, re.compile(pattern, re.IGNORECASE))
    for category, pattern in json.loads(_RULES.read_text(encoding="utf-8"))
]
_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u2060\ufeff]")
_LABELS = {
    "topic": "标题",
    "question": "问题",
    "answer": "答复",
    "source": "来源",
    "name": "角色名",
    "mission": "职责",
    "project": "项目别名",
    "skills": "专长",
}


class SensitiveContent(ValueError):
    """Only labels from the fixed allowlists below may be shown to the user."""


def _content(data: dict):
    for field, label in _LABELS.items():
        value = data.get(field)
        for text in value if isinstance(value, list) else [value]:
            if isinstance(text, str):
                if len(text) > 4000:
                    raise SensitiveContent("外发文字过长，请检查输入。")
                yield label, text
    for left, right in (("topic", "question"), ("answer", "source")):
        a, b = data.get(left), data.get(right)
        if isinstance(a, str) and a and isinstance(b, str) and b:
            yield f"{_LABELS[left]}和{_LABELS[right]}", a + b


def check_public(data: dict, *, proof: str | None = None) -> None:
    for label, text in _content(data):
        normalized = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))
        for category, pattern in _PATTERNS:
            if pattern.search(normalized):
                raise SensitiveContent(f"已拦截{label}中的{category}，请删除或脱敏后重试。")
        if proof and proof.lower() in normalized.lower():
            raise SensitiveContent(f"已拦截{label}中的会话标识，请删除或脱敏后重试。")
