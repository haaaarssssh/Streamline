"""Har stage ke counts ko markdown table mein badalta hai (print bhi hota hai aur report.md mein save bhi)."""


def render(rows, summary):
    lines = ["# OriginFlow-lite report", "", "| Stage | In | Out | Change | Note |", "|---|---:|---:|---:|---|"]
    for row in rows:
        change = row["out"] - row["in"]
        lines.append("| " + row["stage"] + " | " + str(row["in"]) + " | " + str(row["out"]) + " | " +
                     "%+d" % change + " | " + row["note"] + " |")

    lines.append("")
    lines.append("## Summary")
    lines.append("")
    for key in summary:
        lines.append("- **" + key + "**: " + str(summary[key]))
    return "\n".join(lines) + "\n"


def render_benchmark(summary_table, k, note):
    """Benchmark ka section (markdown). summary_table pandas DataFrame hai."""
    columns = list(summary_table.columns)
    lines = ["## Benchmark", "", note, "", "| " + " | ".join(columns) + " |",
             "|" + "---|" * len(columns)]
    for _, row in summary_table.iterrows():
        cells = []
        for column in columns:
            cells.append(str(row[column]))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
