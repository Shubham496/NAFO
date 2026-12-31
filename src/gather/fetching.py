"""HTTP fetching, timezone/timestamp parsing, text cleanup & filtering helpers."""

from __future__ import annotations

import difflib
import email.utils
import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any, Optional
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from bs4 import BeautifulSoup

_LOGGER = logging.getLogger(__name__)

# Prebuilt offsets avoid tzdata failures on minimal Windows/CI Python installs.
_BUILTIN_OFFSETS: dict[str, timezone] = {
    "UTC": timezone.utc,
    "Etc/UTC": timezone.utc,
    "Asia/Kolkata": timezone(timedelta(hours=5, minutes=30)),
    "Asia/Calcutta": timezone(timedelta(hours=5, minutes=30)),
}
_TOKEN_RE = re.compile(r"[a-z0-9]+")
DEFAULT_FETCH_WORKERS = 5
_MAX_FUTURE_SKEW = timedelta(minutes=5)
_IST_SUFFIX_RE = re.compile(r"\s*\bIST\s*$", re.IGNORECASE)
_IST_TZ = timezone(timedelta(hours=5, minutes=30))


def _fetch_url_text(client: httpx.Client, url: str) -> Optional[str]:
    """Fetch URL body text, returning ``None`` on timeout or HTTP error."""
    try:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.text
    except Exception as exc:
        _LOGGER.warning("Feed/URL fetch failed for %s: %s", url, exc)
        return None


def resolve_timezone(tz_name: str) -> tzinfo:
    """Resolve an IANA timezone name with safe fallbacks for minimal Windows."""
    if tz_name in _BUILTIN_OFFSETS:
        return _BUILTIN_OFFSETS[tz_name]
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unsupported timezone without tzdata: {tz_name!r}") from exc


def strip_html_text(raw_html: str) -> str:
    """Extract clean plain text from HTML without keeping tags or image links."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    # Strip embedded media tags so gather never saves or scrapes article images.
    for tag in soup(["script", "style", "img", "noscript"]):
        tag.decompose()
    return " ".join(soup.get_text(" ", strip=True).split())


def parse_entry_timestamp(
    entry: Any,
    *,
    now_utc: Optional[datetime] = None,
    max_future_skew: timedelta = _MAX_FUTURE_SKEW,
) -> Optional[datetime]:
    """Parse an RSS/Atom entry timestamp into a timezone-aware UTC datetime."""
    parsed_dt: Optional[datetime] = None
    for key in ("published", "updated"):
        raw = entry.get(key)
        if isinstance(raw, str) and raw.strip():
            text = raw.strip()
            has_ist = bool(_IST_SUFFIX_RE.search(text))
            rfc_text = _IST_SUFFIX_RE.sub(" +0530", text) if has_ist else text
            try:
                dt = email.utils.parsedate_to_datetime(rfc_text)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=_IST_TZ if has_ist else timezone.utc)
                parsed_dt = dt.astimezone(timezone.utc)
                break
            except (TypeError, ValueError):
                pass
            try:
                if has_ist:
                    iso_text = _IST_SUFFIX_RE.sub("+05:30", text)
                elif text.endswith("Z"):
                    iso_text = text[:-1] + "+00:00"
                else:
                    iso_text = text
                dt = datetime.fromisoformat(iso_text)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=_IST_TZ if has_ist else timezone.utc)
                parsed_dt = dt.astimezone(timezone.utc)
                break
            except ValueError:
                pass

    if parsed_dt is None:
        for key in ("published_parsed", "updated_parsed"):
            parsed = entry.get(key)
            if parsed is not None:
                try:
                    parsed_dt = datetime(*parsed[:6], tzinfo=timezone.utc)
                    break
                except (TypeError, ValueError):
                    pass

    if parsed_dt is None:
        return None
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if parsed_dt > ref_now + max_future_skew:
        _LOGGER.warning(
            "Dropping entry with future timestamp %s (now=%s)",
            parsed_dt.isoformat(),
            ref_now.isoformat(),
        )
        return None
    return parsed_dt


def story_id_from_url(url: str) -> str:
    """Generate a deterministic 12-char story ID from a canonical URL."""
    return hashlib.sha1(url.strip().encode("utf-8")).hexdigest()[:12]


def _normalize_tokens(text: str) -> list[str]:
    """Extract lowercase alphanumeric tokens of length >= 3 for matching."""
    return [tok for tok in _TOKEN_RE.findall(text.lower()) if len(tok) >= 3]


def title_similarity(title_a: str, title_b: str) -> float:
    """Compute similarity in [0, 1] using sequence ratio and token Jaccard."""
    norm_a = " ".join(_normalize_tokens(title_a))
    norm_b = " ".join(_normalize_tokens(title_b))
    if not norm_a or not norm_b:
        return 0.0
    seq = difflib.SequenceMatcher(None, norm_a, norm_b).ratio()
    set_a, set_b = set(norm_a.split()), set(norm_b.split())
    union = set_a | set_b
    jaccard = len(set_a & set_b) / float(len(union)) if union else 0.0
    # Take the stricter signal (max) so reordered headlines still deduplicate.
    return max(seq, jaccard)


def extract_article_plain_text(
    url: str,
    client: httpx.Client,
    max_chars: int = 3500,
) -> str:
    """Fetch an article URL and extract plain paragraph text (no images)."""
    try:
        resp = client.get(url, timeout=10.0)
        if resp.status_code != 200:
            return ""
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "img"]):
            tag.decompose()
        paras = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
        clean = [
            p
            for p in paras
            if len(p) > 40
            and "subscribe" not in p.lower()
            and "cookie" not in p.lower()
        ]
        # Cap paragraphs and chars to keep downstream scriptwriter prompts bounded.
        return "\n".join(clean[:18])[:max_chars]
    except Exception:
        return ""


def _blocked_keyword_match(text: str, blocked_keywords: list[str]) -> Optional[str]:
    """Return the first whole-word/phrase blocked keyword match (simple plurals)."""
    lowered = text.lower()
    for raw_kw in blocked_keywords:
        kw = raw_kw.strip().lower()
        if not kw:
            continue
        parts = kw.split()
        last = parts[-1]
        if len(last) > 2 and last.endswith("y") and last[-2] not in "aeiou":
            last_pat = re.escape(last[:-1]) + r"(?:y|ies)"
        else:
            last_pat = re.escape(last) + r"(?:s|es)?"
        body_pats = [re.escape(p) for p in parts[:-1]] + [last_pat]
        pattern = r"(?<![a-z0-9])" + r"\s+".join(body_pats) + r"(?![a-z0-9])"
        if re.search(pattern, lowered):
            return raw_kw.strip()
    return None


def _is_blocked(title: str, summary: str, blocked_keywords: list[str]) -> bool:
    """Return True when any exclusion keyword matches on word/phrase boundaries."""
    if not blocked_keywords:
        return False
    matched = _blocked_keyword_match(f"{title} {summary}", blocked_keywords)
    if matched is not None:
        _LOGGER.info(
            "Dropped story/topic matching blocked keyword %r: %s",
            matched,
            title[:120],
        )
        return True
    return False


def _is_mostly_non_latin(text: str, threshold: float = 0.3) -> bool:
    """Return True when non-Latin script letters exceed ``threshold`` share."""
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return False
    non_latin = sum(1 for ch in letters if ord(ch) > 0x024F)
    return (non_latin / float(len(letters))) >= threshold


def _is_blocked_domain(url: str, source_name: str, blocked_domains: list[str]) -> bool:
    """Return True if URL host or Google News source matches a blocked domain."""
    if not blocked_domains:
        return False
    host = urlparse(url).netloc.lower().lstrip("www.")
    norm_source = re.sub(r"[^a-z0-9]+", "", (source_name or "").lower())
    for raw_dom in blocked_domains:
        dom = raw_dom.strip().lower().lstrip("www.")
        if not dom:
            continue
        if host == dom or host.endswith(f".{dom}"):
            return True
        # news.google.com wraps target URLs, so match source label against domain root.
        dom_root = re.sub(r"[^a-z0-9]+", "", dom.split(".")[0])
        if host == "news.google.com" and len(dom_root) >= 5 and dom_root in norm_source:
            return True
    return False
