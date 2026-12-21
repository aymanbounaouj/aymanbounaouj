# AB profile dashboard

## Preview and verify locally

Use Python 3.11 or later from the profile repository root. The renderer uses the same font subsetting engine as pyftsubset. The lock file pins fontTools and its wheel hashes.

~~~sh
python -m pip install --require-hashes --no-deps --only-binary=:all: -r requirements-dashboard.txt
python scripts/render_svg_cards.py --write-readme
python scripts/render_svg_cards.py --verify
python -m unittest discover -s tests -v
python scripts/validate.py
~~~

Generate a complete offline preview with the checked seed data. Open the HTML file directly in a browser. Its SVG images are embedded and its links open the original public destinations.

~~~sh
STATIC=1 python scripts/render_svg_cards.py --output ../profile-preview/cards --preview ../profile-preview/profile-preview.html
~~~

In PowerShell, set the environment variable for the render and clear it afterward.

~~~powershell
$env:STATIC = '1'
python scripts/render_svg_cards.py --output ../profile-preview/cards --preview ../profile-preview/profile-preview.html
Remove-Item Env:STATIC
~~~

The renderer accepts alternative snapshots via `--calendar`, `--public` and `--technology`. Use `--verify` with the same paths to compare the SVGs against those inputs. Across platforms, verification compares the exact decompressed font tables when zlib encodings differ. The default seeds live in `data/dashboard-contributions.json`, `data/dashboard-public.json` and `data/dashboard-technology.json`.

## Portfolio launch link

The README intentionally displays exactly two hero CTAs: **Profile links** (the verified Beacons link) and **Portfolio** (visibly marked Coming soon and not clickable before launch). There is no placeholder, invented deployment, or redirect for Portfolio.

Once the real portfolio is live, open `scripts/render_svg_cards.py` and set `PORTFOLIO_SITE_URL` to the real `https://...` address, then run `python scripts/render_svg_cards.py --write-readme`, run tests and review the draft before publishing. The Portfolio image is individually wrapped in an HTML anchor only when a URL is configured. An SVG embedded through `<img>` cannot expose separate clickable regions inside the hero banner, so these two standalone cards sit immediately beneath it.

## Refresh and provenance

The **Refresh live public activity** workflow runs hourly on a best-effort basis, after relevant merges, or manually on `main`. Activity, calendar, repository/selected-contribution metadata, technology grids, and portfolio are independently collected, rendered, and verified. Only validated families are published; a transient failure retains the previous validated files without preventing other families from updating. Combined metrics are regenerated only when both their calendar and public-metadata inputs are at most 36 hours old. Unchanged same-day data does not create needless commits. The [refresh health report](https://github.com/aymanbounaouj/aymanbounaouj/blob/profile-live/live/refresh-health.json) (created on the first production run) records per-family states and UTC verification dates. Partial refreshes are reported as failures after safe publication, so GitHub Actions can notify the owner if workflow notifications are enabled.

The live publisher's only automatic push target is `profile-live`. The separate owner-dispatched selection preparer writes only to an existing `selection/` review branch, never to production. The workflow stages changed data files and SVGs under `cards/` alongside the existing `live/` artifacts. A GitHub default token suffices. Manually running the same workflow on a review branch rehearses the API-to-SVG build with read-only contents permission.

The complete calendar is checked for contiguous ISO dates, integer counts, a matching GitHub total and a recent UTC verification timestamp. The streak can end today or yesterday, which accommodates an incomplete day. The heatmap uses the actual date of every square and violet intensity bands for 0, 1–3, 4–7, 8–15 and 16 or more contributions. The fourth metric counts days with at least one contribution. The verified GraphQL calendar may include counts GitHub reports in aggregate.

The merged PR counter uses GitHub REST issue search for public merged pull requests authored by the profile owner. Repository counts come from exact public REST repository records. Upstream labels use confirmed PR merge or state metadata. The three displayed contributions are manually selected and ordered in `data/featured-contributions.json`; their statuses refresh automatically using stable numeric GitHub repository IDs where configured. Transfers and renames are accepted only when identity, public visibility, and contribution authorship match. Deleted, private, or identity-mismatched selections display Unavailable; temporary API failures retain the last verified metadata. Direct README links are static and rely on GitHub redirects until a verified selection update. Earlier selected contribution cards are retained as historical artifacts. The GitHub native graph provides the current activity view. [GitHub contribution fields](https://docs.github.com/en/graphql/reference/users#contributioncalendar) · [Public dashboard snapshots](https://github.com/aymanbounaouj/aymanbounaouj/tree/profile-live/cards)

## Public technical evidence

`scripts/dashboard_technology.py` reuses V5’s paginated public repository inventory and language checks. It discovers new owned repositories automatically and excludes archived, disabled and forked projects. The profile’s own automation is eligible for the dashboard badges. It stays outside the V5 portfolio’s project language ratios. The hourly job collects each repository’s languages and recognized public files once and uses those observations for both dashboard and V5 artifacts.

- Positive GitHub Linguist results provide language evidence. Package manifests and lockfiles provide evidence for recognized dependencies, frameworks, runtimes and package managers. Dockerfiles, Compose files, CI workflows and committed example database settings provide infrastructure evidence. Manifests are read as data at the recorded public commit. [Composer example](https://github.com/aymanbounaouj/morocco2030/blob/main/composer.json) · [Database example](https://github.com/aymanbounaouj/morocco2030/blob/main/.env.example) · [CI example](https://github.com/aymanbounaouj/gestion-vaccination/blob/main/.github/workflows/tests.yml)
- The snapshot distinguishes owned projects from the scoped dashboard dependency evidence for the verified Understand-Anything contribution. It records source references. The optional existing `PRIVATE_LANGUAGE_TOKEN` is used only by the V5 aggregate collector. The dashboard records a language and a private-aggregate marker. V5 continues to publish aggregate language totals. Private repository names, paths, manifests and credentials stay out of both outputs. [Understand-Anything contribution](https://github.com/KnowifyLab/Understand-Anything/pull/794)

New snapshots keep the approved ordering and append additional verified entries in alphabetical order. Each grid adds rows as needed, with six desktop stack columns and seven desktop tools columns. Labels can wrap within a badge and a generic code icon covers languages with no verified mark. A badge represents repository evidence. Successful scans remove entries whose last proof disappeared, and a successful empty scan shows an empty state. An incomplete or failed scan reuses the last validated snapshot or the checked-in seed. Version 1 snapshots reproduce their published artwork during migration and fallback.

The workflow renders both sizes of both grids from `cards/technology.json`. The release README uses the live calendar and both technology grids, in both sizes, from `profile-live/cards/`. The calendar is published independently; combined metrics use a recent verified calendar and public-metadata snapshot and otherwise retain their prior verified artwork. The release switch retains its historical CLI name: `python scripts/render_svg_cards.py --write-readme --live-technology`. Subsequent regeneration preserves that source selection. The checked-in SVGs and JSON remain reproducible offline seeds, not the published live sources.

Before release, verify the family snapshots, corresponding artwork, and refresh-health report; the source branch must pass the integrity and security checks. Read-only API requests retry bounded transient failures, respect short rate-limit delays, and prohibit cross-origin redirects. Integrity and security checks also run weekly. The publisher remains restricted to `main` and only writes the data branch. The pre-merge workflow on a draft branch is read-only; after an approved merge, confirm the first successful publisher run on `main` and the resulting data-branch commit. Never enable writes from draft branches.

After the username migration merges, the first successful refresh publishes `cards/building-aymanbounaouj.svg` on `profile-live`. Check the new raw SVG URL after that run. The published file under the former name stays on the branch for historical access.

The featured descriptions and engineering evidence come from the project READMEs. Recently Updated Projects uses GitHub’s last-push dates for the dashboard repository, the Understand-Anything fork and Gestion Vaccination. More Repositories links to VioletGate and Ayman Calc. Featured and additional repository cards are versioned locally. Contribution metrics and last-push dates use the live workflow. The train studio links to its working Pages demo. The Profile links button opens the public link hub listed on the GitHub profile.

## Artwork and compatibility

- The AB mark reuses the owner-supplied silhouette in `scripts/brand_paths.py`. The profile composition uses the existing violet accents and Poppins typography found in the portfolio source. [Original profile](https://github.com/aymanbounaouj/aymanbounaouj/blob/e5cc7ba352f13c55b4ccb8d11008bce1afbcd0e3/README.md) · [Portfolio stylesheet](https://github.com/aymanbounaouj/portfolio-ayman/blob/0c8cfed539824a3b00005b5d27e5fb4a4a5ce2c8/style1.css)
- Poppins is distributed under the SIL Open Font License 1.1. The vendored upstream TTFs and license are in `assets/dashboard/fonts/`. Each image embeds only the glyphs and weights it uses and has an Arial and Helvetica fallback. [Pinned Poppins source](https://github.com/google/fonts/tree/7dc16b7de42db624b902f2292b68ed9e489e5053/ofl/poppins)
- The hero, section headings and technical grids use grayscale antialiasing in Chromium through a near-opaque text layer. The embedded Poppins subsets include regular, medium, semibold and bold for the text that uses those weights.
- Technology marks reuse licensed icon data. The grid centers each mark using its visible path bounds. The grid variants, including the standalone MySQL dolphin, record their sources in `assets/dashboard/tech-icons.json`. Devicon’s MIT notice is in `assets/dashboard/DEVICON-LICENSE.txt`. [Simple Icons license](https://github.com/simple-icons/simple-icons/blob/develop/LICENSE.md) · [Devicon license](https://github.com/devicons/devicon/blob/54cfe13ac10eaa1ef817a343ab0a9437eb3c2e08/LICENSE)
- The hero’s layered developer system, stadium and diagnostics scenes are original vectors. The train header crops owner-controlled artwork from the train studio. The renderer fingerprints it and embeds it as a JPEG with a vector fallback. [Train artwork source](https://github.com/aymanbounaouj/ab-train-ticket-studio/blob/cf9983538e935262d23c47990f3f71ab4f2b24c7/public/fidelity/reference-hero.png) · [Artwork provenance](https://github.com/aymanbounaouj/ab-train-ticket-studio/blob/cf9983538e935262d23c47990f3f71ab4f2b24c7/docs/PUBLICATION-PROVENANCE.md)

Project, contribution and repository images are linked through their HTML anchors. GitHub controls the page width, navigation and native profile pins. The compact image variants are selected by browser viewport. The desktop image remains the fallback for clients that ignore responsive sources. The SVGs support reduced motion and use local resources. GitHub scheduling and image caching can delay visible updates.

## Optional profile details

The collapsed language distribution is derived from the final validated `live/portfolio.json` on each hourly publication. It uses the same detected byte denominator as the linked table, labels authorized private aggregates, and is not a proficiency rating. The original cards remain unchanged. More projects links to GitHub’s native repository listing sorted by recent updates. More contributions provides live public external PR and issue searches plus the independently verified merged-PR inventory; the search results are authored work, not necessarily merged or accepted. The new language SVG is first created by the production publisher; the linked table is available during migration.

## Owner-selected contributions: edit one JSON file

1. Open [featured-contributions.json](../data/featured-contributions.json) on main and click Edit.
2. Keep schema 1 and exactly three objects in the contributions array. Their order is the display order. Each object has url, title and description, and may carry a verified numeric repository_id. When selecting a different repository, replace its identity as well (or omit the pin until verified); never copy another repository’s ID. Replace the display fields when selecting a new contribution; use short, accurate English display text. Status is verified by GitHub, not supplied by the owner. Canonical public external PR URLs, authored issue URLs and authored issue-comment URLs are supported.
3. Choose **Create a new branch for this commit and start a pull request**, naming it e.g. `selection/update-contributions-20261203`. Do not edit main directly. Keep the PR limited to the JSON file initially.
4. Open Actions → **Prepare featured contributions** → Run workflow, select **main**, enter that review branch name, and run. This owner-only workflow validates that the branch is based on current main and differs only in the JSON configuration, fetches public author/visibility/status evidence, regenerates matching README, public seed and SVGs, and commits them to the review branch. No private token is passed. An initial failing integrity check on a config-only commit is expected until generated files are ready.
5. The separate dispatch job requests Security CI and CodeQL on the prepared branch. Check all four required checks on its exact head and review the diff. If dispatch is unavailable, manually run both workflows on that branch. Do not merge before approval.
6. Squash merge the approved PR normally. The existing publisher regenerates the live cards after merge. Verify the production run and card links; image caches can lag.

If the branch is stale or already contains unrelated changes, preparation fails closed. Create a fresh config-only branch from current main. Existing historical SVGs and branches are not deleted. No new persistent token, automatic merge, or relaxation of branch protection is needed. Card destinations remain direct upstream GitHub links; the generated README therefore must be updated along with selection changes. The owner chooses order; no newest-first selection occurs.

### Exceptional maintenance

Temporary upstream or network outages recover on a subsequent scheduled run. Review persistent degraded health or failed checks; a permanently unavailable contribution, a reassigned old slug, a revoked private aggregate token, disabled Actions, or an upstream policy change may require owner action. Never publish private repository details, bypass branch rules, or blindly merge dependency updates. A successful run is not a guarantee of uninterrupted GitHub scheduling or image-cache freshness.
