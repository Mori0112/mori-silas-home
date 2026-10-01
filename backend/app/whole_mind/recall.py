"""Closed active-search values. Relevance never grants current use or attention."""
from dataclasses import dataclass
import hashlib

from .scene import canonical, integer, keys, require

CAPABILITY = 'controlled-recall-v1'
CONTRACT = 'active-recall-request-v1'
RESULT = 'active-recall-result-v1'
METHOD = 'literal-relevance-v1'
OUTPUT = 'controlled-recall-output-v1'
ACCEPTANCE = 'recall-acceptance-v1'
SOURCES = ('memory', 'mori_evidence', 'accepted_silas_reply')
DEEPEN = ('original_words', 'evidence_check', 'finer_time_context',
          'memory_insufficient', 'inspect_basis')
PAGE_SIZE = 64
MAX_PAGES = 32
MAX_CANDIDATES = 16


def validate_output(value):
    """Query proposal is not a Decision, Memory effect, or recall adoption."""
    keys(value, 'contract reply query reply_basis speech')
    require(value['contract'] == OUTPUT and value['reply_basis'] == 'independent'
            and value['speech'] == 'ordinary', 'Unsupported Recall effect/claim')
    from ..turn_service import _normalize_provider_output
    require(type(value['reply']) is list and len(value['reply']) <= 8, 'Unbounded Recall reply')
    if value['reply']:
        _normalize_provider_output(value['reply'])
    if value['query'] is not None:
        RecallQuery.parse(value['query'])
    return value


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class RecallQuery:
    """A proposal only: no permission, owner or Budget authority in this value."""
    terms: tuple[str, ...] = ()
    phrase: str = ''
    match: str = 'all'
    source: str = 'memory'
    purpose: str = 'current_use'
    reason: str = 'active_search'
    exact: str | None = None
    time_field: str = 'accepted_at_ms'
    start: int | None = None
    end: int | None = None
    exact_version: int | None = None

    def __post_init__(self):
        require(type(self.terms) is tuple and len(self.terms) <= 8
                and len(set(self.terms)) == len(self.terms), 'Invalid search terms')
        for term in self.terms:
            require(type(term) is str and 0 < len(term.encode('utf-8')) <= 128,
                    'Unbounded search term')
        require(type(self.phrase) is str and len(self.phrase.encode('utf-8')) <= 512,
                'Unbounded search phrase')
        require(self.match in ('all', 'any') and self.source in SOURCES
                and self.purpose in ('current_use', 'historical_only'), 'Unsupported search scope')
        require(self.reason in ('active_search',) + DEEPEN
                and (self.source == 'memory' or self.reason in DEEPEN), 'Deep search reason required')
        require(self.time_field in ('accepted_at_ms', 'occurred_at_ms'), 'Unknown time meaning')
        for stamp in (self.start, self.end):
            require(stamp is None or 0 <= integer(stamp) <= 2**53-1, 'Invalid search time')
        require(self.start is None or self.end is None or self.start <= self.end, 'Inverted time range')
        require(self.exact is None or (type(self.exact) is str and 0 < len(self.exact) <= 128),
                'Invalid exact reference')
        require(self.exact_version is None or (self.exact is not None and
                1 <= integer(self.exact_version) <= 2**31-1), 'Invalid exact version')
        require(bool(self.terms or self.phrase or self.exact or self.start is not None or self.end is not None),
                'Empty search proposal')

    def value(self):
        return dict(terms=list(self.terms), phrase=self.phrase, match=self.match, source=self.source,
                    purpose=self.purpose, reason=self.reason, exact=self.exact,
                    time_field=self.time_field, start=self.start, end=self.end,
                    exact_version=self.exact_version)

    @classmethod
    def parse(cls, value):
        keys(value, 'terms phrase match source purpose reason exact time_field start end exact_version')
        require(type(value['terms']) is list, 'Typed search terms required')
        return cls(**{**value, 'terms': tuple(value['terms'])})


def signals(query, identity, content, timestamp):
    """Literal Chinese spans work without claiming segmentation or synonyms.

    No source gets rewritten. Character offsets are local matching signals;
    any supplied slice is separately pinned by canonical UTF-8 byte offsets.
    """
    require(type(query) is RecallQuery and type(content) is str, 'Typed literal query required')
    if query.exact is not None and query.exact != identity:
        return None
    if query.start is not None or query.end is not None:
        if timestamp is None:
            return None
        if ((query.start is not None and timestamp < query.start)
                or (query.end is not None and timestamp > query.end)):
            return None
    phrase = content.find(query.phrase) if query.phrase else -1
    if query.phrase and phrase < 0:
        return None
    positions = tuple(content.find(t) for t in query.terms)
    hits = tuple(n for n, p in enumerate(positions) if p >= 0)
    if query.terms and ((query.match == 'all' and len(hits) != len(query.terms)) or not hits):
        return None
    present = tuple(p for p in positions if p >= 0)
    span = max(present) - min(present) if present else 0
    return dict(exact=query.exact is not None, phrase=phrase, terms=list(hits),
                positions=list(positions), span=span, time=timestamp)


def relevance(candidate):
    value = candidate['signals']
    return (not value['exact'], value['phrase'] < 0, -len(value['terms']), value['span'])


def rank(candidates):
    """Order IDs by raw relevance only; identical relevance remains ambiguous."""
    ordered = sorted(candidates, key=lambda c: (relevance(c), canonical(c['source'])))
    for candidate in ordered:
        candidate['competing'] = [other['id'] for other in ordered
                                  if other['id'] != candidate['id'] and relevance(other) == relevance(candidate)]
    return ordered
