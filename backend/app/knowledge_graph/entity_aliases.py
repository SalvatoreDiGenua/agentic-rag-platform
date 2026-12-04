"""Resolve acronym declarations backed by verified mentions in one PDF."""

import re
from collections import defaultdict
from dataclasses import replace
from itertools import chain
from uuid import UUID

from rdflib import URIRef

from ..services.document_structure import normalize_text
from .rdf import Entity, Evidence, Fact, normalize_name

_ACRONYM = re.compile(r"[A-Z][A-Z0-9]{1,9}")
_ACRONYM_CONNECTORS = frozenset(
    {"a", "an", "and", "of", "the", "di", "del", "della", "dei", "degli", "delle", "e"}
)


def is_acronym(name: str) -> bool:
    return _ACRONYM.fullmatch(name) is not None


def acronym_initials(name: str, *, expand_connectors: bool) -> set[str]:
    words = re.findall(r"\w+", name)
    if len(words) < 2:
        return set()
    initials = {"".join(word[0] for word in words).upper()}
    if expand_connectors:
        initials.add(
            "".join(
                word[0] for word in words if word.casefold() not in _ACRONYM_CONNECTORS
            ).upper()
        )
    return initials


def mentions_name(quote: str, name: str) -> bool:
    label = re.escape(normalize_name(normalize_text(name)))
    return (
        re.search(rf"(?<!\w){label}(?!\w)", normalize_name(normalize_text(quote)))
        is not None
    )


type AliasKey = tuple[UUID | None, str, str]


def resolve_document_aliases(
    document_id: UUID,
    mentions: list[tuple[Entity, Evidence]],
    statements: list[tuple[Fact, Evidence]],
    witnesses: list[tuple[Entity, Evidence]],
) -> tuple[list[tuple[Entity, Evidence]], list[tuple[Fact, Evidence]]]:
    """Use explicit declarations to consolidate unresolved, document-scoped acronyms."""
    short_quotes: dict[AliasKey, set[str]] = defaultdict(set)
    long_quotes: dict[Entity, set[str]] = defaultdict(set)
    for entity, evidence in witnesses:
        if evidence.document_id != document_id or entity.collection_id is None:
            continue
        if is_acronym(entity.name):
            short_quotes[entity.collection_id, entity.kind, entity.name].add(
                evidence.span.text
            )
        else:
            long_quotes[entity].add(evidence.span.text)

    candidates: dict[AliasKey, dict[URIRef, Entity]] = defaultdict(dict)
    for long, quotes in long_quotes.items():
        for acronym in acronym_initials(long.name, expand_connectors=True):
            key = (long.collection_id, long.kind, acronym)
            if key not in short_quotes:
                continue
            declaration = f"{long.name} ({acronym})"
            if any(
                mentions_name(quote, declaration)
                for quote in chain(quotes, short_quotes[key])
            ):
                candidates[key].setdefault(long.uri, long)

    unambiguous = {
        key: next(iter(matches.values()))
        for key, matches in candidates.items()
        if len(matches) == 1
    }
    replacements: dict[Entity, Entity] = {}
    aliases: dict[URIRef, set[str]] = defaultdict(set)
    for entity in chain(
        (entity for entity, _ in mentions),
        (
            endpoint
            for fact, _ in statements
            for endpoint in (fact.subject, fact.object)
        ),
    ):
        canonical = unambiguous.get((entity.collection_id, entity.kind, entity.name))
        if (
            canonical is not None
            and entity.scope == document_id
            and not entity.identity
        ):
            replacements[entity] = canonical
            aliases[canonical.uri].update(
                (entity.name, *entity.aliases, *canonical.aliases)
            )

    if not replacements:
        return mentions, statements

    def resolve(entity: Entity) -> Entity:
        resolved = replacements.get(entity, entity)
        additions = aliases.get(resolved.uri)
        if additions is None:
            return resolved
        combined = additions.union(resolved.aliases)
        combined.discard(resolved.name)
        return replace(resolved, aliases=tuple(sorted(combined)))

    resolved_mentions = [(resolve(entity), evidence) for entity, evidence in mentions]
    resolved_statements = []
    for fact, evidence in statements:
        subject, object_ = resolve(fact.subject), resolve(fact.object)
        if subject.uri == object_.uri and fact.subject.uri != fact.object.uri:
            continue
        resolved_statements.append((Fact(subject, fact.predicate, object_), evidence))
    return resolved_mentions, resolved_statements
