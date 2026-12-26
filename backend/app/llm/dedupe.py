"""Повторы в ответе модели: уже показанное предложение второй раз не выводится."""

import re

_END = re.compile(r"[.!?…]+[»\")]*\s+")
MIN_WORDS = 3  # короткие «Нет.» и «Стой!» повторяться могут


def _norm(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold().replace("ё", "е")))


class Deduper:
    """Потоковый фильтр: задерживает текст, только пока он похож на начало уже сказанного."""

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self._buf = ""  # текущее предложение
        self._sent = 0  # сколько символов из него уже отдано

    def _finish(self, sentence: str) -> str:
        key = _norm(sentence)
        repeated = not self._sent and key in self._seen and len(key.split()) >= MIN_WORDS
        out = "" if repeated else sentence[self._sent :]
        self._seen.add(key)
        self._sent = 0
        return out

    def feed(self, text: str) -> str:
        self._buf += text
        out = ""
        while match := _END.search(self._buf):
            sentence, self._buf = self._buf[: match.end()], self._buf[match.end() :]
            out += self._finish(sentence)
        key = _norm(self._buf)
        if self._buf and (self._sent or (key and not any(s.startswith(key) for s in self._seen))):
            out += self._buf[self._sent :]
            self._sent = len(self._buf)
        return out

    def flush(self) -> str:
        """Конец одного ответа модели."""
        out = self._finish(self._buf) if self._buf else ""
        self._buf = ""
        return out
