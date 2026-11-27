"""Configuration: load topics from topics.yaml and LLM settings from .env.

No secrets ever live in this file. Anything sensitive comes from the
environment (via python-dotenv reading a local .env, which is git-ignored).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

try:
    import yaml  # type: ignore
except ImportError:  # yaml is optional; topics.yaml is parsed by a tiny
    yaml = None  # fallback below if PyYAML is not installed.


@dataclass
class Topic:
    """One watched research topic."""

    name: str
    query: str
    rss_feeds: list[str] = field(default_factory=list)


@dataclass
class LlmConfig:
    base_url: str = ""
    api_key: str = ""
    model: str = ""


@dataclass
class Settings:
    topics: list[Topic] = field(default_factory=list)
    llm: LlmConfig = field(default_factory=LlmConfig)
    data_dir: Path = Path("data")
    max_papers: int = 3
    timeout_seconds: float = 30.0


def _parse_topics_yaml(text: str) -> list[Topic]:
    """Parse topics.yaml without depending on PyYAML.

    The file format is deliberately simple (see topics.yaml). If PyYAML is
    available we use it; otherwise a small hand-rolled parser handles the
    known shape: a list of mappings with keys name / query / rss_feeds.
    """
    if yaml is not None:
        raw = yaml.safe_load(text) or {}
        topics = []
        for item in raw.get("topics", []):
            topics.append(
                Topic(
                    name=str(item["name"]),
                    query=str(item["query"]),
                    rss_feeds=[str(u) for u in item.get("rss_feeds", [])],
                )
            )
        return topics

    topics: list[Topic] = []
    current: dict[str, object] = {}
    in_feeds = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- name:"):
            if current:
                topics.append(_topic_from_dict(current))
            current = {"name": stripped.split(":", 1)[1].strip().strip('"\'')}
            in_feeds = False
        elif stripped.startswith("query:") and current is not None:
            current["query"] = stripped.split(":", 1)[1].strip().strip('"\'')
            in_feeds = False
        elif stripped.startswith("rss_feeds:"):
            current["rss_feeds"] = []
            in_feeds = True
        elif stripped.startswith("- ") and in_feeds and current is not None:
            feeds = current.setdefault("rss_feeds", [])
            assert isinstance(feeds, list)
            feeds.append(stripped[2:].strip().strip('"\''))
    if current:
        topics.append(_topic_from_dict(current))
    return topics


def _topic_from_dict(d: dict[str, object]) -> Topic:
    feeds = d.get("rss_feeds", [])
    return Topic(
        name=str(d["name"]),
        query=str(d.get("query", d["name"])),
        rss_feeds=[str(u) for u in feeds if isinstance(feeds, list)],
    )


def load_settings(root: Path | None = None) -> Settings:
    """Load settings from <root>/topics.yaml and <root>/.env."""
    root = root or Path.cwd()
    load_dotenv(root / ".env", override=False)

    settings = Settings()
    settings.data_dir = root / "data"

    topics_path = root / "topics.yaml"
    if topics_path.exists():
        settings.topics = _parse_topics_yaml(topics_path.read_text(encoding="utf-8"))

    settings.llm = LlmConfig(
        base_url=os.environ.get("VERITY_LLM_BASE_URL", ""),
        api_key=os.environ.get("VERITY_LLM_API_KEY", ""),
        model=os.environ.get("VERITY_LLM_MODEL", ""),
    )
    return settings
