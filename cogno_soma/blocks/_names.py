"""Finding a thing BY NAME: the caller's rule, or an exactly equal name.

How near two names have to be is a policy of the application, and one it should have once. So no
module of this package carries a rule of its own: a function that has to find a name takes
``search_name=None``.

* With ``None`` only an exactly equal name counts, and nothing is suggested.
* A caller passes its one rule, called as ``search_name(query, [(id, label), …], said="")``.
  ``query`` is the name looked for and ``said`` what the person wrote. The answer is read by
  attribute: ``.chosen``, the one entry the rule is sure of, or ``None``; and ``.options``, the
  entries it would suggest. Each has ``.id``. An id that was not handed in is no answer.
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Sequence

SearchName = Callable[..., Any]


def the_one(query: str, names: Sequence[str], search_name: "Optional[SearchName]", *,
            said: str = "") -> str:
    """The one of ``names`` that ``query`` is, or ``""``."""
    if search_name is None:
        return query if query and query in names else ""
    chosen = getattr(search_name(query, [(n, n) for n in names], said=said), "chosen", None)
    found = getattr(chosen, "id", None)
    return found if isinstance(found, str) and found in names else ""


def suggested(query: str, names: Sequence[str], search_name: SearchName, *,
              said: str = "") -> "list[str]":
    """The ones of ``names`` the rule suggests for ``query``, in the order it gives them."""
    options = getattr(search_name(query, [(n, n) for n in names], said=said), "options", None)
    return list(dict.fromkeys(i for i in (getattr(o, "id", None) for o in options or ())
                              if isinstance(i, str) and i in names))
