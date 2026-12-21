"""Selection schema, upstream verification and artifact regression tests."""
from __future__ import annotations

import copy
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import dashboard_data as data
import featured_contributions as featured
import prepare_featured_contributions as prepare
import render_svg_cards as render


def selection():
    return {"schema": 1, "contributions": [
        {"url": "https://github.com/example/project/pull/42",
         "title": "Example / Project", "description": "A verified change."},
        {"url": "https://github.com/another/project/issues/42",
         "title": "Another / Project", "description": "A verified issue."},
        {"url": "https://github.com/third/project/issues/12#issuecomment-123",
         "title": "Third / Project", "description": "A verified comment."},
    ]}


class FeaturedSelectionTests(unittest.TestCase):
    def test_order_and_distinct_card_paths(self):
        sample = selection()
        records = featured.parse(sample)
        self.assertEqual([r.url for r in records], [x["url"] for x in sample["contributions"]])
        self.assertEqual(len({r.card_name for r in records}), 3)
        self.assertNotEqual(records[0].card_name, records[1].card_name)
        with patch.object(render, "CONTRIBUTIONS", records):
            markup = render.profile_markup(live_technology=True)
            self.assertEqual(sorted((r.url for r in records), key=markup.index), [r.url for r in records])
            for i, record in enumerate(records):
                self.assertIn(record.card_name + ".svg", markup)
                for compact in (False, True):
                    card = render.collaboration(i, "Open", compact=compact)
                    render.verify_svg(card.svg(False), record.card_name, False)

    def test_reject_untrusted_urls_and_copy(self):
        for url in ("http://github.com/example/project/pull/42",
                    "https://github.com.evil.test/example/project/pull/42",
                    "https://github.com/user:pass@example/project/pull/42",
                    "https://github.com/example/../pull/42",
                    "https://github.com/example/project/pull/42?x=1",
                    "https://github.com/example/project/pull/42#issuecomment-123",
                    f"https://github.com/{data.OWNER}/project/pull/42",
                    "https://github.com/example/project/pull/0"):
            sample = selection()
            sample["contributions"][0]["url"] = url
            with self.subTest(url=url), self.assertRaises(ValueError):
                featured.parse(sample)
        for title in ("<script>", "javascript:alert(1)", "url(foo)", "A\nB", "A\u202eB", "x" * 81):
            sample = selection()
            sample["contributions"][0]["title"] = title
            with self.subTest(title=title), self.assertRaises(ValueError):
                featured.parse(sample)

    def test_reject_schema_duplicates_and_wrong_count(self):
        for mutate in (lambda s: s.update(schema=True), lambda s: s.update(extra=1),
                       lambda s: s["contributions"].pop(),
                       lambda s: s["contributions"][0].update(status="Merged"),
                       lambda s: s["contributions"][1].update(url=s["contributions"][0]["url"])):
            sample = selection()
            mutate(sample)
            with self.assertRaises(ValueError):
                featured.parse(sample)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text('{"schema":1,"schema":1,"contributions":[]}', encoding="utf-8")
            with self.assertRaises(ValueError):
                featured.load(path)

    def test_verified_issue_and_comment_authorship(self):
        _, issue, comment = featured.parse(selection())
        repo = {"private": False, "visibility": "public"}
        item = {"number": issue.number, "user": {"login": data.OWNER}, "state": "open"}
        message = {"id": comment.comment_id, "user": {"login": data.OWNER},
                   "issue_url": f"{data.API}/repos/{comment.repository}/issues/{comment.number}"}

        def fetch(url):
            if "/issues/comments/" in url:
                return message
            if "/issues/" in url:
                return item
            return dict(repo, full_name=url.split("/repos/", 1)[1])

        self.assertEqual(data.contribution_status(fetch, issue), "Open")
        item.update(number=comment.number, state="closed", user={"login": "maintainer"})
        self.assertEqual(data.contribution_status(fetch, comment), "Closed")
        item.update(number=issue.number)
        with self.assertRaises(ValueError):
            data.contribution_status(fetch, issue)
        item.update(number=comment.number)
        message["user"]["login"] = "someone-else"
        with self.assertRaises(ValueError):
            data.contribution_status(fetch, comment)
        repo["private"] = True
        with self.assertRaises(ValueError):
            data.contribution_status(fetch, issue)

    def test_prepare_regenerates_selected_links_and_cards_without_deleting_archives(self):
        records = featured.parse(selection())
        snapshot = copy.deepcopy(data.read_json(ROOT / "data/dashboard-public.json"))
        snapshot["fetched_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        snapshot["contributions"] = {r.url: "Open" for r in records}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data").mkdir()
            (root / "cards").mkdir()
            (root / "data/dashboard-contributions.json").write_bytes(
                (ROOT / "data/dashboard-contributions.json").read_bytes())
            archived = root / "cards/contribution-2792.svg"
            archived.write_text("historical artwork", encoding="utf-8")
            with patch.object(data, "CONTRIBUTIONS", records), \
                    patch.object(render, "CONTRIBUTIONS", records), \
                    patch.object(prepare, "collect", return_value=snapshot):
                prepare.prepare(None, root)
                render.verify_readme(root / "README.md")
                for record in records:
                    for suffix in ("", "-mobile"):
                        path = root / "cards" / (record.card_name + suffix + ".svg")
                        render.verify_svg(path.read_text(encoding="utf-8"), path.stem, False)
            self.assertEqual(archived.read_text(encoding="utf-8"), "historical artwork")


if __name__ == "__main__":
    unittest.main()
