"""Stage and validate live data families independently; publish an explicit file allowlist.

Only trusted main code runs this module. Failed families leave their previous
files untouched. Nothing consumes executable code from the generated branch.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import tempfile
from functools import cache
from pathlib import Path
from xml.etree import ElementTree as ET

import dashboard_data as data
import dashboard_technology as technology
import live_contributions as contributions
import live_language_share as language_share
import live_portfolio as portfolio
import live_profile as activity
import render_svg_cards as render
from fetch_contributions import read_data

HEALTH = "live/refresh-health.json"
LIMIT = dt.timedelta(hours=36)
ERRORS = (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, ET.ParseError)
SOURCES = ("activity", "calendar", "metadata", "technology", "portfolio")
FAMILIES = SOURCES + ("metrics",)
STAMP_FILES = {
    "activity": ("live/activity.json", "generated_at_utc"),
    "calendar": ("cards/contributions.json", "fetched_at_utc"),
    "metadata": ("cards/public.json", "fetched_at_utc"),
    "portfolio": ("live/portfolio.json", "generated_at_utc"),
}


def utcnow():
    return dt.datetime.now(dt.timezone.utc)


def card_paths(names):
    return tuple("cards/" + name + ".svg" for name in names)


def files_for(family):
    if family == "activity":
        return ("live/activity.json", "live/activity.svg")
    if family == "calendar":
        return tuple("live/" + name for name in contributions.FILES) + (
            "cards/contributions.json",) + card_paths(("calendar", "calendar-mobile"))
    if family == "metadata":
        selected = tuple(record.card_name + suffix for record in data.CONTRIBUTIONS for suffix in ("", "-mobile"))
        buildings = tuple("building-" + name.lower() for name, _, _ in render.CURRENT)
        return ("cards/public.json",) + card_paths(selected + buildings)
    if family == "technology":
        return ("cards/technology.json",) + card_paths(("technical", "technical-mobile", "tools", "tools-mobile"))
    if family == "portfolio":
        return tuple("live/" + name for name in portfolio.OUTPUT) + ("live/portfolio.md", "live/portfolio-language-share.svg")
    if family == "metrics":
        return card_paths(("metrics", "metrics-mobile"))
    raise ValueError("Unknown refresh family")


def safe_path(root, relative):
    """Reject links/directories masquerading as data in the generated worktree."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Unsafe generated root")
    path = root
    parts = Path(relative).parts
    if not parts or any(p in (".", "..", "/") for p in parts):
        raise ValueError("Unsafe generated path")
    for index, part in enumerate(parts):
        path = path / part
        if path.is_symlink():
            raise ValueError("Symlink in generated data path")
        if path.exists():
            if index < len(parts) - 1 and not path.is_dir():
                raise ValueError("Invalid generated directory")
            if index == len(parts) - 1 and not path.is_file():
                raise ValueError("Invalid generated file")
    return path


def read(root, name):
    return data.read_json(safe_path(root, name))


def write(root, name, text):
    path = safe_path(root, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def calendar_art(snapshot):
    stats = data.activity(snapshot)
    return {"calendar" + suffix: render.contribution_calendar(stats, compact=bool(suffix))
            for suffix in ("", "-mobile")}


def metadata_art(snapshot):
    data.validate(snapshot)
    cards = {"building-" + name.lower(): render.building(label, symbol, snapshot["repositories"][name])
             for name, label, symbol in render.CURRENT}
    for index, record in enumerate(data.CONTRIBUTIONS):
        for suffix in ("", "-mobile"):
            cards[record.card_name + suffix] = render.collaboration(
                index, snapshot["contributions"][record.url], compact=bool(suffix))
    return cards


def metrics_art(calendar, public, *, now=None):
    stats = data.activity(calendar, now=now, fresh=True)
    data.validate(public, now=now, fresh=True)
    return {"metrics" + suffix: render.metrics(stats, public, compact=bool(suffix))
            for suffix in ("", "-mobile")}


def render_cards(root, cards, *, verify=False):
    for name, card in cards.items():
        value = card.svg(False)
        render.verify_svg(value, name, False)
        path = "cards/" + name + ".svg"
        if verify:
            actual = safe_path(root, path).read_text(encoding="utf-8")
            render.verify_svg(actual, name, False)
            if not render.same_svg(actual, value):
                raise ValueError("Generated card differs from verified source")
        else:
            write(root, path, value)


def verify_group(root, family, *, fresh=False, now=None):
    now = now or utcnow()
    for name in files_for(family):
        if not safe_path(root, name).is_file():
            raise ValueError("Missing generated artifact")
    if family == "activity":
        snapshot = activity.verify(root / "live")
    elif family == "calendar":
        snapshot = contributions.verify(root / "live")
        if read(root, "cards/contributions.json") != snapshot:
            raise ValueError("Calendar copies disagree")
        data.activity(snapshot, now=now, fresh=fresh)
        render_cards(root, calendar_art(snapshot), verify=True)
    elif family == "metadata":
        snapshot = read(root, "cards/public.json")
        data.validate(snapshot, now=now, fresh=fresh)
        render_cards(root, metadata_art(snapshot), verify=True)
    elif family == "technology":
        snapshot = technology.validate(read(root, "cards/technology.json"))
        render_cards(root, render.technology_cards(snapshot), verify=True)
    elif family == "portfolio":
        snapshot = portfolio.verify(root / "live")
        actual = safe_path(root, "live/portfolio-language-share.svg").read_text(encoding="utf-8")
        render.verify_svg(actual, language_share.NAME, True)
        if not render.same_svg(actual, language_share.render(snapshot)):
            raise ValueError("Language distribution differs from portfolio evidence")
        if fresh and snapshot.get("language_scope") == "public-only-private-unavailable":
            raise ValueError("Private aggregate unavailable; do not replace verified totals")
    else:
        raise ValueError("Unknown source family")
    if family in STAMP_FILES:
        stamp = data.verified_time(snapshot[STAMP_FILES[family][1]], now)
        if fresh and now - stamp > LIMIT:
            raise ValueError("Generated family is stale")
    return snapshot


def build_group(stage, family, builder):
    """A partial or invalid build can never become a publish candidate."""
    final = stage / family
    if final.exists() or final.is_symlink():
        raise ValueError("Refresh stage must be unique")
    with tempfile.TemporaryDirectory(prefix="build-", dir=stage) as work:
        root = Path(work) / family
        root.mkdir()
        builder(root)
        verify_group(root, family, fresh=True)
        root.rename(final)


def build_activity(root, fetch):
    activity.write_snapshot(root / "live", activity.collect(fetch))


def build_calendar(root, calendar):
    contributions.publish(root / "live", calendar)
    write(root, "cards/contributions.json", data.canonical_json(calendar))
    render_cards(root, calendar_art(calendar))


def build_metadata(root, fetch):
    snapshot = data.collect(fetch, allow_unavailable=True)
    write(root, "cards/public.json", data.canonical_json(snapshot))
    render_cards(root, metadata_art(snapshot))


def build_technology(root, snapshot):
    write(root, "cards/technology.json", data.canonical_json(snapshot))
    render_cards(root, render.technology_cards(snapshot))


def build_portfolio(root, snapshot):
    if snapshot.get("language_scope") == "public-only-private-unavailable":
        raise ValueError("Authorized private aggregate temporarily unavailable")
    portfolio.write(root / "live", snapshot)
    write(root, "live/portfolio-language-share.svg", language_share.render(snapshot))


def attempt(stage, family, builder):
    try:
        build_group(stage, family, builder)
    except ERRORS as exc:
        # Exception arguments, URLs and API response bodies are never logged.
        print(f"::warning::{family} refresh unavailable ({type(exc).__name__}); previous artifacts retained.")
        return False
    return True


def build(stage, family, token, private_token=""):
    fetch = cache(lambda url: activity.request_json(url, token))
    if family == "activity":
        return attempt(stage, family, lambda root: build_activity(root, fetch))
    if family == "calendar":
        return attempt(stage, family, lambda root: build_calendar(root, read_data(token)))
    if family == "metadata":
        return attempt(stage, family, lambda root: build_metadata(root, fetch))
    if family != "technology":
        raise ValueError("Unknown build family")
    # Shared discovery; technology and portfolio rendering/verification are
    # separate transactions. A portfolio-only search error cannot block grids.
    try:
        owned = technology.discover_owned(fetch)
        private_fetch = (lambda url: activity.request_json(url, private_token)) if private_token else None
        summary = portfolio.private_language_summary(private_fetch)
    except ERRORS as exc:
        print(f"::warning::technology and portfolio discovery unavailable ({type(exc).__name__}).")
        return False
    tech_ok = attempt(stage, "technology", lambda root: build_technology(root, technology.snapshot(fetch, owned, summary)))
    portfolio_ok = attempt(stage, "portfolio", lambda root: build_portfolio(root, owned.portfolio(fetch, summary)))
    return tech_ok and portfolio_ok


def retained(root, family, now):
    try:
        return verify_group(root, family, now=now)
    except ERRORS:
        return None


def same_day_content(family, old, new, now):
    """Do not create timestamp-only commits throughout a UTC day."""
    if old is None:
        return False
    if family not in STAMP_FILES:
        return old == new
    key = STAMP_FILES[family][1]
    return (activity.iso_utc(old[key]).date() == now.date()
            and {k: v for k, v in old.items() if k != key} == {k: v for k, v in new.items() if k != key})


def copy_verified(source, target, names, changed):
    # Check every path before making any change. The branch push is the atomic
    # publication boundary; interruption here cannot modify remote artifacts.
    paths = [(safe_path(source, name), safe_path(target, name), name) for name in names]
    for src, dst, name in paths:
        value = src.read_bytes()
        if dst.is_file() and dst.read_bytes() == value:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dst.parent, prefix=".refresh-", delete=False) as output:
            temporary = Path(output.name)
            output.write(value)
        try:
            temporary.replace(dst)
        finally:
            temporary.unlink(missing_ok=True)
        changed.add(name)


def old_health_date(target, family, today):
    try:
        value = read(target, HEALTH)["families"][family]["verified_on_utc"]
        return value if isinstance(value, str) and dt.date.fromisoformat(value) <= today else None
    except ERRORS:
        return None


def verified_date(family, snapshot, target, now, fresh):
    if family in STAMP_FILES and snapshot is not None:
        return activity.iso_utc(snapshot[STAMP_FILES[family][1]]).date().isoformat()
    return now.date().isoformat() if fresh else old_health_date(target, family, now.date())


def assemble(stage, target, *, now=None):
    """Promote only verified families; report degraded runs after the safe push."""
    now = now or utcnow()
    target.mkdir(parents=True, exist_ok=True)
    # Preflight all paths before reading or writing any public branch contents.
    for name in {HEALTH, *(n for family in FAMILIES for n in files_for(family))}:
        safe_path(target, name)
    changed, health, effective = set(), {}, {}
    for family in SOURCES:
        old = retained(target, family, now)
        source = stage / family
        try:
            candidate = verify_group(source, family, fresh=True, now=now) if source.is_dir() else None
        except ERRORS:
            candidate = None
        if candidate is None:
            state = "retained" if old is not None else "unavailable"
            effective[family] = old
        else:
            state = "verified"
            if family == "metadata" and "Unavailable" in candidate["contributions"].values():
                state = "degraded"
            if same_day_content(family, old, candidate, now):
                effective[family] = old
            else:
                copy_verified(source, target, files_for(family), changed)
                effective[family] = verify_group(target, family, fresh=True, now=now)
        health[family] = {"state": state,
                          "verified_on_utc": verified_date(family, effective[family], target, now, candidate is not None)}
    # The calendar and combined metrics cannot claim stale metadata as current.
    # Independent calendar and metadata cards still publish when the other fails.
    try:
        cards = metrics_art(effective["calendar"], effective["metadata"], now=now)
        with tempfile.TemporaryDirectory(prefix="metrics-", dir=stage) as directory:
            source = Path(directory)
            render_cards(source, cards)
            render_cards(source, cards, verify=True)
            copy_verified(source, target, files_for("metrics"), changed)
        render_cards(target, cards, verify=True)
        dates = [health[f]["verified_on_utc"] for f in ("calendar", "metadata")]
        health["metrics"] = {"state": "verified" if all(health[f]["state"] in ("verified", "degraded") for f in ("calendar", "metadata")) else "retained",
                             "verified_on_utc": min(dates)}
    except ERRORS:
        health["metrics"] = {"state": "retained" if all(safe_path(target, n).is_file() for n in files_for("metrics")) else "unavailable",
                             "verified_on_utc": old_health_date(target, "metrics", now.date())}
    report = {"schema": 1, "checked_on_utc": now.date().isoformat(), "families": health}
    with tempfile.TemporaryDirectory(prefix="health-", dir=stage) as directory:
        source = Path(directory)
        write(source, HEALTH, data.canonical_json(report))
        copy_verified(source, target, (HEALTH,), changed)
    return changed, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "assemble", "preview"))
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--target", type=Path)
    parser.add_argument("--family", choices=("activity", "calendar", "metadata", "technology"))
    args = parser.parse_args()
    args.stage.mkdir(parents=True, exist_ok=True)
    if args.command == "build":
        if not args.family:
            parser.error("--family required")
        ok = build(args.stage, args.family, os.getenv("GITHUB_TOKEN", ""), os.getenv("PRIVATE_LANGUAGE_TOKEN", ""))
        raise SystemExit(0 if ok else 1)
    if not args.target:
        parser.error("--target required")
    if args.command == "preview":
        for family in ("activity", "calendar", "metadata", "technology"):
            build(args.stage, family, os.getenv("GITHUB_TOKEN", ""))
    paths, report = assemble(args.stage, args.target)
    (args.stage / "publish-paths.txt").write_text("".join(p + "\n" for p in sorted(paths)), encoding="utf-8")
    degraded = any(v["state"] != "verified" for v in report["families"].values())
    (args.stage / "degraded.txt").write_text("yes\n" if degraded else "no\n", encoding="utf-8")
    table = ["## Verified profile refresh (UTC)", "", "| Family | State | Verified on |", "|---|---|---|"]
    for name, row in report["families"].items():
        table.append(f"| {name} | {row['state']} | {row['verified_on_utc'] or 'unknown'} |")
    summary = "\n".join(table) + "\n"
    print(summary)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(summary)
    if args.command == "preview" and degraded:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
