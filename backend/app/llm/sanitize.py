"""Очистка ответа модели от служебного и разбор вызовов инструментов, написанных текстом.

Qwen иногда вместо function-calling пишет вызов прямо в прозу. Такой вызов нельзя
ни показывать игроку, ни терять: код должен его выполнить.
"""

import json
import re

from app.voice.speakers import MARKER_RE, PARTIAL_MARKER_RE

_FUNCTION_RE = re.compile(r"<function=(\w+)>(.*?)(?:</function>|$)", re.S)
_PARAM_RE = re.compile(r"<parameter=(\w+)>\s*(.*?)\s*</parameter>", re.S)
_KWARG_RE = re.compile(r"(\w+)\s*=\s*(\"[^\"]*\"|'[^']*'|[^,()]+)")

_JUNK = (
    MARKER_RE,
    re.compile(r"<think>.*?(?:</think>|$)", re.S),
    re.compile(r"```.*?(?:```|$)", re.S),
    re.compile(r"\[\s*механика\b[^\n]*(?:\]|$)", re.I | re.M),
    re.compile(r"^\W*механика\s*:[^\n]*", re.I | re.M),
    re.compile(r"\{\s*\"[a-z_]+\"\s*:[^{}]*\}"),
    re.compile(r"</?[a-zA-Z_|｜][^<>\n]*>"),
    re.compile(r"\*+call_tool\*+|call_tool"),
    re.compile(r"\*\*"),
)

# всё, с чего может начинаться служебное: в русской прозе латиницы и скобок нет
_SUSPICIOUS_RE = re.compile(r"[A-Za-z<\[{`*_]|механика", re.I)


def _value(raw: str):
    raw = raw.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw.strip("\"'")


def _json_at(text: str, start: int) -> dict | None:
    try:
        obj, _ = json.JSONDecoder().raw_decode(text, start)
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def extract_calls(text: str, names: set[str]) -> tuple[int | None, list[tuple[str, dict]]]:
    """Найти текстовые вызовы известных инструментов: (позиция первого, [(имя, аргументы)])."""
    found: list[tuple[int, str, dict]] = []
    for m in _FUNCTION_RE.finditer(text):
        if m[1] in names:
            found.append((m.start(), m[1], {k: _value(v) for k, v in _PARAM_RE.findall(m[2])}))
    for m in re.finditer(r"\{", text):
        obj = _json_at(text, m.start())
        if obj and obj.get("name") in names and isinstance(obj.get("arguments"), dict):
            found.append((m.start(), obj["name"], obj["arguments"]))
    if names:
        pattern = r"\**(?<![\w\"=])(" + "|".join(sorted(names)) + r")\b\**\s*:?\s*"
        for m in re.finditer(pattern, text):
            rest = text[m.end() :]
            if rest.startswith("("):
                inner = rest[1 : rest.find(")")] if ")" in rest else rest[1:]
                if inner.lstrip().startswith("{"):
                    args = _json_at(inner.lstrip(), 0)
                else:
                    args = {k: _value(v) for k, v in _KWARG_RE.findall(inner)}
            elif rest.startswith("{"):
                args = _json_at(rest, 0)
            else:
                continue
            if args is not None:
                found.append((m.start(), m[1], args))
    if not found:
        return None, []
    found.sort(key=lambda item: item[0])
    first = found[0][0]
    tag = text.rfind("<tool_call>", 0, first)
    if tag != -1:
        first = tag
    return first, [(name, args) for _, name, args in found]


def _strip_junk(text: str) -> str:
    for pattern in _JUNK:
        text = pattern.sub("", text)
    return text


def strip_mechanics(text: str) -> str:
    """Убрать служебное из готового текста (история, сохранение в БД)."""
    return _strip_junk(text).strip()


class StreamSanitizer:
    """Отдаёт чистую прозу сразу, а всё подозрительное держит до конца ответа модели."""

    def __init__(self, names: set[str] | None = None) -> None:
        self._buf = ""
        self._held = False
        self._names = names or set()
        self.calls: list[tuple[str, dict]] = []

    def feed(self, text: str) -> str:
        self._buf += text
        if self._held:
            return ""
        # метки голосов убираем на лету, чтобы стрим не замирал на реплике NPC
        self._buf = MARKER_RE.sub("", self._buf)
        match = _SUSPICIOUS_RE.search(self._buf)
        if match:
            cut = match.start()
            self._held = not PARTIAL_MARKER_RE.match(self._buf, cut)
        else:
            cut = len(self._buf)
            word = "механика"
            for k in range(len(word) - 1, 0, -1):
                if self._buf.lower().endswith(word[:k]):
                    cut -= k
                    break
        emit, self._buf = self._buf[:cut], self._buf[cut:]
        return emit

    def flush(self) -> str:
        buf, self._buf, self._held = self._buf, "", False
        first, self.calls = extract_calls(buf, self._names)
        if first is not None:
            # всё после вызова — исход, придуманный до ответа кода
            buf = buf[:first]
        return _strip_junk(buf).rstrip()
