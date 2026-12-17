"""Renders the per-stage counts as markdown (printed and saved as report.md)."""


def render(rows, summary):
    lines = ["# OriginFlow-lite report", "", "| Stage | In | Out | Change | Note |", "|---|---:|---:|---:|---|"]
    for r in rows:
        lines.append(f"| {r['stage']} | {r['in']} | {r['out']} | {r['out'] - r['in']:+d} | {r['note']} |")
    lines += ["", "## Summary", ""] + [f"- **{k}**: {v}" for k, v in summary.items()]
    return "\n".join(lines) + "\n"
