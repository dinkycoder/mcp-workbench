"""Unit tests for the glossary: no MCP involved, just the data and lookup."""

from __future__ import annotations

import pytest

from workbench.server.glossary import Glossary, UnknownTermError, default_glossary, normalize

REQUIRED_TERMS = [
    "Host", "Client", "Server", "Tool", "Resource", "Prompt", "Transport", "stdio",
    "Streamable HTTP", "JSON-RPC", "tools/list", "tools/call", "inputSchema",
    "MCP-Protocol-Version", "Mcp-Method", "Mcp-Name", "_meta", "resultType", "Stateless core",
]


@pytest.fixture(scope="module")
def glossary() -> Glossary:
    return default_glossary()


def test_targets_spec_revision(glossary: Glossary) -> None:
    assert glossary.spec_revision == "2026-07-28"


def test_has_about_twenty_terms(glossary: Glossary) -> None:
    assert 20 <= len(glossary.entries) <= 40


@pytest.mark.parametrize("term", REQUIRED_TERMS)
def test_required_terms_present(glossary: Glossary, term: str) -> None:
    assert glossary.lookup(term).term == term


def test_entries_are_complete(glossary: Glossary) -> None:
    for entry in glossary.entries:
        assert entry.term and entry.category and entry.spec_section
        assert len(entry.definition) > 40, entry.term


def test_see_also_points_at_real_terms(glossary: Glossary) -> None:
    for entry in glossary.entries:
        for other in entry.see_also:
            assert glossary.lookup(other), f"{entry.term} -> {other}"


def test_no_duplicate_spellings(glossary: Glossary) -> None:
    seen: dict[str, str] = {}
    for entry in glossary.entries:
        for spelling in (entry.term, *entry.aliases):
            key = normalize(spelling)
            assert seen.setdefault(key, entry.term) == entry.term, f"{spelling!r} used twice"


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("streamable-http", "Streamable HTTP"),
        ("STREAMABLE HTTP", "Streamable HTTP"),
        ("`_meta`", "_meta"),
        ("mcp-name", "Mcp-Name"),
        ("  tools/call ", "tools/call"),
        ("input_schema", "inputSchema"),
        ("stateless", "Stateless core"),
        ("json rpc", "JSON-RPC"),
    ],
)
def test_lookup_is_forgiving(glossary: Glossary, typed: str, expected: str) -> None:
    assert glossary.lookup(typed).term == expected


def test_unknown_term_suggests_close_matches(glossary: Glossary) -> None:
    with pytest.raises(UnknownTermError) as info:
        glossary.lookup("tool/cal")
    assert "tools/call" in info.value.suggestions
    assert "Did you mean" in str(info.value)


def test_unknown_term_without_matches_still_helps(glossary: Glossary) -> None:
    with pytest.raises(UnknownTermError) as info:
        glossary.lookup("zzzzqqqq")
    assert info.value.suggestions == []
    assert "tools/call" in str(info.value)
