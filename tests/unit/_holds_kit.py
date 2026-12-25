"""An invented deployment for the ``cogno_soma.holds`` tests: its tools, words and clock reader."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from types import SimpleNamespace

from cogno_soma.holds.choice import ChoiceWords
from cogno_soma.holds.decision import CANCEL, CHARGE, RECORD, REMOVE, HoldRules


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def tokens(text: str) -> "list[str]":
    return re.findall(r"[^\W_]+", fold(text))


@dataclass(frozen=True)
class Clock:
    hour: int
    minute: int
    ambiguous: bool


_CLOCK = re.compile(r"\b(\d{1,2})(?::(\d{2})|\s?h(?:oras)?(\d{2})?)(?![\w:])|(?<=às )(\d{1,2})\b(?![:h/.])")


def clock_spans(text: str):
    for m in _CLOCK.finditer(text):
        hour, minute = int(m[1] or m[4]), int(m[2] or m[3] or 0)
        yield m.start(), m.end(), Clock(hour, minute, hour < 12 and not m[2])


class Facts:
    """``post`` sends to a room and ``tell`` to a person; the rest send nothing."""

    about = "context"
    text = {"post": "body", "tell": "body"}
    when = {"post": "at", "tell": "at"}

    def delivered_text(self, tool):
        return self.text.get(tool, "")

    def third_party(self, tool):
        return tool in self.text

    def recipient_name(self, tool):
        return {"post": "room", "tell": "person"}.get(tool, "")

    def composed_when(self, tool):
        return ""

    def schedule_when(self, tool):
        return self.when.get(tool, "")


FACTS = Facts()
RULES = HoldRules(facts=FACTS, clock_spans=clock_spans, tokens=tokens, fold=fold, max_turns=3,
                  tool_kinds={"earn": RECORD, "erase": REMOVE, "unbook": CANCEL, "bill": CHARGE},
                  send_imperatives=("envie", "manda"), message_nouns=("mensagem", "aviso"))
WORDS = ChoiceWords(tokens=tokens, fold=fold,
                    ordinals={"1": 0, "primeira": 0, "2": 1, "segunda": 1, "second": 1, "terceira": 2})


def call(tool, **arguments):
    return {"tool": tool, "arguments": arguments}


POST = call("post", room="Sala Azul", body="torneio 12/11 no pátio", at="2031-03-04 14:00")
POST_NOW = call("post", room="Sala Azul", body="chegaram 12 caixas")


def state(*held, **more):
    return {"awaiting_confirmation": True, "held": list(held), **more}


def names_search(table):
    """A ``search_name`` that answers from ``{query: id or "ask"}``, and what it was asked."""
    asked = []

    def search(query, entries, *, said=""):
        asked.append((query, entries, said))
        found = table.get(query, "none")
        sure = found not in ("ask", "none")
        return SimpleNamespace(outcome="sure" if sure else found,
                               chosen=SimpleNamespace(id=found) if sure else None, options=())
    search.asked = asked
    return search
