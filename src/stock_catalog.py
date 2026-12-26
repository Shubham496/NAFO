"""SQLite + FTS5 searchable catalog and nomenclature for reusable stock media.

Organizes downloaded stock assets under ``assets/stock/<category>/`` using
self-describing filenames:
``<category>__<slug-keywords>__<aspect>__<provider>_<provider_id>.<ext>``
and indexes metadata, tags, license info, QA status, and usage history in
``assets/stock/catalog.db`` for instant local reuse before calling external APIs.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

STOCK_CATEGORIES: tuple[str, ...] = (
    "infra",
    "tech_ai",
    "economy_finance",
    "mobility_ev",
    "cyber_policy",
    "environment_agri",
)

AspectLabel = Literal["16x9", "9x16", "1x1"]
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS stock_assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL,
    provider_asset_id TEXT NOT NULL,
    category TEXT NOT NULL,
    filename TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    aspect TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    query_history TEXT NOT NULL DEFAULT '',
    license TEXT NOT NULL,
    source_url TEXT NOT NULL,
    visual_ok INTEGER NOT NULL DEFAULT 1,
    reject_reason TEXT,
    use_count INTEGER NOT NULL DEFAULT 0,
    last_used_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(provider, provider_asset_id)
);

-- FTS5 external-content table: triggers below keep it in sync with stock_assets.
CREATE VIRTUAL TABLE IF NOT EXISTS stock_assets_fts USING fts5(
    tags,
    description,
    category,
    filename,
    query_history,
    content='stock_assets',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS stock_assets_ai AFTER INSERT ON stock_assets BEGIN
    INSERT INTO stock_assets_fts(
        rowid, tags, description, category, filename, query_history
    )
    VALUES (
        new.id, new.tags, new.description, new.category, new.filename,
        new.query_history
    );
END;

CREATE TRIGGER IF NOT EXISTS stock_assets_ad AFTER DELETE ON stock_assets BEGIN
    INSERT INTO stock_assets_fts(
        stock_assets_fts, rowid, tags, description, category, filename,
        query_history
    )
    VALUES (
        'delete', old.id, old.tags, old.description, old.category,
        old.filename, old.query_history
    );
END;

CREATE TRIGGER IF NOT EXISTS stock_assets_au AFTER UPDATE ON stock_assets BEGIN
    INSERT INTO stock_assets_fts(
        stock_assets_fts, rowid, tags, description, category, filename,
        query_history
    )
    VALUES (
        'delete', old.id, old.tags, old.description, old.category,
        old.filename, old.query_history
    );
    INSERT INTO stock_assets_fts(
        rowid, tags, description, category, filename, query_history
    )
    VALUES (
        new.id, new.tags, new.description, new.category, new.filename,
        new.query_history
    );
END;
"""


def _utc_now_iso() -> str:
    """Return current UTC timestamp formatted as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


def slugify_keywords(text: str, max_len: int = 48) -> str:
    """Convert free-text keywords into a clean lowercase hyphenated slug."""
    slug = _NON_ALNUM_RE.sub("-", text.lower()).strip("-")
    if not slug:
        return "stock"
    if len(slug) > max_len:
        slug = slug[:max_len].rstrip("-")
    return slug or "stock"


def infer_aspect(width: int, height: int) -> AspectLabel:
    """Classify image dimensions into ``16x9``, ``9x16``, or ``1x1``."""
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid dimensions: {width}x{height}")
    if width > height:
        return "16x9"
    if height > width:
        return "9x16"
    return "1x1"


def validate_category(category: str) -> str:
    """Validate and normalize a stock folder category."""
    cleaned = category.strip().lower()
    if cleaned not in STOCK_CATEGORIES:
        raise ValueError(
            f"Unknown stock category {category!r}; "
            f"expected one of {STOCK_CATEGORIES}"
        )
    return cleaned


def build_stock_filename(
    category: str,
    keywords: str,
    aspect: AspectLabel,
    provider: str,
    provider_asset_id: str,
    ext: str = "jpg",
) -> str:
    """Build deterministic self-describing filename for reusable stock media."""
    cat = validate_category(category)
    slug = slugify_keywords(keywords)
    prov = slugify_keywords(provider, max_len=20).replace("-", "_")
    pid = slugify_keywords(str(provider_asset_id), max_len=32).replace("-", "_")
    clean_ext = ext.lstrip(".").lower() or "jpg"
    return f"{cat}__{slug}__{aspect}__{prov}_{pid}.{clean_ext}"


def _build_fts_query(raw_query: str) -> str:
    """Sanitize a free-text query into a safe FTS5 prefix OR expression."""
    tokens = _FTS_TOKEN_RE.findall(raw_query.lower())
    unique_tokens: list[str] = []
    for tok in tokens:
        # Drop 1-char tokens so noise like "a" or "s" doesn't flood prefix matches.
        if len(tok) >= 2 and tok not in unique_tokens:
            unique_tokens.append(tok)
    if not unique_tokens:
        return ""
    # Quote each token so FTS5 operators (AND/OR/NOT) in queries stay literals.
    return " OR ".join(f'"{tok}"*' for tok in unique_tokens)


class StockRecord(BaseModel):
    """Typed view of an indexed stock asset in ``catalog.db``."""

    model_config = ConfigDict(extra="forbid")

    id: int
    provider: str
    provider_asset_id: str
    category: str
    filename: str
    rel_path: str
    width: int
    height: int
    aspect: AspectLabel
    tags: str
    description: str = ""
    query_history: str
    license: str
    source_url: str
    visual_ok: bool
    reject_reason: Optional[str] = None
    use_count: int
    last_used_at: Optional[str] = None
    created_at: str


def _row_to_record(row: sqlite3.Row) -> StockRecord:
    """Convert a SQLite row into a typed ``StockRecord``."""
    return StockRecord(
        id=int(row["id"]),
        provider=str(row["provider"]),
        provider_asset_id=str(row["provider_asset_id"]),
        category=str(row["category"]),
        filename=str(row["filename"]),
        rel_path=str(row["rel_path"]),
        width=int(row["width"]),
        height=int(row["height"]),
        aspect=row["aspect"],
        tags=str(row["tags"]),
        description=str(row["description"]) if "description" in row.keys() else "",
        query_history=str(row["query_history"]),
        license=str(row["license"]),
        source_url=str(row["source_url"]),
        visual_ok=bool(row["visual_ok"]),
        reject_reason=row["reject_reason"],
        use_count=int(row["use_count"]),
        last_used_at=row["last_used_at"],
        created_at=str(row["created_at"]),
    )


class StockCatalog:
    """SQLite + FTS5 catalog managing reusable stock media under ``assets/stock``."""

    def __init__(self, stock_root: Path, db_path: Optional[Path] = None) -> None:
        self.stock_root = stock_root.resolve()
        self.stock_root.mkdir(parents=True, exist_ok=True)
        for cat in STOCK_CATEGORIES:
            (self.stock_root / cat).mkdir(parents=True, exist_ok=True)
        self.db_path = (db_path or (self.stock_root / "catalog.db")).resolve()
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        # WAL allows concurrent readers during pipeline visual resolution/QA.
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.executescript(_SCHEMA_SQL)
        self._migrate_description_column()
        self._conn.commit()

    def _migrate_description_column(self) -> None:
        """Add ``description`` column and rebuild FTS5 index on legacy DBs."""
        cols = {
            str(r["name"])
            for r in self._conn.execute("PRAGMA table_info(stock_assets)").fetchall()
        }
        if "description" not in cols:
            self._conn.execute(
                "ALTER TABLE stock_assets ADD COLUMN "
                "description TEXT NOT NULL DEFAULT ''"
            )
        fts_row = self._conn.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type='table' AND name='stock_assets_fts'"
        ).fetchone()
        fts_sql = str(fts_row["sql"] or "") if fts_row is not None else ""
        if "description" not in fts_sql:
            # FTS5 schemas cannot be ALTERed in place; drop, recreate, and rebuild.
            self._conn.executescript("""
                DROP TRIGGER IF EXISTS stock_assets_ai;
                DROP TRIGGER IF EXISTS stock_assets_ad;
                DROP TRIGGER IF EXISTS stock_assets_au;
                DROP TABLE IF EXISTS stock_assets_fts;
                """)
            self._conn.executescript(_SCHEMA_SQL)
            self._conn.execute(
                "INSERT INTO stock_assets_fts(stock_assets_fts) VALUES('rebuild')"
            )

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()

    def __enter__(self) -> StockCatalog:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def target_path(
        self,
        category: str,
        keywords: str,
        width: int,
        height: int,
        provider: str,
        provider_asset_id: str,
        ext: str = "jpg",
    ) -> Path:
        """Compute canonical destination path inside ``assets/stock/<category>/``."""
        cat = validate_category(category)
        aspect = infer_aspect(width, height)
        fname = build_stock_filename(
            cat, keywords, aspect, provider, provider_asset_id, ext=ext
        )
        return self.stock_root / cat / fname

    def register_asset(
        self,
        *,
        provider: str,
        provider_asset_id: str,
        category: str,
        rel_path: str,
        width: int,
        height: int,
        tags: str,
        query: str,
        license_name: str,
        source_url: str,
        description: str = "",
        visual_ok: bool = True,
    ) -> StockRecord:
        """Insert or merge a stock asset record keyed by ``(provider, asset_id)``."""
        cat = validate_category(category)
        aspect = infer_aspect(width, height)
        filename = Path(rel_path).name
        clean_desc = " ".join(description.split()).strip()
        existing = self._conn.execute(
            "SELECT * FROM stock_assets WHERE provider = ? AND provider_asset_id = ?",
            (provider, str(provider_asset_id)),
        ).fetchone()

        if existing is not None:
            merged_queries = self._merge_terms(existing["query_history"], query)
            merged_tags = self._merge_terms(existing["tags"], tags)
            # Keep whichever description carries more visual detail on re-ingest.
            existing_desc = str(existing["description"] or "").strip()
            final_desc = (
                clean_desc if len(clean_desc) > len(existing_desc) else existing_desc
            )
            self._conn.execute(
                """
                UPDATE stock_assets
                SET tags = ?, description = ?, query_history = ?,
                    rel_path = ?, filename = ?
                WHERE id = ?
                """,
                (
                    merged_tags,
                    final_desc,
                    merged_queries,
                    rel_path,
                    filename,
                    existing["id"],
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM stock_assets WHERE id = ?", (existing["id"],)
            ).fetchone()
            assert row is not None
            return _row_to_record(row)

        now_iso = _utc_now_iso()
        cur = self._conn.execute(
            """
            INSERT INTO stock_assets (
                provider, provider_asset_id, category, filename, rel_path,
                width, height, aspect, tags, description, query_history,
                license, source_url, visual_ok, use_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                provider,
                str(provider_asset_id),
                cat,
                filename,
                rel_path,
                width,
                height,
                aspect,
                tags.strip(),
                clean_desc,
                query.strip(),
                license_name.strip(),
                source_url.strip(),
                1 if visual_ok else 0,
                now_iso,
            ),
        )
        self._conn.commit()
        row = self._conn.execute(
            "SELECT * FROM stock_assets WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        assert row is not None
        return _row_to_record(row)

    @staticmethod
    def _merge_terms(existing: str, addition: str) -> str:
        """Append comma-separated terms missing from ``existing`` (case-insensitive)."""
        parts = [p.strip() for p in existing.split(",") if p.strip()]
        for item in [a.strip() for a in addition.split(",") if a.strip()]:
            if item.lower() not in {p.lower() for p in parts}:
                parts.append(item)
        return ", ".join(parts)

    def search_local(
        self,
        query: str,
        *,
        aspect: Optional[AspectLabel] = "16x9",
        min_width: int = 1280,
        min_height: int = 720,
        category: Optional[str] = None,
        exclude_ids: Optional[set[int]] = None,
        cooldown_days: Optional[int] = None,
        limit: int = 5,
    ) -> list[StockRecord]:
        """Search reusable QA-approved assets via FTS5, prioritizing best match."""
        fts_expr = _build_fts_query(query)
        if not fts_expr:
            return []

        clauses = [
            "a.visual_ok = 1",
            "a.width >= ?",
            "a.height >= ?",
            # Exclude legacy local-path rows that lack verifiable HTTP license URLs.
            "a.source_url LIKE 'http%'",
        ]
        params: list[object] = [fts_expr, min_width, min_height]

        if aspect is not None:
            clauses.append("a.aspect = ?")
            params.append(aspect)
        if category is not None:
            clauses.append("a.category = ?")
            params.append(validate_category(category))
        if exclude_ids:
            placeholders = ", ".join("?" for _ in exclude_ids)
            clauses.append(f"a.id NOT IN ({placeholders})")
            params.extend(sorted(exclude_ids))
        if cooldown_days is not None and cooldown_days > 0:
            cutoff = (
                datetime.now(timezone.utc) - timedelta(days=cooldown_days)
            ).isoformat()
            clauses.append("(a.last_used_at IS NULL OR a.last_used_at < ?)")
            params.append(cutoff)

        params.append(limit)
        sql = f"""
            SELECT a.*
            FROM stock_assets_fts f
            JOIN stock_assets a ON a.id = f.rowid
            WHERE stock_assets_fts MATCH ?
              AND {" AND ".join(clauses)}
            -- bm25() returns smaller (more negative) scores for stronger FTS5 hits.
            ORDER BY bm25(stock_assets_fts) ASC,
                     a.use_count ASC,
                     COALESCE(a.last_used_at, '') ASC
            LIMIT ?
        """
        rows = self._conn.execute(sql, params).fetchall()
        return [_row_to_record(row) for row in rows]

    def update_description(self, asset_id: int, description: str) -> None:
        """Store or refine the human-readable description of what an image shows."""
        cleaned = " ".join(description.split()).strip()
        if not cleaned:
            return
        self._conn.execute(
            "UPDATE stock_assets SET description = ? WHERE id = ?",
            (cleaned, asset_id),
        )
        self._conn.commit()

    def has_provider_asset(self, provider: str, provider_asset_id: str) -> bool:
        """Check whether ``(provider, provider_asset_id)`` is already indexed."""
        row = self._conn.execute(
            "SELECT 1 FROM stock_assets WHERE provider = ? AND provider_asset_id = ?",
            (provider, str(provider_asset_id)),
        ).fetchone()
        return row is not None

    def get_by_id(self, asset_id: int) -> Optional[StockRecord]:
        """Fetch an indexed asset by its SQLite primary key if present."""
        row = self._conn.execute(
            "SELECT * FROM stock_assets WHERE id = ?",
            (int(asset_id),),
        ).fetchone()
        return _row_to_record(row) if row is not None else None

    def get_by_provider_asset(
        self, provider: str, provider_asset_id: str
    ) -> Optional[StockRecord]:
        """Fetch an indexed asset by ``(provider, provider_asset_id)`` if present."""
        row = self._conn.execute(
            "SELECT * FROM stock_assets WHERE provider = ? AND provider_asset_id = ?",
            (provider, str(provider_asset_id)),
        ).fetchone()
        return _row_to_record(row) if row is not None else None

    def mark_used(self, asset_id: int) -> None:
        """Increment usage counter and timestamp when an asset is placed in a video."""
        self._conn.execute(
            """
            UPDATE stock_assets
            SET use_count = use_count + 1, last_used_at = ?
            WHERE id = ?
            """,
            (_utc_now_iso(), asset_id),
        )
        self._conn.commit()

    def mark_rejected(self, asset_id: int, reason: str) -> None:
        """Flag an asset as unusable (e.g. cartoon, mockup, or watermark)."""
        self._conn.execute(
            """
            UPDATE stock_assets
            SET visual_ok = 0, reject_reason = ?
            WHERE id = ?
            """,
            (reason.strip() or "rejected", asset_id),
        )
        self._conn.commit()

    def stats(self) -> dict[str, int]:
        """Return total, usable, and rejected asset counts."""
        row = self._conn.execute("""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN visual_ok = 1 THEN 1 ELSE 0 END) AS usable,
                SUM(CASE WHEN visual_ok = 0 THEN 1 ELSE 0 END) AS rejected
            FROM stock_assets
            """).fetchone()
        assert row is not None
        return {
            "total": int(row["total"] or 0),
            "usable": int(row["usable"] or 0),
            "rejected": int(row["rejected"] or 0),
        }
