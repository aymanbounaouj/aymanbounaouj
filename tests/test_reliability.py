"""R1: deterministic identity, transport, partial publication and recovery tests."""
from __future__ import annotations

import copy
import datetime as dt
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.request import Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import dashboard_data as data
import dashboard_technology as tech
import featured_contributions as featured
import github_http as http
import live_refresh as refresh
import live_portfolio as portfolio
from repository_identity import public_identity
from live_profile import API, OWNER


def http_error(code, headers=None):
    return HTTPError(API + "/fixture", code, "fixture", headers or {}, io.BytesIO())


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.record = featured.Contribution("OldOrg/Project", "pull", 794, None,
                                            "Project", "Verified PR.", 1182081931)
        self.current = {"id": 1182081931, "full_name": "NewOrg/Project",
                        "private": False, "visibility": "public"}
        self.alias = dict(self.current)
        self.pr = {"number": 794, "user": {"login": OWNER}, "state": "open",
                   "merged": False, "merged_at": None, "draft": False,
                   "base": {"repo": dict(self.current)}}

    def fetch(self, url):
        if url == f"{API}/repositories/{self.current['id']}":
            return self.current
        if url == f"{API}/repos/OldOrg/Project":
            return self.alias
        if url == f"{API}/repos/NewOrg/Project/pulls/794":
            return self.pr
        raise AssertionError("Unexpected API request")

    def test_transfer_with_same_repository_id_preserves_card_name(self):
        self.assertEqual(data.contribution_status(self.fetch, self.record), "Open")
        moved = featured.Contribution("NewOrg/Project", "pull", 794, None, "Project", "Verified PR.", 1182081931)
        self.assertEqual(self.record.card_name, moved.card_name)
        self.assertEqual(moved.card_name, "contribution-794")

    def test_reused_slug_is_rejected_or_reported_unavailable(self):
        self.alias["id"] = 777
        with self.assertRaises(ValueError):
            data.contribution_status(self.fetch, self.record)
        with patch.object(data, "CONTRIBUTIONS", (self.record,)):
            self.assertEqual(data.verified_statuses(self.fetch, allow_unavailable=True),
                             {self.record.url: "Unavailable"})
            with self.assertRaises(ValueError):
                data.verified_statuses(self.fetch)

    def test_private_repository_rejected_and_wrong_pr_base_rejected(self):
        self.current["private"] = True
        with self.assertRaises(ValueError):
            data.contribution_status(self.fetch, self.record)
        self.current["private"] = False
        self.pr["base"]["repo"]["id"] = 42
        with self.assertRaises(ValueError):
            data.contribution_status(self.fetch, self.record)
        self.pr["base"]["repo"]["id"] = self.record.repository_id
        self.pr["user"]["login"] = "someone-else"
        with self.assertRaises(ValueError):
            data.contribution_status(self.fetch, self.record)

    def test_unpinned_transfer_fails_closed(self):
        with self.assertRaises(ValueError):
            public_identity(self.fetch, "OldOrg/Project", external=True)

    def test_invalid_and_duplicate_repository_pins_rejected(self):
        config = json.loads((ROOT / "data/featured-contributions.json").read_text())
        for value in (False, 0, -1, "123", 2**63):
            broken = copy.deepcopy(config)
            broken["contributions"][0]["repository_id"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                featured.parse(broken)
        broken = copy.deepcopy(config)
        broken["contributions"][1]["url"] = "https://github.com/other/repo/pull/794"
        broken["contributions"][1]["repository_id"] = broken["contributions"][0]["repository_id"]
        with self.assertRaises(ValueError):
            featured.parse(broken)

    def test_technology_evidence_tracks_same_numeric_upstream_after_transfer(self):
        from test_dashboard_technology import GitHub, REF, evidence_file
        api = GitHub()
        canonical = "NewOrg/Understand-Anything"
        identity = {"id": tech.EXTERNAL_REPOSITORY_ID, "full_name": canonical,
                    "visibility": "public", "private": False}
        api.responses[f"{API}/repositories/{tech.EXTERNAL_REPOSITORY_ID}"] = identity
        api.responses[f"{API}/repos/{tech.EXTERNAL_REPOSITORY}"] = identity
        url = f"{API}/repos/{canonical}"
        api.responses[f"{url}/pulls/{tech.EXTERNAL_PULL}"] = {
            "number": tech.EXTERNAL_PULL, "user": {"login": OWNER}, "base": {"repo": identity}}
        api.responses[f"{url}/commits?per_page=1"] = [{"sha": REF}]
        path = tech.EXTERNAL_FILES[-1]
        api.responses[f"{url}/contents/{path}?ref={REF}"] = evidence_file(path, '{"dependencies":{"react":"19"}}')
        snapshot = tech.collect(api)
        proof = snapshot["evidence"]["React"][0]
        self.assertEqual((proof["repository"], proof["repository_id"]), (canonical, tech.EXTERNAL_REPOSITORY_ID))
        technology_invalid = copy.deepcopy(snapshot)
        technology_invalid["evidence"]["React"][0]["repository_id"] = 123
        with self.assertRaises(ValueError):
            tech.validate(technology_invalid)


class TransportTests(unittest.TestCase):
    def test_retries_transient_status_then_returns_verified_payload(self):
        answer = io.BytesIO(b'{"verified":true}')
        opener = Mock(side_effect=[http_error(503), http_error(429, {"Retry-After": "3"}), answer])
        sleep = Mock()
        self.assertEqual(http.read_json(Request(API + "/fixture"), opener, sleep=sleep), {"verified": True})
        self.assertEqual(opener.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 3])

    def test_permanent_errors_and_long_rate_limits_do_not_retry(self):
        for err in (http_error(404), http_error(401), http_error(403),
                    http_error(429, {"Retry-After": "120"})):
            opener, sleep = Mock(side_effect=err), Mock()
            with self.subTest(code=err.code), self.assertRaises(HTTPError):
                http.read_json(Request(API + "/fixture"), opener, sleep=sleep)
            self.assertEqual(opener.call_count, 1)
            sleep.assert_not_called()

    def test_retry_is_bounded_on_network_errors(self):
        opener, sleep = Mock(side_effect=URLError("fixture")), Mock()
        with self.assertRaises(URLError):
            http.read_json(Request(API + "/fixture"), opener, sleep=sleep)
        self.assertEqual(opener.call_count, http.ATTEMPTS)
        self.assertEqual(sleep.call_count, http.ATTEMPTS - 1)

    def test_no_cross_origin_api_or_redirect(self):
        opener = Mock()
        for bad in ("http://api.github.com/repos/x", "https://api.github.com.evil.invalid/repos/x",
                    "https://api.github.com@evil.invalid/repos/x"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                http.read_json(Request(bad), opener)
        opener.assert_not_called()
        with self.assertRaises(ValueError):
            http.GitHubRedirect().redirect_request(Request(API + "/old"), None, 301, "", {},
                                                    "https://evil.invalid/new")
        redirect = http.GitHubRedirect().redirect_request(Request(API + "/old"), None, 301, "", {},
                                                          API + "/repositories/123")
        self.assertEqual(redirect.full_url, API + "/repositories/123")


class IndependentRefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.stage = self.root / "stage"
        self.stage.mkdir()
        self.target = self.root / "target"
        self.now = refresh.utcnow()
        self.stamp = self.now.isoformat(timespec="seconds")
        from test_svg_dashboard import calendar_fixture
        self.calendar, _ = calendar_fixture(self.now.date())
        self.calendar["fetched_at_utc"] = self.stamp
        self.public = data.read_json(ROOT / "data/dashboard-public.json")
        self.public["fetched_at_utc"] = self.stamp
        self.activity = {"schema": 1, "source": refresh.activity.SOURCE, "owner": OWNER,
                         "generated_at_utc": self.stamp, "public_repository_count": 0,
                         "recent_repositories": [], "recent_events": []}
        self.technology = data.read_json(ROOT / "data/dashboard-technology.json")
        self.portfolio = {"schema": 2, "source": portfolio.SOURCE, "owner": OWNER,
                          "generated_at_utc": self.stamp, "public_original_repository_count": 0,
                          "language_scope": "public-only", "language_bytes": [["Python", 100]],
                          "other_repositories": [], "verified_frameworks": [], "verified_collaborations": []}

    def stage_activity(self):
        refresh.build_group(self.stage, "activity", lambda root: refresh.activity.write_snapshot(root / "live", self.activity))

    def stage_calendar(self):
        refresh.build_group(self.stage, "calendar", lambda root: refresh.build_calendar(root, self.calendar))

    def stage_metadata(self):
        def builder(root):
            refresh.write(root, "cards/public.json", data.canonical_json(self.public))
            refresh.render_cards(root, refresh.metadata_art(self.public))
        refresh.build_group(self.stage, "metadata", builder)

    def stage_technology(self):
        refresh.build_group(self.stage, "technology", lambda root: refresh.build_technology(root, self.technology))

    def stage_portfolio(self):
        refresh.build_group(self.stage, "portfolio", lambda root: refresh.build_portfolio(root, self.portfolio))

    def stage_all(self):
        for build in (self.stage_activity, self.stage_calendar, self.stage_metadata,
                      self.stage_technology, self.stage_portfolio):
            build()

    def reset_stage(self):
        import shutil
        shutil.rmtree(self.stage)
        self.stage.mkdir()

    def assemble(self):
        return refresh.assemble(self.stage, self.target, now=self.now)

    def test_healthy_initial_publication_and_idempotent_same_day_run(self):
        self.stage_all()
        changed, health = self.assemble()
        self.assertEqual(changed, {refresh.HEALTH, *(name for family in refresh.FAMILIES for name in refresh.files_for(family))})
        self.assertTrue(all(row["state"] == "verified" for row in health["families"].values()))
        original = (self.target / "cards/public.json").read_bytes()
        self.reset_stage()
        self.stage_all()
        unchanged, _ = self.assemble()
        self.assertEqual(unchanged, set())
        self.assertEqual(original, (self.target / "cards/public.json").read_bytes())

    def test_metadata_failure_does_not_block_calendar_technology_or_activity(self):
        self.stage_all()
        self.assemble()
        old_metadata = (self.target / "cards/public.json").read_bytes()
        archived = self.target / "cards/contribution-2792.svg"
        archived.write_text("historical artwork")
        self.reset_stage()
        self.calendar["days"][-1]["count"] = 2
        self.calendar["total_contributions"] = 2
        self.stage_calendar()
        self.activity["public_repository_count"] = 1
        self.stage_activity()
        self.technology = {"schema": 2, "source": tech.SOURCE, "evidence": {}}
        self.stage_technology()
        self.stage_portfolio()
        (self.stage / "unexpected.txt").write_text("never publish")
        changed, health = self.assemble()
        self.assertIn("cards/calendar.svg", changed)
        self.assertIn("cards/technology.json", changed)
        self.assertIn("live/activity.json", changed)
        self.assertEqual(old_metadata, (self.target / "cards/public.json").read_bytes())
        self.assertEqual(health["families"]["metadata"]["state"], "retained")
        self.assertEqual(health["families"]["metrics"]["state"], "retained")
        self.assertEqual(archived.read_text(), "historical artwork")
        self.assertFalse((self.target / "unexpected.txt").exists())

    def test_stale_metadata_preserves_metrics_but_not_calendar(self):
        self.stage_all()
        self.assemble()
        original = (self.target / "cards/metrics.svg").read_bytes()
        old = dict(self.public, fetched_at_utc=(self.now - dt.timedelta(days=3)).isoformat(timespec="seconds"))
        refresh.write(self.target, "cards/public.json", data.canonical_json(old))
        refresh.render_cards(self.target, refresh.metadata_art(old))
        self.reset_stage()
        self.calendar["days"][-1]["count"] = 2
        self.calendar["total_contributions"] = 2
        self.stage_calendar()
        changed, health = self.assemble()
        self.assertIn("cards/calendar.svg", changed)
        self.assertNotIn("cards/metrics.svg", changed)
        self.assertEqual(original, (self.target / "cards/metrics.svg").read_bytes())
        self.assertEqual(health["families"]["metrics"]["state"], "retained")

    def test_corrupt_candidate_never_replaces_valid_source(self):
        self.stage_all()
        self.assemble()
        original = (self.target / "cards/calendar.svg").read_bytes()
        self.reset_stage()
        self.stage_calendar()
        (self.stage / "calendar/cards/calendar.svg").write_text("tampered")
        changes, health = self.assemble()
        self.assertNotIn("cards/calendar.svg", changes)
        self.assertEqual(health["families"]["calendar"]["state"], "retained")
        self.assertEqual((self.target / "cards/calendar.svg").read_bytes(), original)

    def test_recovery_after_first_failure_promotes_data(self):
        _, first = self.assemble()
        self.assertTrue(all(row["state"] == "unavailable" for row in first["families"].values()))
        self.stage_all()
        _, recovered = self.assemble()
        self.assertTrue(all(row["state"] == "verified" for row in recovered["families"].values()))

    def test_unavailable_upstream_is_explicit_not_reported_as_open(self):
        self.public["contributions"][data.CONTRIBUTIONS[0].url] = "Unavailable"
        self.stage_all()
        _, report = self.assemble()
        self.assertEqual(report["families"]["metadata"]["state"], "degraded")
        self.assertEqual(report["families"]["calendar"]["state"], "verified")
        self.assertEqual(report["families"]["metrics"]["state"], "verified")
        self.assertIn("Unavailable", (self.target / "cards/contribution-794.svg").read_text())

    def test_private_aggregate_failure_cannot_publish_partial_portfolio(self):
        self.portfolio["language_scope"] = "public-only-private-unavailable"
        with self.assertRaises(ValueError):
            self.stage_portfolio()
        self.assertFalse((self.stage / "portfolio").exists())
        self.stage_technology()
        _, report = self.assemble()
        self.assertEqual(report["families"]["technology"]["state"], "verified")
        self.assertEqual(report["families"]["portfolio"]["state"], "unavailable")

    def test_generated_branch_symlink_refused_before_any_write(self):
        self.target.mkdir()
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "public.json").write_text("untouched")
        (self.target / "cards").symlink_to(outside, target_is_directory=True)
        self.stage_all()
        with self.assertRaises(ValueError):
            self.assemble()
        self.assertEqual((outside / "public.json").read_text(), "untouched")
        self.assertFalse((self.target / "live").exists())


if __name__ == "__main__":
    unittest.main()
