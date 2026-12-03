"""Strict, owner-controlled selection of exactly three verified upstream items."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from live_profile import OWNER

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "data/featured-contributions.json"
URL = re.compile(
    r"https://github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9_.-]{1,100})"
    r"/(pull|issues)/([1-9][0-9]{0,8})(?:#issuecomment-([1-9][0-9]{0,18}))?"
)
COPY = re.compile(r"[A-Za-z0-9 .,'()/+_&-]+")
# Preserve existing public card URLs. New sources use a repository-specific
# suffix so an unrelated PR with the same number cannot replace an archive.
LEGACY = {
    ("egonex-ai/understand-anything", "pull", 794): "contribution-794",
    ("owasp/cheatsheetseries", "pull", 3070): "contribution-3070",
    ("php/doc-en", "pull", 5930): "contribution-5930",
    ("owasp/cheatsheetseries", "issue", 2792): "contribution-2792",
}


@dataclass(frozen=True)
class Contribution:
    repository: str
    kind: str
    number: int
    comment_id: int | None
    title: str
    description: str

    @property
    def url(self):
        route = "pull" if self.kind == "pull" else "issues"
        fragment = f"#issuecomment-{self.comment_id}" if self.comment_id else ""
        return f"https://github.com/{self.repository}/{route}/{self.number}{fragment}"

    @property
    def card_name(self):
        key = (self.repository.casefold(), self.kind, self.number)
        if key in LEGACY and (self.comment_id is None or self.comment_id == 6633108162):
            return LEGACY[key]
        digest = hashlib.sha256(
            f"{self.repository.casefold()}/{self.kind}/{self.number}/{self.comment_id}".encode("ascii")
        ).hexdigest()[:24]
        return f"contribution-{self.number}-{digest}"


def _copy(value, limit):
    if (not isinstance(value, str) or not 1 <= len(value) <= limit
            or value != " ".join(value.split()) or not COPY.fullmatch(value)
            or "url(" in value.lower()):
        raise ValueError("Invalid featured contribution display text")
    return value


def parse(data):
    if (not isinstance(data, dict) or set(data) != {"schema", "contributions"}
            or type(data["schema"]) is not int or data["schema"] != 1
            or not isinstance(data["contributions"], list) or len(data["contributions"]) != 3):
        raise ValueError("Choose exactly three featured contributions")
    result = []
    seen = set()
    for entry in data["contributions"]:
        if not isinstance(entry, dict) or set(entry) != {"url", "title", "description"}:
            raise ValueError("Unexpected featured contribution fields")
        match = URL.fullmatch(entry["url"]) if isinstance(entry["url"], str) else None
        if not match:
            raise ValueError("Use a canonical HTTPS GitHub PR, issue or issue-comment URL")
        owner, name, route, number, comment = match.groups()
        if (owner.casefold() == OWNER.casefold() or name in {".", ".."}
                or (route == "pull" and comment is not None)):
            raise ValueError("Only external public upstream contributions are eligible")
        record = Contribution(f"{owner}/{name}", "pull" if route == "pull" else "issue",
                              int(number), int(comment) if comment else None,
                              _copy(entry["title"], 80), _copy(entry["description"], 140))
        key = (record.repository.casefold(), record.number)
        if key in seen:
            raise ValueError("Duplicate upstream contribution")
        seen.add(key)
        result.append(record)
    if len({item.card_name for item in result}) != len(result):
        raise ValueError("Conflicting featured artwork names")
    return tuple(result)


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("Duplicate JSON property")
        value[key] = item
    return value


def load(path=CONFIG):
    raw = path.read_bytes()
    if len(raw) > 16_384:
        raise ValueError("Featured contribution configuration exceeds size limit")
    return parse(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique))
