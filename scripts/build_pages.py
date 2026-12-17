"""Build the standalone static GitHub Pages bundle for JeonseWatch.

Shares the exact same `web/static/` UI as `make demo` / `make replay-recorded`,
pre-rendering all 30 events and 3+1 personalization modes from the real
JeonseWatchEngine + committed `bench/results.json` & `traces/live_gemini_summary.json`
into `static-data.js` so the live GitHub Pages site renders in 0ms with full
in-browser interactivity (personalization, evidence expansion, copy, approve,
edit, reject + memory rules, 24-month timeline filters).
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from core.agent import JeonseWatchEngine
from core.bench import DEFAULT_RESULTS_PATH, load_events, run_benchmark
from packs.jeonse.tools import DATA_DIR
from web.server import (
    MODE_OVERRIDES,
    STATIC_DIR,
    build_control_log,
    compute_lease_month,
    load_live_scene09_reference,
    load_source_snippets,
)

ROOT_DIR = Path(__file__).resolve().parent.parent


def build_static_bundle(out_dir: Path) -> dict[str, Any]:
    """Generate the complete static site in `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)

    events = load_events()
    events_by_id = {e["id"]: e for e in events}
    if DEFAULT_RESULTS_PATH.exists():
        benchmark = json.loads(DEFAULT_RESULTS_PATH.read_text(encoding="utf-8"))
    else:
        benchmark = run_benchmark()

    source_snippets = load_source_snippets()
    live_scene09 = load_live_scene09_reference()

    with tempfile.TemporaryDirectory(prefix="jw_pages_") as td:
        tdir = Path(td)
        runtime_agents = tdir / "AGENTS.md"
        shutil.copyfile(DATA_DIR / "AGENTS.md", runtime_agents)
        db_path = tdir / "pages_checkpoints.sqlite"

        engine = JeonseWatchEngine(
            data_dir=DATA_DIR,
            sqlite_path=db_path,
            agents_md_path=runtime_agents,
            use_live_llm=False,
        )
        try:
            lease_start = str(engine.base_profile.get("lease_start", "2025-05-15"))
            det_section = benchmark.get("deterministic_30_case_benchmark") or benchmark
            raw_timeline = det_section.get("jeonsewatch", {}).get("per_event", [])
            monthly_digest = list(
                det_section.get("monthly_digest")
                or det_section.get("jeonsewatch", {}).get("monthly_digest")
                or []
            )
            timeline = [
                {**item, "month": compute_lease_month(str(item.get("timestamp", "")), lease_start)}
                for item in raw_timeline
            ]

            personalize_sheets: dict[str, Any] = {}
            for mode_key, override in MODE_OVERRIDES.items():
                personalize_sheets[mode_key] = engine.process_event(
                    events_by_id["evt_01"],
                    profile_override=override,
                    bypass_dedup=True,
                )

            event_sheets: dict[str, Any] = {}
            for ev in events:
                event_sheets[ev["id"]] = engine.process_event(
                    ev,
                    profile_override=None,
                    bypass_dedup=True,
                )

            initial_state = {
                "mode": "recorded",
                "provider": engine.provider_info,
                "profile": engine.base_profile,
                "agents_md": engine.memory_guard.read_text(),
                "learned_preferences": engine.memory_guard.read_user_preferences(),
                "rejected_event_types": sorted(engine.memory_guard.read_rejected_event_types()),
                "active_sheet": personalize_sheets["stay_unused"],
                "events": events,
                "timeline": timeline,
                "monthly_digest": monthly_digest,
                "benchmark": benchmark,
                "control_log": build_control_log(timeline, lease_start, []),
                "source_snippets": source_snippets,
                "live_scene09": live_scene09,
            }
        finally:
            engine.close()

    bundle = {
        "initial_state": initial_state,
        "personalize_sheets": personalize_sheets,
        "event_sheets": event_sheets,
    }

    # Copy shared UI assets
    shutil.copyfile(STATIC_DIR / "styles.css", out_dir / "styles.css")
    shutil.copyfile(STATIC_DIR / "app.js", out_dir / "app.js")

    # Write static data bundle (safe against </script> sequence)
    json_blob = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    (out_dir / "static-data.js").write_text(
        f"window.__JEONSEWATCH_STATIC_DATA__ = {json_blob};\n",
        encoding="utf-8",
    )

    # Rewrite index.html to load relative assets + static-data.js before app.js
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/styles.css"', 'href="./styles.css"')
    html = html.replace(
        '<script src="/static/app.js"></script>',
        '<script src="./static-data.js"></script>\n  <script src="./app.js"></script>',
    )
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    return {
        "out_dir": str(out_dir),
        "events_bundled": len(event_sheets),
        "modes_bundled": sorted(personalize_sheets.keys()),
        "files": sorted(p.name for p in out_dir.iterdir()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build static GitHub Pages bundle for JeonseWatch.")
    parser.add_argument("--out-dir", default="dist_pages", help="Output directory (default: dist_pages)")
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = ROOT_DIR / out_dir
    summary = build_static_bundle(out_dir)
    print(json.dumps({"ok": True, **summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
