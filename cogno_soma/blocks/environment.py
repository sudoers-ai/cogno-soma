"""The turn's ENVIRONMENT: one block, built once, for every prompt of the turn.

Who the persona is, the day, the time, who the contact is, by which channel they came. A fact that
each prompt derives by itself is a fact each prompt gets wrong alone, so the block is built once,
from values the host already holds, and the same text goes to the executor, to the voice and to
the judge. A judge that does not see the clock has no way to accept a reply that states the time.

Three rules it obeys:

* **the weekday is computed here**, never by a model, and by index, never by the process locale;
* **an unknown is said, not left out**: a line that disappears when its value is empty makes
  "nobody told us" and "this host never had the field" the same silence. The two values that say
  what the contact may do and where they are, ``contact_role`` and ``channel``, have no fallback
  at all: a blank one is a ``ValueError``;
* **the block ends with a rule** (``EnvironmentWording.rule``). Values alone are inert: a model
  that was told never to state a date from memory also refuses the date printed above it. The rule
  says that these values are verified and may be stated, and where that permission ends.

This block is appended to the prompts and never travels on a context carrier, so it goes through
the prompt guard here (``unguarded``), and every value is closed to one line.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Callable, Optional

from cogno_soma.blocks._text import check_templates, guarded, one_line
from cogno_soma.blocks.split import NameForm, inline, ref

#: By index: the locale of the process never writes a weekday into a prompt.
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

#: ``(day, language) -> text``: the day as a person of that language would read it aloud.
FormatDate = Callable[[date, str], str]


@dataclass(frozen=True)
class EnvironmentWording:
    """The lines of the block. The host's own text, with no default.

    ``today`` takes ``{iso}`` and ``{weekday}`` (in English, for a consumer that reasons about
    dates) and ``local_day`` takes ``{date}``, the one a reply may repeat word for word.
    ``contact_by_reference`` takes ``{ref}``, the pointer to the entry of the data named
    ``contact_tag``. ``rule`` closes the block, one line each."""

    header: str
    persona: str                 # {name}
    today: str                   # {iso} {weekday}
    local_day: str               # {date}
    time: str                    # {time} {zone}
    contact: str                 # {name} {role}
    contact_by_reference: str    # {ref} {role}
    contact_tag: str
    unknown_contact: str
    channel: str                 # {channel}
    company: str                 # {name}
    rule: "tuple[str, ...]"

    def __post_init__(self) -> None:
        check_templates(self, {
            "header": (), "persona": ("name",), "today": ("iso", "weekday"),
            "local_day": ("date",), "time": ("time", "zone"), "contact": ("name", "role"),
            "contact_by_reference": ("ref", "role"), "contact_tag": (), "unknown_contact": (),
            "channel": ("channel",), "company": ("name",)})
        if (not isinstance(self.rule, tuple) or not self.rule
                or not all(isinstance(line, str) and line.strip() for line in self.rule)):
            raise ValueError("EnvironmentWording.rule must be a tuple of lines, at least one")


def date_anchor(day: date, lang: str, *, wording: EnvironmentWording,
                format_date: FormatDate) -> str:
    """The two lines of the day: one for a machine, one a reply may repeat."""
    return (wording.today.format(iso=day.isoformat(), weekday=_WEEKDAYS[day.weekday()]) + "\n"
            + wording.local_day.format(date=format_date(day, lang)))


def _required(value: Any, name: str) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text:
        raise ValueError(f"{name} is required, and it is blank")
    return text


def environment_block(*, persona_label: "Optional[str]", persona_id: str, day: date,
                      now: datetime, tz_name: str, contact_label: "Optional[str]",
                      contact_role: str, channel: str, lang: str, contact_by_reference: bool,
                      wording: EnvironmentWording, format_date: FormatDate, name_form: NameForm,
                      name_limit: int, company: str = "", unguarded: bool = False) -> str:
    """The whole block, as one string. Pure: every value is a parameter.

    ``now`` is already the aware instant in ``tz_name``; nothing is converted here, so there is no
    second clock. ``day`` is separate from it because a host with an injected date has every other
    reader of the day on that one.

    ``contact_by_reference`` is ``contact_by_reference(contact_label, split=…)`` of the split
    module: the name is then in the data of the context, and this line points at it. It is ignored
    for a contact with no name, who has no entry to point at.

    ``company`` adds its line only when there is a name to say. It comes after every other value,
    so that the lines above it never move.

    ``unguarded=True`` writes the role, the channel, the zone and the persona's id as they came,
    line breaks included, and skips the prompt guard."""
    role = _required(contact_role, "contact_role")
    where = _required(channel, "channel")
    raw = unguarded is True

    def plain(value: str) -> str:
        return value if raw else one_line(value)

    def named(value: "Optional[str]") -> str:
        return inline((value or "").strip(), name_limit, name_form=name_form,
                      unguarded=unguarded)

    pid = (persona_id or "").strip()
    name = named(persona_label) or pid
    persona = f"{name} ({pid})" if pid and name != pid else (name or "—")
    label = (contact_label or "").strip()
    if contact_by_reference is True and label:
        contact = wording.contact_by_reference.format(ref=ref(wording.contact_tag),
                                                      role=plain(role))
    else:
        contact = wording.contact.format(name=named(label) or wording.unknown_contact,
                                         role=plain(role))
    lines = [wording.header,
             wording.persona.format(name=plain(persona)),
             date_anchor(day, lang, wording=wording, format_date=format_date),
             wording.time.format(time=f"{now:%H:%M}", zone=plain(tz_name)),
             contact,
             wording.channel.format(channel=plain(where))]
    company_name = named(company)
    if company_name:
        lines.append(wording.company.format(name=company_name))
    return guarded("\n".join([*lines, *wording.rule]), unguarded)


__all__ = ["EnvironmentWording", "FormatDate", "date_anchor", "environment_block"]
