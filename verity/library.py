"""Library: SQLite store + Markdown notes, deduped by content hash.

Storage layout (under data/):
  data/verity.db        — papers, summaries, quote checks
  data/notes/<id>.md    — one Markdown note per filed paper
  data/traces/<run>.jsonl — audit traces
  data/briefs/<date>.md  — generated briefs

Dedupe: a paper whose content_hash is already in the DB is skipped and
reported as a duplicate, not re-filed.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .sources import Paper
from .verify import QuoteCheck

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    authors TEXT NOT NULL,
    abstract TEXT NOT NULL,
    url TEXT NOT NULL,
    published TEXT NOT NULL,
    origin TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    summary TEXT NOT NULL,
    provider TEXT NOT NULL,
    verified_quotes INTEGER NOT NULL DEFAULT 0,
    failed_quotes INTEGER NOT NULL DEFAULT 0,
    filed_at TEXT NOT NULL
);
"""


@dataclass
class FiledPaper:
    paper: Paper
    summary_text: str
    checks: list[QuoteCheck]
    is_new: bool
    note_path: Path | None = None


class Library:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "notes").mkdir(parents=True, exist_ok=True)
        (self.data_dir / "briefs").mkdir(parents=True, exist_ok=True)
        (self.data_dir / "traces").mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "verity.db"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def file_paper(self, paper: Paper, summary_text: str, checks: list[QuoteCheck],
                   filed_at: str, provider: str = "mock") -> FiledPaper:
        """File a paper. Returns is_new=False when it was already present."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM papers WHERE content_hash = ?", (paper.content_hash,)
            ).fetchone()
            if row is not None:
                return FiledPaper(paper=paper, summary_text=summary_text, checks=checks, is_new=False)
            verified = sum(1 for c in checks if c.status == "verified")
            failed = sum(1 for c in checks if c.status == "failed")
            conn.execute(
                """INSERT INTO papers
                   (source_id, title, authors, abstract, url, published, origin,
                    content_hash, summary, provider, verified_quotes, failed_quotes, filed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    paper.source_id,
                    paper.title,
                    ", ".join(paper.authors),
                    paper.abstract,
                    paper.url,
                    paper.published,
                    paper.origin,
                    paper.content_hash,
                    summary_text,
                    "mock" if provider == "mock" else provider,
                    verified,
                    failed,
                    filed_at,
                ),
            )
        note_path = self._write_note(paper, summary_text, checks, filed_at)
        return FiledPaper(paper=paper, summary_text=summary_text, checks=checks, is_new=True, note_path=note_path)

    def _write_note(self, paper: Paper, summary_text: str, checks: list[QuoteCheck], filed_at: str) -> Path:
        safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in paper.source_id)
        note_path = self.data_dir / "notes" / f"{safe_id}.md"
        lines = [
            f"# {paper.title}",
            "",
            f"- **Source:** {paper.source_id} ({paper.origin})",
            f"- **URL:** {paper.url}",
            f"- **Authors:** {', '.join(paper.authors) or 'unknown'}",
            f"- **Published:** {paper.published or 'unknown'}",
            f"- **Filed:** {filed_at}",
            "",
            "## Summary",
            "",
            summary_text,
            "",
            "## Quotes",
            "",
        ]
        for check in checks:
            mark = "✅ verified" if check.status == "verified" else "❌ FAILED"
            lines.append(f"- [{mark}] “{check.quote}”")
        if not checks:
            lines.append("- (no quotes)")
        note_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return note_path

    def count(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM papers").fetchone()
            return int(row["n"])
