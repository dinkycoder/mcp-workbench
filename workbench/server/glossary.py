"""The glossary behind the ``define_mcp_term`` tool.

This module is deliberately plain Python with no MCP imports. Keeping the
*business logic* separate from the *protocol plumbing* is good practice for
any MCP server: you can unit test it directly, and the server module only has
to translate between MCP and these functions.

Glossary JSON schema (``glossary.json``)::

    {
      "schema_version": 1,
      "spec_revision": "2026-07-28",
      "terms": [
        {
          "term": "tools/call",            # canonical display name
          "aliases": ["call tool"],         # other spellings that should match
          "category": "method",             # architecture|primitive|transport|protocol|method|field|header
          "definition": "Plain-language definition.",
          "spec_section": "server/tools",   # path under /specification/2026-07-28/
          "see_also": ["Tool", "tools/list"]
        }
      ]
    }
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

GLOSSARY_PATH = Path(__file__).with_name("glossary.json")


@dataclass(frozen=True)
class GlossaryEntry:
    """One defined term, exactly as stored in ``glossary.json``."""

    term: str
    aliases: tuple[str, ...]
    category: str
    definition: str
    spec_section: str
    see_also: tuple[str, ...]


class UnknownTermError(LookupError):
    """Raised when a term is not in the glossary. Carries close matches."""

    def __init__(self, term: str, suggestions: list[str]) -> None:
        self.term = term
        self.suggestions = suggestions
        if suggestions:
            hint = "Did you mean: " + ", ".join(repr(s) for s in suggestions) + "?"
        else:
            hint = "Try a core MCP term such as 'tool', 'tools/call', 'stdio' or '_meta'."
        super().__init__(f"Unknown MCP term {term!r}. {hint}")


def normalize(text: str) -> str:
    """Fold a user-typed term into a lookup key.

    Case, surrounding quotes/backticks, and the difference between spaces,
    hyphens and underscores are ignored, so ``"Streamable-HTTP"``,
    ``"streamable http"`` and ``"`_meta`"`` all find their entries.
    """
    text = text.strip().strip("`'\"").lower()
    return re.sub(r"[\s\-_]+", " ", text).strip()


class Glossary:
    """An in-memory, case-insensitive index over the glossary entries."""

    def __init__(self, entries: list[GlossaryEntry], spec_revision: str) -> None:
        self.entries = entries
        self.spec_revision = spec_revision
        # Map every normalised spelling (name and aliases) to its entry.
        self._index: dict[str, GlossaryEntry] = {}
        for entry in entries:
            for spelling in (entry.term, *entry.aliases):
                self._index[normalize(spelling)] = entry

    @classmethod
    def load(cls, path: Path = GLOSSARY_PATH) -> "Glossary":
        """Read and validate ``glossary.json``."""
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = [
            GlossaryEntry(
                term=item["term"],
                aliases=tuple(item.get("aliases", [])),
                category=item["category"],
                definition=item["definition"],
                spec_section=item["spec_section"],
                see_also=tuple(item.get("see_also", [])),
            )
            for item in data["terms"]
        ]
        return cls(entries, data["spec_revision"])

    @property
    def terms(self) -> list[str]:
        """Canonical names of every term, in file order."""
        return [entry.term for entry in self.entries]

    def lookup(self, term: str) -> GlossaryEntry:
        """Return the entry for ``term`` or raise :class:`UnknownTermError`."""
        key = normalize(term)
        if key in self._index:
            return self._index[key]
        raise UnknownTermError(term, self.suggest(term))

    def suggest(self, term: str, limit: int = 3) -> list[str]:
        """Return up to ``limit`` canonical term names that look like ``term``.

        Two strategies, merged in order: fuzzy similarity (catches typos such
        as ``"tool/call"``) and substring containment (catches partial words
        such as ``"protocol"``).
        """
        key = normalize(term)
        if not key:
            return []
        found: list[str] = []
        for match in difflib.get_close_matches(key, self._index.keys(), n=limit * 2, cutoff=0.6):
            found.append(self._index[match].term)
        for spelling, entry in self._index.items():
            if len(key) >= 3 and (key in spelling or spelling in key):
                found.append(entry.term)
        # De-duplicate while keeping order.
        unique = list(dict.fromkeys(found))
        return unique[:limit]


@lru_cache(maxsize=1)
def default_glossary() -> Glossary:
    """The glossary shipped with the package, loaded once per process."""
    return Glossary.load()
