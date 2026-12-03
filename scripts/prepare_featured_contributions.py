"""Generate a reviewable contribution selection from verified public metadata."""
from __future__ import annotations

import os
from pathlib import Path

from dashboard_data import ROOT, activity, collect, read_json, validate, write_snapshot
from live_profile import request_json
import render_svg_cards as render


def prepare(fetch, root: Path = ROOT):
    public = collect(fetch)
    validate(public, fresh=True)
    stats = activity(read_json(root / "data/dashboard-contributions.json"))
    cards = render.artworks(stats, public, None)
    # Stage all validation before modifying any tracked output.
    generated = {}
    for name, card in cards.items():
        if render.dynamic(name):
            xml = card.svg(False)
            render.verify_svg(xml, name, False)
            generated[name] = xml
    readme = render.LIVE_README_MARKER + render.profile_markup(live_technology=True)
    changed = []
    for name, xml in generated.items():
        path = root / "cards" / (name + ".svg")
        if not path.exists() or not render.same_svg(path.read_text(encoding="utf-8"), xml):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(xml, encoding="utf-8", newline="\n")
            changed.append(path.name)
    write_snapshot(root / "data/dashboard-public.json", public)
    (root / "README.md").write_text(readme, encoding="utf-8", newline="\n")
    print(f"PASS: prepared public selection; {len(changed)} updated SVG files")
    return tuple(changed)


if __name__ == "__main__":
    token = os.getenv("GITHUB_TOKEN", "")
    prepare(lambda url: request_json(url, token))
