"""Doubles for the rules of ``cogno_soma.reply``: a tiny value grammar, a fold, and a turn."""

from __future__ import annotations

import difflib
import re
import unicodedata
from decimal import Decimal
from types import SimpleNamespace

from cogno_anima import metakeys as mk
from cogno_anima.types import EgoResult, EgoStep, PipelineContext, StageMetrics, ToolExecution

from cogno_soma.reply.provenance import ScanLimits, ValueReader


def fold(text, *, punctuation=False, collapse_whitespace=False, strip=False):
    out = unicodedata.normalize("NFKD", text or "")
    out = "".join(c for c in out if not unicodedata.combining(c)).casefold()
    if punctuation:
        out = "".join(c if c.isalnum() or c.isspace() else " " for c in out)
    if collapse_whitespace:
        out = re.sub(r"\s+", " ", out)
    return out.strip() if strip else out


def word_diff(a, b):
    matcher = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    return matcher.ratio(), [op for op in matcher.get_opcodes() if op[0] != "equal"]


def urls_in(text):
    return re.findall(r"https?://\S+", text)


class Grammar:
    """Money (``$ 1,250.00``), percentages, dates (``5/10`` or ``5/10/2031``), ``14h``, ``3 days``."""

    _VALUE = re.compile(r"(?P<cur>\$ ?)(?P<amount>-?\d(?:[\d.,]*\d)?)|(?P<pct>\d+)%"
                        r"|(?P<d>\d{1,2})/(?P<m>\d{1,2})(?:/(?P<y>\d{4}))?"
                        r"|(?P<n>\d+)(?P<u>h\b| days\b| lustra\b)")

    def _found(self, text):
        for m in self._VALUE.finditer(text):
            if m["amount"]:
                number = m["amount"].replace(",", "")
                yield m.group(0), ("money", Decimal(number if number.count(".") < 2 else number.replace(".", "")).normalize())
            elif m["pct"]:
                yield m.group(0), ("pct", Decimal(m["pct"]))
            elif m["d"]:
                year = int(m["y"]) if m["y"] else None
                yield m.group(0), ("date", int(m["d"]), int(m["m"]), year)
            else:
                unit = {"h": "h", " days": "d", " lustra": "lustrum"}[m["u"]]
                yield m.group(0), ("unit", Decimal(m["n"]), unit)

    def declared_values(self, text, *, limit=128):
        return tuple(dict.fromkeys(lit for lit, _ in self._found(text)))[:limit]

    def value_keys(self, text):
        return [key for _, key in self._found(text)]

    def values_declared(self, reply, declared):
        have = self.value_keys("\n".join(declared))
        said = self.value_keys(reply)
        return bool(said) and all(any(k[:3] == h[:3] and None in (k[3], h[3]) or k == h
                                      for h in have) for k in said)


def hour_twins(key):
    if key[0] == "time" and key[2] == 0:
        return [("unit", Decimal(key[1]), "h")]
    if key[0] == "unit" and key[2] == "h" and key[1] <= 23:
        return [("time", int(key[1]), 0)]
    return []


def reader(source=100_000, turn=200_000, reply=100_000, **changes):
    parts = {"grammar": Grammar(), "clock_time": re.compile(r"\b(\d{1,2}):(\d{2})\b"),
             "hour_twins": hour_twins, "as_money": "$ {}".format, "clock_prefixes": ("[NOW] ",),
             "limits": ScanLimits(source=source, turn=turn, reply=reply)}
    return ValueReader(**{**parts, **changes})


def executions(ctx):
    """The union of the turn, short: what the carrier holds, then the surviving attempt."""
    ego = getattr(ctx, "ego_result", None)
    return [*(ctx.turn_executions or []), *(ego.tools_executed if ego else [])]


def read(result, tool="lookup", ok=True, **arguments):
    return ToolExecution(tool=tool, arguments=arguments, result=result, ok=ok, side_effect=False)


def write(result, tool="book", ok=True, **arguments):
    return ToolExecution(tool=tool, arguments=arguments, result=result, ok=ok, side_effect=True)


def turn(*calls, said="", reply="", critique=None, survived=(), **metadata):
    """A turn as it stands once the voice has written. With a ``critique``, one the judge
    rejected to the end."""
    ctx = PipelineContext(user_input=said)
    ctx.turn_executions = list(calls)
    if survived:
        ctx.ego_result = EgoResult(
            steps=[EgoStep(index=0, path="native", assistant_text="", tool_calls=list(survived))],
            metrics=StageMetrics(stage="ego", elapsed_ms=0.0, tokens_in=1, tokens_out=1, model="m"))
    ctx.superego_result = SimpleNamespace(response=reply, blocked=False)
    ctx.metadata.update(metadata)
    if critique is not None:
        ctx.metadata[mk.JUDGE_VERDICT] = {"approved": False, "attempts": 2}
        ctx.metadata[mk.VOICE_CORRECTION] = {"reason": critique}
    return ctx


class Unreadable:
    """An object every reading of which raises, with a text no log may show."""

    def __getattr__(self, name):
        raise RuntimeError("secret words of somebody")


def broken(*_args, **_kwargs):
    raise RuntimeError("secret words of somebody")


class Facts:
    """The declarations of four invented tools: two deliver to a third party, one to the contact
    themselves, and one delivers a text the application renders."""

    _TEXT = {"post_note": "message", "tell_person": "message", "remind": "message",
             "mail": "rendered"}

    def delivered_text(self, tool):
        return self._TEXT.get(tool, "")

    def third_party(self, tool):
        return tool in ("post_note", "tell_person", "mail")

    def recipient_name(self, tool):
        return "person" if tool == "tell_person" else ""
