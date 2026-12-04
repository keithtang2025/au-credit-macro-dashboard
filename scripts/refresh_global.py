"""Refresh the global labour log in data/global/ (run by .github/workflows/refresh-global.yml).

Writes:
  data/global/employment_by_sector.csv  quarterly, 10 broad sectors + total, AU + G7 + euro area
  data/global/labour_headline.csv       monthly employment and unemployment rate
  data/global/source_report.md          what each source returned on this run
  data/global/refresh_log.csv           one row per run (append-only)
A file is only replaced when its source returned data, so a failed fetch never wipes history.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.global_labour import build_headline, build_sectors, check_pmi, latest_pmi  # noqa: E402

OUT = ROOT / "data" / "global"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    sectors, log1 = build_sectors()
    headline, log2 = build_headline()
    written = []
    if not sectors.empty:
        sectors.to_csv(OUT / "employment_by_sector.csv", index=False)
        written.append(f"employment_by_sector.csv ({len(sectors)} rows)")
    if not headline.empty:
        headline.to_csv(OUT / "labour_headline.csv", index=False)
        written.append(f"labour_headline.csv ({len(headline)} rows)")

    lines = [f"# Global labour sources, run {now}", "", "| Source | OK | Rows | Detail |", "|---|---|---|---|"]
    for f in log1 + log2:
        lines.append(f"| {f.name} | {'yes' if f.ok else 'NO'} | {f.rows} | {f.detail.replace('|', '/')} |")
    if not sectors.empty:
        latest = (sectors[sectors["sector_code"] == "TOTAL"].groupby("country")["period"].max())
        lines += ["", "## Latest quarter by country (sector file)", ""]
        lines += [f"- {c}: {p}" for c, p in latest.items()]
        missing = sorted(set(sectors["country"].unique()) ^ set(latest.index))
        if missing:
            lines.append(f"- No total row for: {missing}")
    pmi_path = OUT / "pmi_headline.csv"
    if pmi_path.exists():
        pmi = pd.read_csv(pmi_path, dtype={"month": str})
        problems = check_pmi(pmi)
        lines += ["", "## PMI log (hand-maintained)", ""]
        if problems:
            lines += [f"- PROBLEM: {p}" for p in problems]
        else:
            best = latest_pmi(pmi)
            latest = best.groupby("country")["month"].max()
            flash = best[best["release"] == "flash"]
            lines += [f"- {c}: latest month {m}" for c, m in latest.items()]
            if not flash.empty:
                lines.append(f"- Still flash, replace with finals: "
                             f"{sorted(set(flash['country_code'] + ' ' + flash['month'] + ' ' + flash['series']))}")
    lines += ["", "Files written: " + (", ".join(written) if written else "none (kept previous files)")]
    (OUT / "source_report.md").write_text("\n".join(lines) + "\n")

    log_path = OUT / "refresh_log.csv"
    row = pd.DataFrame([{"run_utc": now, "ok_sources": sum(f.ok for f in log1 + log2),
                         "failed_sources": sum(not f.ok for f in log1 + log2), "files": "; ".join(written)}])
    row.to_csv(log_path, mode="a", header=not log_path.exists(), index=False)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
