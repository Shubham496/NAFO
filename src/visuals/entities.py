"""Approved Indian entity image library & foreign-country guard (F44)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml
from PIL import Image, UnidentifiedImageError

from src.schemas import ScriptBeat, VisualAsset

logger = logging.getLogger(__name__)

SUPPORTED_IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp"})
DEFAULT_CONFIG_REL_PATH = Path("config") / "visual_entities.yaml"

_FOREIGN_CASE_INSENSITIVE_TERMS = (
    "uk",
    "u.k.",
    "united kingdom",
    "britain",
    "british",
    "england",
    "scotland",
    "wales",
    "london",
    "westminster",
    "house of commons",
    "house of lords",
    "downing street",
    "scotland yard",
    "met police",
    "metropolitan police",
    "u.s.",
    "u.s.a.",
    "usa",
    "united states",
    "america",
    "american",
    "washington",
    "white house",
    "capitol",
    "new york",
    "los angeles",
    "chicago",
    "senate",
    "pentagon",
    "fbi",
    "nypd",
    "lapd",
    "congress",
    "australia",
    "australian",
    "canberra",
    "sydney",
    "melbourne",
    "canada",
    "canadian",
    "ottawa",
    "toronto",
    "france",
    "french",
    "paris",
    "elysee",
    "germany",
    "german",
    "berlin",
    "bundestag",
    "reichstag",
    "japan",
    "japanese",
    "tokyo",
    "china",
    "chinese",
    "beijing",
    "shanghai",
    "pakistan",
    "pakistani",
    "islamabad",
    "lahore",
    "karachi",
    "rawalpindi",
    "bangladesh",
    "bangladeshi",
    "dhaka",
    "sri lanka",
    "sri lankan",
    "colombo",
    "nepal",
    "nepali",
    "nepalese",
    "kathmandu",
    "russia",
    "russian",
    "moscow",
    "kremlin",
    "duma",
    "ukraine",
    "ukrainian",
    "kyiv",
    "kiev",
    "israel",
    "israeli",
    "jerusalem",
    "tel aviv",
    "knesset",
    "iran",
    "iranian",
    "tehran",
    "europe",
    "european",
    "eu",
    "brussels",
    "strasbourg",
    "singapore",
    "dubai",
    "uae",
    "abu dhabi",
    "saudi arabia",
    "riyadh",
    "turkey",
    "turkish",
    "ankara",
    "brazil",
    "brazilian",
    "mexico",
    "mexican",
    "south africa",
    "south korea",
    "seoul",
    "north korea",
    "pyongyang",
    "italy",
    "italian",
    "rome",
    "spain",
    "spanish",
    "madrid",
    "new zealand",
    "wellington",
    "afghanistan",
    "kabul",
    "hong kong",
    "taiwan",
    "taipei",
    "indonesia",
    "jakarta",
    "malaysia",
    "thailand",
    "bangkok",
    "philippines",
    "manila",
    "egypt",
    "cairo",
    "nigeria",
    "kenya",
    "nairobi",
)

_INDIA_MARKER_TERMS = (
    "india",
    "indian",
    "bharat",
    "bharatiya",
    "hindustan",
    "new delhi",
    "delhi",
    "lutyens",
    "raisina",
    "mumbai",
    "bombay",
    "kolkata",
    "calcutta",
    "chennai",
    "madras",
    "bengaluru",
    "bangalore",
    "hyderabad",
    "pune",
    "ahmedabad",
    "jaipur",
    "lucknow",
    "patna",
    "bhopal",
    "chandigarh",
    "kochi",
    "thiruvananthapuram",
    "sriharikota",
    "guwahati",
    "varanasi",
    "nagpur",
    "indore",
    "surat",
    "noida",
    "gurugram",
    "gurgaon",
    "uttar pradesh",
    "maharashtra",
    "karnataka",
    "tamil nadu",
    "gujarat",
    "rajasthan",
    "west bengal",
    "kerala",
    "punjab",
    "bihar",
    "odisha",
    "assam",
    "telangana",
    "andhra pradesh",
    "sansad",
    "lok sabha",
    "rajya sabha",
    "rashtrapati bhavan",
    "rbi",
    "reserve bank of india",
    "isro",
    "gaganyaan",
    "chandrayaan",
    "sebi",
    "vande bharat",
    "irctc",
    "bharatiya rail",
    "indian railways",
    "delhi police",
    "mumbai police",
    "up police",
    "crpf",
    "cisf",
    "bsf",
    "election commission of india",
    "chunav aayog",
    "nirvachan sadan",
    "supreme court of india",
    "sarvochch nyayalaya",
)


def _compile_term_pattern(
    term: str, *, case_sensitive: bool = False
) -> re.Pattern[str]:
    """Compile a word-boundary regex for an alias or marker phrase."""
    escaped = r"\s+".join(re.escape(part) for part in term.strip().split())
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])", flags)


_FOREIGN_PATTERNS = tuple(
    _compile_term_pattern(t) for t in _FOREIGN_CASE_INSENSITIVE_TERMS
) + (_compile_term_pattern("US", case_sensitive=True),)

_INDIA_MARKER_PATTERNS = tuple(_compile_term_pattern(t) for t in _INDIA_MARKER_TERMS)


def has_foreign_country_marker(text: str) -> bool:
    """Return True when ``text`` references a non-India country or institution."""
    if not text:
        return False
    return any(pat.search(text) for pat in _FOREIGN_PATTERNS)


def has_india_marker(*parts: Optional[str]) -> bool:
    """Return True when combined metadata carries an explicit India marker."""
    combined = " ".join(p for p in parts if p)
    if not combined:
        return False
    return any(pat.search(combined) for pat in _INDIA_MARKER_PATTERNS)


@dataclass(frozen=True)
class VisualEntity:
    """One configured Indian entity entry from ``config/visual_entities.yaml``."""

    id: str
    folder: Path
    aliases: tuple[str, ...]
    generic_aliases: frozenset[str] = frozenset()
    specific_patterns: tuple[re.Pattern[str], ...] = field(default=(), repr=False)
    generic_patterns: tuple[re.Pattern[str], ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class EntityMatch:
    """Result of matching a beat against the approved Indian entity library."""

    entity_id: str
    folder: Path
    asset: Optional[VisualAsset]
    requires_india_marker: bool = True


def _beat_search_text(beat: ScriptBeat) -> str:
    """Combine a beat's title, on-screen text, and stock query for matching."""
    parts = (
        beat.chapter_title or "",
        beat.on_screen_text or "",
        beat.visual_query or "",
    )
    return " ".join(p.strip() for p in parts if p and p.strip())


def _list_approved_images(folder: Path) -> list[Path]:
    """Return sorted image files inside ``folder``, or empty list if missing."""
    if not folder.is_dir():
        return []
    return sorted(
        p
        for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES
    )


def _read_image_size(path: Path) -> Optional[tuple[int, int]]:
    """Read pixel dimensions for an approved entity image."""
    try:
        with Image.open(path) as img:
            width, height = img.size
    except (OSError, UnidentifiedImageError):
        logger.warning("Skipping unreadable entity image: %s", path)
        return None
    if width <= 0 or height <= 0:
        return None
    return width, height


class EntityLibrary:
    """Matches beats to approved Indian entity photos with non-repeating rotation."""

    def __init__(self, entities: tuple[VisualEntity, ...] = ()) -> None:
        self.entities = entities
        self._last_used: dict[str, Path] = {}
        self._cursor: dict[str, int] = {}

    @classmethod
    def load(
        cls,
        config_path: Path,
        *,
        project_root: Optional[Path] = None,
    ) -> EntityLibrary:
        """Load entity definitions from YAML; return empty library if absent."""
        if not config_path.is_file():
            return cls()
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        root = project_root or config_path.resolve().parent.parent
        entries: list[VisualEntity] = []
        for item in raw.get("entities") or ():
            entity_id = str(item.get("id", "")).strip()
            raw_folder = str(item.get("folder", "")).strip()
            aliases = tuple(
                str(a).strip() for a in (item.get("aliases") or ()) if str(a).strip()
            )
            if not entity_id or not raw_folder or not aliases:
                continue
            generic = frozenset(
                str(a).strip().lower()
                for a in (item.get("generic_aliases") or ())
                if str(a).strip()
            )
            folder = Path(raw_folder)
            if not folder.is_absolute():
                folder = root / folder
            specific_pats = tuple(
                _compile_term_pattern(a) for a in aliases if a.lower() not in generic
            )
            generic_pats = tuple(
                _compile_term_pattern(a) for a in aliases if a.lower() in generic
            )
            entries.append(
                VisualEntity(
                    id=entity_id,
                    folder=folder,
                    aliases=aliases,
                    generic_aliases=generic,
                    specific_patterns=specific_pats,
                    generic_patterns=generic_pats,
                )
            )
        return cls(tuple(entries))

    @classmethod
    def from_project(cls, project_root: Path) -> EntityLibrary:
        """Load ``config/visual_entities.yaml`` relative to ``project_root``."""
        return cls.load(
            project_root / DEFAULT_CONFIG_REL_PATH,
            project_root=project_root,
        )

    def find_entity(self, beat: ScriptBeat) -> Optional[VisualEntity]:
        """Return the first matching Indian entity, respecting foreign guards."""
        text = _beat_search_text(beat)
        if not text:
            return None
        is_foreign = has_foreign_country_marker(text)
        # Check specific (unambiguously Indian) aliases across all entities first
        # so e.g. "Indian Parliament debates UK trade deal" matches parliament.
        for entity in self.entities:
            if any(pat.search(text) for pat in entity.specific_patterns):
                return entity
        if is_foreign:
            return None
        for entity in self.entities:
            if any(pat.search(text) for pat in entity.generic_patterns):
                return entity
        return None

    def has_approved_image(self, beat: ScriptBeat) -> bool:
        """Return True when ``beat`` matches an entity with at least one image."""
        entity = self.find_entity(beat)
        return entity is not None and bool(_list_approved_images(entity.folder))

    def _pick_image(self, entity: VisualEntity) -> Optional[tuple[Path, int, int]]:
        """Select the next valid image, avoiding back-to-back repeats."""
        candidates = _list_approved_images(entity.folder)
        if not candidates:
            return None
        count = len(candidates)
        start = self._cursor.get(entity.id, 0) % count
        last = self._last_used.get(entity.id)
        for offset in range(count):
            idx = (start + offset) % count
            path = candidates[idx]
            if count > 1 and last is not None and path == last:
                continue
            size = _read_image_size(path)
            if size is not None:
                self._last_used[entity.id] = path
                self._cursor[entity.id] = (idx + 1) % count
                return path, size[0], size[1]
        if last is not None and count > 1:
            size = _read_image_size(last)
            if size is not None:
                return last, size[0], size[1]
        return None

    def match_beat(self, beat: ScriptBeat) -> Optional[EntityMatch]:
        """Match a beat and return an approved asset (or log if folder is empty)."""
        entity = self.find_entity(beat)
        if entity is None:
            return None
        picked = self._pick_image(entity)
        if picked is None:
            logger.warning(
                "Indian entity '%s' matched beat '%s' but has no approved images "
                "in '%s'. Add verified photos to avoid foreign lookalikes.",
                entity.id,
                beat.beat_id,
                entity.folder,
            )
            return EntityMatch(
                entity_id=entity.id,
                folder=entity.folder,
                asset=None,
                requires_india_marker=True,
            )
        img_path, width, height = picked
        asset = VisualAsset(
            beat_id=beat.beat_id,
            local_path=str(img_path.resolve()),
            provider="public_domain",
            license="Approved Indian Entity Library",
            source_url=f"local://entities/{entity.id}/{img_path.name}",
            width=width,
            height=height,
            story_source_url=beat.source_url,
        )
        return EntityMatch(
            entity_id=entity.id,
            folder=entity.folder,
            asset=asset,
            requires_india_marker=True,
        )
