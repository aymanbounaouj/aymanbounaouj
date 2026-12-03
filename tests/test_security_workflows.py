"""Security regression tests for GitHub workflow supply-chain controls."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


class WorkflowSecurityTests(unittest.TestCase):
    def test_featured_preparer_uses_yaml_safe_install_command_and_ci_parser(self):
        workflow = (WORKFLOWS / "prepare-featured-contributions.yml").read_text(encoding="utf-8")
        self.assertIn("        run: >-\n          python3 -m pip install", workflow)
        self.assertNotRegex(workflow, r"(?m)^\s*run: [^\n]*--only-binary=:all:")
        ci = (WORKFLOWS / "security-ci.yml").read_text(encoding="utf-8")
        self.assertIn("Psych.parse_stream(File.read(path), filename: path)", ci)
        self.assertIn(".github/workflows/*.yml", ci)

    def test_all_external_actions_use_immutable_commit_shas(self):
        found = 0
        for path in sorted(WORKFLOWS.glob("*.yml")):
            content = path.read_text(encoding="utf-8")
            for match in re.finditer(r"(?m)^\s*-?\s*uses:\s*([^\s#]+)", content):
                action = match.group(1)
                if action.startswith("./"):
                    continue
                found += 1
                self.assertRegex(
                    action,
                    r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*@[a-fA-F0-9]{40}$",
                    f"{path.name}: action reference must use a full immutable commit SHA: {action}",
                )
        self.assertGreaterEqual(found, 5)

    def test_codeql_is_least_privilege_without_stored_checkout_token(self):
        content = (WORKFLOWS / "codeql.yml").read_text(encoding="utf-8")
        self.assertIn("persist-credentials: false", content)
        self.assertIn("timeout-minutes: 20", content)
        self.assertIn("security-events: write", content)
        self.assertIn("contents: read", content)
        self.assertNotIn("      packages: read", content)
        self.assertNotIn("      actions: read", content)

    def test_dependabot_reviews_pinned_actions_and_python_requirements(self):
        config = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertIn('package-ecosystem: "github-actions"', config)
        self.assertIn('package-ecosystem: "pip"', config)
        self.assertIn('interval: "weekly"', config)
        self.assertEqual(config.count("open-pull-requests-limit: 5"), 2)
        requirements = (ROOT / "requirements-ci.txt").read_text(encoding="utf-8")
        # Pin an exact, reviewable version, but permit Dependabot security upgrades.
        specs = [
            line.strip() for line in requirements.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        self.assertEqual(len(specs), 1, "Renderer requirements must be explicit and minimal")
        self.assertRegex(
            specs[0],
            r"^CairoSVG==[0-9]+\.[0-9]+\.[0-9]+(?:\.post[0-9]+)?$",
            "CairoSVG must use a pinned version, not a floating or remote dependency",
        )
        workflow = (WORKFLOWS / "profile-refresh.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count("pip install --disable-pip-version-check -r requirements-ci.txt"), 3)
        self.assertNotIn("pip install --disable-pip-version-check 'CairoSVG==", workflow)

    def test_codeql_has_manual_review_branch_scan(self):
        content = (WORKFLOWS / "codeql.yml").read_text(encoding="utf-8")
        self.assertIn("  workflow_dispatch:", content)
        self.assertIn("language: python", content)
        self.assertIn("language: actions", content)
        self.assertIn("security-events: write", content)
        self.assertIn("contents: read", content)
        self.assertNotIn("pull_request_target:", content)

    def test_live_publisher_masks_derived_authorization_before_push(self):
        content = (WORKFLOWS / "profile-live.yml").read_text(encoding="utf-8")
        derived = content.index('basic="$(printf')
        mask = content.index('echo "::add-mask::$basic"')
        push = content.index('push origin HEAD:refs/heads/profile-live')
        self.assertLess(derived, mask)
        self.assertLess(mask, push)
        self.assertNotIn("set -x", content)

    def test_featured_selection_preparer_has_owner_and_review_branch_gates(self):
        workflow = (WORKFLOWS / "prepare-featured-contributions.yml").read_text(encoding="utf-8")
        self.assertIn("github.ref == 'refs/heads/main'", workflow)
        self.assertIn("github.actor == 'aymanbounaouj'", workflow)
        self.assertIn("github.triggering_actor == 'aymanbounaouj'", workflow)
        self.assertIn('git merge-base --is-ancestor "$GITHUB_SHA" "$head"', workflow)
        self.assertIn('git diff --name-only --no-renames "$GITHUB_SHA" "$head"', workflow)
        self.assertIn('= "data/featured-contributions.json"', workflow)
        self.assertIn('= "100644"', workflow)
        self.assertLess(workflow.index('git diff --name-only'), workflow.index('git switch --detach'))
        self.assertIn('push origin "HEAD:refs/heads/$REVIEW_BRANCH"', workflow)
        self.assertIn('echo "::add-mask::$basic"', workflow)
        self.assertIn('gh workflow run security-ci.yml', workflow)
        self.assertIn('gh workflow run codeql.yml', workflow)
        self.assertNotIn("PRIVATE_LANGUAGE_TOKEN", workflow)
        self.assertNotIn("pull_request_target:", workflow)
        self.assertNotIn("pull-requests: write", workflow)
        self.assertNotIn("git push --force", workflow)
        self.assertNotIn("gh pr merge", workflow)

    def test_publication_never_pushes_main_directly(self):
        content = (WORKFLOWS / "profile-refresh.yml").read_text(encoding="utf-8")
        self.assertIn('git push -u origin "${review_branch}"', content)
        self.assertIn("gh pr create --base main", content)
        self.assertNotIn("git push origin HEAD:main", content)
        self.assertIn("codeql.yml on that same branch", content)


if __name__ == "__main__":
    unittest.main()
