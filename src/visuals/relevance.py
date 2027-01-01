"""Stage 4: Anti-noise, subtype conflict, category & public-domain heuristics."""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, ConfigDict

from src.schemas import ScriptBeat

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_PROPER_NOUN_RE = re.compile(r"\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})+\b")
_PD_OFFICIAL_NAME_RE = re.compile(
    r"\b(?:Shri|Smt|Dr|Rep\.?|Minister|Administrator|Senator|Governor|Mayor|"
    r"President|Chancellor|Ambassador)\s+"
    r"(?:[A-Z][a-z]{2,}\s+){0,2}([A-Z][a-z]{2,})\b"
)
_WHITE_HOUSE_RE = re.compile(r"\bwhite[\s-]+house\b", re.IGNORECASE)
_PD_MUSEUM_TERMS: tuple[str, ...] = ("museum", "sangrahalaya")
_PD_INDIA_CONTEXT_TERMS: frozenset[str] = frozenset(
    {
        "india",
        "indian",
        "delhi",
        "mumbai",
        "bengaluru",
        "kolkata",
        "chennai",
        "rbi",
        "sebi",
        "lok sabha",
        "rajya sabha",
        "sansad",
        "modi",
        "supreme court of india",
    }
)
_PD_INDIA_CIVIC_TERMS: frozenset[str] = frozenset(
    {
        "parliament",
        "government",
        "govt",
        "ministry",
        "minister",
        "court",
        "assembly",
        "secretariat",
        "civic",
        "capitol",
        "senate",
    }
)
_PD_INDIA_CANDIDATE_MARKERS: frozenset[str] = frozenset(
    {
        "india",
        "indian",
        "new delhi",
        "sansad",
        "lok sabha",
        "rajya sabha",
        "rashtrapati bhavan",
    }
)

_DISALLOWED_VISUAL_TERMS: tuple[str, ...] = (
    "green screen",
    "greenscreen",
    "chroma key",
    "mockup",
    "vector",
    "clipart",
    "cartoon",
    "anime",
    "3d render",
    "template",
    "matrix",
    "green code",
    "green computer code",
    "computer code on screen",
    "code on screen",
    "binary code",
    "glowing green",
    "falling code",
    "watermark",
    "shutterstock",
    "getty",
    "alamy",
    "istock",
    "dreamstime",
)

# Data-driven structural/subject subtype conflict table:
# (query_triggers, optional_anchor_terms, conflicting_candidate_terms, reason)
_SUBTYPE_CONFLICT_RULES: tuple[
    tuple[frozenset[str], frozenset[str], frozenset[str], str], ...
] = (
    (
        frozenset(
            {
                "concrete",
                "viaduct",
                "girder",
                "beam",
                "flyover",
                "overpass",
                "arch",
                "stone",
                "box",
                "railway",
                "metro",
            }
        ),
        frozenset({"bridge", "viaduct", "flyover", "overpass"}),
        frozenset(
            {
                "suspension",
                "cable-stayed",
                "cable stayed",
                "golden gate",
                "brooklyn",
                "tower bridge",
                "rope",
                "wooden",
                "bamboo",
                "footbridge",
            }
        ),
        "concrete/beam/arch bridge conflicts with suspension/wooden bridge",
    ),
    (
        frozenset({"suspension", "cable-stayed", "cable stayed"}),
        frozenset({"bridge"}),
        frozenset({"stone arch", "wooden", "rope", "bamboo", "viaduct"}),
        "suspension bridge conflicts with stone/wooden/viaduct bridge",
    ),
    (
        frozenset({"wooden", "timber", "rope", "bamboo"}),
        frozenset({"bridge"}),
        frozenset({"suspension", "concrete", "highway", "steel", "overpass"}),
        "wooden/rope bridge conflicts with modern highway/suspension bridge",
    ),
    (
        frozenset({"metro", "subway", "bullet", "high-speed", "electric", "vande"}),
        frozenset({"train", "rail", "railway", "metro", "subway"}),
        frozenset({"steam", "coal", "vintage", "antique"}),
        "modern electric/metro rail conflicts with steam/vintage locomotive",
    ),
    (
        frozenset({"solar", "photovoltaic"}),
        frozenset(),
        frozenset({"coal", "smokestack", "nuclear", "diesel"}),
        "solar power conflicts with fossil/nuclear plant",
    ),
    (
        frozenset({"wind", "turbine"}),
        frozenset({"energy", "power", "farm", "wind"}),
        frozenset({"coal", "smokestack", "solar panel"}),
        "wind energy conflicts with coal/solar imagery",
    ),
    (
        frozenset({"airliner", "passenger", "commercial", "airport"}),
        frozenset({"plane", "aircraft", "aviation", "flight", "airport"}),
        frozenset({"fighter", "warplane", "biplane", "military jet"}),
        "commercial aviation conflicts with military/vintage aircraft",
    ),
    (
        frozenset({"cargo", "container", "freighter"}),
        frozenset({"ship", "vessel", "port", "cargo", "container"}),
        frozenset({"cruise", "yacht", "sailboat", "canoe"}),
        "cargo shipping conflicts with leisure boat imagery",
    ),
    (
        frozenset({"warship", "naval", "destroyer", "submarine", "carrier"}),
        frozenset(),
        frozenset({"cruise", "yacht", "sailboat", "fishing boat"}),
        "naval vessel conflicts with civilian leisure vessel",
    ),
    (
        frozenset(
            {
                "wildlife",
                "forest",
                "hunting",
                "jungle",
                "tribal",
                "rural",
                "village",
                "farmer",
                "agriculture",
            }
        ),
        frozenset(),
        frozenset(
            {
                "glass building",
                "clear glass",
                "skyscraper",
                "glass facade",
                "office tower",
                "corporate office",
            }
        ),
        "wildlife/forest/rural topic conflicts with modern glass skyscraper",
    ),
    (
        frozenset({"indian", "india", "rbi", "reserve bank"}),
        frozenset(
            {
                "flag",
                "police",
                "court",
                "parliament",
                "building",
                "government",
                "bank",
                "minister",
                "official",
                "capital",
            }
        ),
        frozenset(
            {
                "american-flag",
                "united states",
                "massachusetts",
                "milford",
                "nypd",
                "us flag",
                "white house",
                "wells fargo",
                "wesbanco",
                "bank of america",
                "bank of canada",
                "seychelles",
                "frankfort, ky",
                "kentucky",
            }
        ),
        "Indian civic/bank/flag query conflicts with explicit foreign landmark/bank",
    ),
)

_QUALIFIER_TOKENS: frozenset[str] = frozenset(
    {
        "concrete",
        "viaduct",
        "girder",
        "beam",
        "flyover",
        "overpass",
        "arch",
        "stone",
        "suspension",
        "cable-stayed",
        "wooden",
        "railway",
        "metro",
        "electric",
        "bullet",
        "solar",
        "wind",
        "hydro",
        "thermal",
        "cargo",
        "container",
        "naval",
        "passenger",
        "commercial",
        "highway",
    }
)

_GENERIC_QUERY_TOKENS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "angle",
        "aerial",
        "area",
        "are",
        "as",
        "at",
        "back",
        "background",
        "big",
        "blur",
        "blurred",
        "building",
        "by",
        "center",
        "centre",
        "city",
        "close",
        "closeup",
        "day",
        "detail",
        "details",
        "digital",
        "exterior",
        "focus",
        "focused",
        "for",
        "foreground",
        "from",
        "front",
        "global",
        "government",
        "govt",
        "high",
        "house",
        "image",
        "in",
        "india",
        "indian",
        "indoor",
        "indoors",
        "interior",
        "is",
        "issue",
        "landscape",
        "large",
        "local",
        "low",
        "macro",
        "modern",
        "national",
        "new",
        "news",
        "of",
        "office",
        "old",
        "on",
        "or",
        "outdoor",
        "outdoors",
        "overhead",
        "people",
        "person",
        "photo",
        "picture",
        "plan",
        "policy",
        "portrait",
        "report",
        "room",
        "scene",
        "scheme",
        "service",
        "shot",
        "side",
        "small",
        "state",
        "system",
        "tech",
        "technology",
        "texture",
        "the",
        "time",
        "to",
        "top",
        "town",
        "update",
        "view",
        "wide",
        "with",
        "work",
        "working",
        "world",
        "year",
    }
)

_SAFE_COMMONS_PREFIXES: tuple[str, ...] = (
    "public domain",
    "pd-",
    "cc0",
    "cc-by",
    "cc by",
    "ogl",
    "open government licence",
    "godl",
)
_UNSAFE_LICENSE_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:nc|nd|fair\s+use|copyrighted|"
    r"all\s+rights\s+reserved|non[- ]commercial|no[- ]derivatives)"
    r"(?:$|[^a-z0-9])",
    re.IGNORECASE,
)
_NAMED_INFRA_HINTS: frozenset[str] = frozenset(
    {
        "bridge",
        "viaduct",
        "dam",
        "tunnel",
        "expressway",
        "airport",
        "station",
        "port",
        "plant",
        "reactor",
        "spacecraft",
        "satellite",
        "temple",
        "monument",
        "parliament",
        "court",
    }
)
_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "tech_ai",
        ("ai", "tech", "server", "chip", "semiconductor", "software", "cloud", "data"),
    ),
    (
        "economy_finance",
        ("economy", "bank", "rbi", "sebi", "market", "rupee", "trade", "oil", "gdp"),
    ),
    (
        "mobility_ev",
        ("ev", "electric", "train", "metro", "rail", "aviation", "airport", "car"),
    ),
    (
        "cyber_policy",
        ("cyber", "law", "court", "policy", "government", "ministry", "parliament"),
    ),
    (
        "environment_agri",
        ("solar", "wind", "climate", "water", "river", "agri", "farm", "forest"),
    ),
    (
        "infra",
        ("bridge", "viaduct", "highway", "road", "port", "dam", "tunnel", "building"),
    ),
)

_ENTITY_TERMS: frozenset[str] = frozenset(
    {
        "india",
        "japan",
        "jharkhand",
        "kolkata",
        "delhi",
        "mumbai",
        "bengaluru",
        "brussels",
        "quad",
        "parliament",
        "ministry",
        "government",
        "commissioner",
        "court",
    }
)


class RelevanceResult(BaseModel):
    """Outcome of anti-noise and structural subtype compatibility checks."""

    model_config = ConfigDict(extra="forbid")

    eligible: bool
    score: float
    reason: str = "ok"


def _tokenize(text: str) -> set[str]:
    """Extract lowercase alphanumeric/hyphen tokens for relevance matching."""
    return set(_TOKEN_RE.findall(text.lower()))


def evaluate_candidate_relevance(
    query: str,
    tags: str,
    *,
    title: str = "",
    description: str = "",
    query_history: str = "",
    story_context: str = "",
    is_public_domain: bool = False,
) -> RelevanceResult:
    """Score candidate relevance while rejecting mockups and subtype conflicts."""
    candidate_text = " ".join(
        part for part in (tags, title, description, query_history) if part
    ).lower()
    if not candidate_text.strip():
        return RelevanceResult(eligible=False, score=0.0, reason="empty metadata")

    for bad in _DISALLOWED_VISUAL_TERMS:
        if bad in candidate_text:
            return RelevanceResult(
                eligible=False,
                score=-100.0,
                reason=f"disallowed visual term: {bad}",
            )

    q_only_tokens = _tokenize(query.lower())
    q_lower = f"{query} {story_context}".strip().lower()
    q_tokens = _tokenize(q_lower)
    c_tokens = _tokenize(candidate_text)

    if _WHITE_HOUSE_RE.search(query) and not _WHITE_HOUSE_RE.search(candidate_text):
        return RelevanceResult(
            eligible=False,
            score=-50.0,
            reason="exact phrase mismatch: query requires 'white house'",
        )

    for triggers, anchors, conflicts, reason in _SUBTYPE_CONFLICT_RULES:
        has_trigger = any(
            (term in q_lower if " " in term or "-" in term else term in q_tokens)
            for term in triggers
        )
        has_anchor = (
            True
            if not anchors
            else any(
                (term in q_lower if " " in term else term in q_tokens)
                for term in anchors
            )
        )
        if has_trigger and has_anchor:
            for conflict in conflicts:
                matched = (
                    conflict in candidate_text
                    if " " in conflict or "-" in conflict
                    else conflict in c_tokens
                )
                if matched:
                    return RelevanceResult(
                        eligible=False,
                        score=-50.0,
                        reason=f"subtype conflict ({reason}): matched {conflict!r}",
                    )

    if is_public_domain:
        raw_cand_text = " ".join(part for part in (title, description, tags) if part)
        if not any(term in q_lower for term in _PD_MUSEUM_TERMS):
            for term in _PD_MUSEUM_TERMS:
                if term in candidate_text:
                    return RelevanceResult(
                        eligible=False,
                        score=-50.0,
                        reason=f"public_domain museum photo mismatch: {term!r}",
                    )
        for match in _PD_OFFICIAL_NAME_RE.finditer(raw_cand_text):
            surname = match.group(1).lower()
            if (
                surname
                not in {
                    "india",
                    "indian",
                    "delhi",
                    "union",
                    "home",
                    "finance",
                    "defence",
                    "defense",
                    "foreign",
                    "prime",
                    "chief",
                    "cabinet",
                    "state",
                    "house",
                    "council",
                    "ministry",
                    "office",
                    "speaking",
                    "meeting",
                    "addressing",
                }
                and surname not in q_tokens
            ):
                return RelevanceResult(
                    eligible=False,
                    score=-50.0,
                    reason=(
                        "public_domain official/person mismatch: "
                        f"candidate names {match.group(1)!r}"
                    ),
                )
        is_india_ctx = any(
            (term in q_lower if " " in term else term in q_tokens)
            for term in _PD_INDIA_CONTEXT_TERMS
        )
        is_civic_query = bool(q_tokens & _PD_INDIA_CIVIC_TERMS)
        if is_india_ctx and is_civic_query:
            has_india_marker = any(
                (term in candidate_text if " " in term else term in c_tokens)
                for term in _PD_INDIA_CANDIDATE_MARKERS
            )
            if not has_india_marker:
                return RelevanceResult(
                    eligible=False,
                    score=-50.0,
                    reason=(
                        "public_domain civic/parliament mismatch: "
                        "Indian context requires India/Indian marker in candidate"
                    ),
                )

    subject_q = q_only_tokens - _GENERIC_QUERY_TOKENS
    subject_overlap = subject_q & c_tokens
    overlap = q_only_tokens & c_tokens
    if not overlap:
        return RelevanceResult(
            eligible=False, score=0.0, reason="no keyword overlap with query"
        )
    if subject_q and not subject_overlap:
        return RelevanceResult(
            eligible=False,
            score=0.0,
            reason="only generic keyword overlap with query",
        )
    if len(subject_q) >= 2 and len(subject_overlap) < 2:
        return RelevanceResult(
            eligible=False,
            score=0.0,
            reason="insufficient subject-token overlap with query",
        )
    place_nouns = frozenset(
        {
            "building",
            "buildings",
            "hall",
            "court",
            "office",
            "hq",
            "headquarters",
            "parliament",
            "ministry",
            "station",
            "school",
            "hospital",
            "stadium",
        }
    )
    place_matches = place_nouns | frozenset(
        {"architecture", "facade", "tower", "house", "palace", "courthouse", "campus"}
    )
    if (q_only_tokens & place_nouns) and len(subject_overlap) < 2:
        # Block unrelated objects (e.g. a broom) when a building/court query hits only
        # a single adjective like "municipal".
        if not (c_tokens & place_matches):
            return RelevanceResult(
                eligible=False,
                score=0.0,
                reason="missing structural building/place subject in candidate",
            )

    score = float(len(subject_overlap)) * 3.0 + float(len(overlap - subject_overlap))
    if description:
        desc_overlap = subject_q & _tokenize(description)
        score += float(len(desc_overlap)) * 1.5
    matched_qualifiers = overlap & _QUALIFIER_TOKENS
    score += float(len(matched_qualifiers)) * 3.0

    # Mild penalty if query asked for a structural qualifier absent from metadata.
    requested_qualifiers = q_only_tokens & _QUALIFIER_TOKENS
    missing_qualifiers = requested_qualifiers - c_tokens
    score -= float(len(missing_qualifiers)) * 0.5
    return RelevanceResult(eligible=True, score=score, reason="ok")


def infer_stock_category(beat: ScriptBeat) -> str:
    """Infer one of the 6 ``StockCatalog`` folders from beat fields."""
    haystack = " ".join(
        p
        for p in (beat.category or "", beat.chapter_title or "", beat.visual_query)
        if p
    ).lower()
    tokens = _tokenize(haystack)
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(kw in tokens or kw in haystack for kw in keywords):
            return category
    return "infra"


def should_try_public_domain(beat: ScriptBeat) -> Optional[str]:
    """Return a concise Wikimedia query strictly for named landmark/entity beats."""
    # Search visual_query first for proper nouns, then headline/chapter separately so
    # adjacent Title-Cased fields never concatenate into one unmatchable phrase.
    fields = (beat.visual_query, beat.chapter_title or "", beat.on_screen_text or "")
    combined = " ".join(p for p in fields if p)
    tokens = _tokenize(combined)
    landmark_hints = tokens & _NAMED_INFRA_HINTS
    if not landmark_hints:
        return None
    hint = next(iter(sorted(landmark_hints)))

    proper: list[str] = []
    for field in fields:
        if field:
            proper.extend(_PROPER_NOUN_RE.findall(field))
    if proper:
        words: list[str] = []
        seen: set[str] = set()
        for word in proper[0].split():
            lw = word.lower()
            if lw not in seen:
                seen.add(lw)
                words.append(word)
        if hint not in seen and len(words) < 4:
            words.append(hint)
        elif hint not in seen and len(words) >= 4:
            words = words[:3] + [hint]
        return " ".join(words[:4])

    matched_entities = [
        w for w in _TOKEN_RE.findall(combined.lower()) if w in _ENTITY_TERMS
    ]
    if matched_entities:
        entity = matched_entities[0]
        if hint != entity:
            return f"{entity} {hint}".strip()
        return entity
    return None


def _is_safe_commons_license(license_short: str) -> bool:
    """Allow strictly commercial-safe Public Domain / CC-BY / CC-BY-SA licenses."""
    norm = " ".join(license_short.lower().split())
    if not norm:
        return False
    if _UNSAFE_LICENSE_RE.search(norm):
        return False
    return any(norm.startswith(prefix) for prefix in _SAFE_COMMONS_PREFIXES)
