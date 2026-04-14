#!/usr/bin/env python3
"""
90_build_report.py

Final report-building step for the Baxter Creek thesis pipeline.

Purpose:
  - Read the main outputs from earlier pipeline steps.
  - Build one conservative summary report from those outputs.
  - Write the report in Markdown and HTML format.

This script does not run new analyses.
It only summarizes what earlier steps already produced.
"""

from __future__ import annotations

import html
import logging
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

try:
    import yaml
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: PyYAML (pip install pyyaml).") from e

try:
    import matplotlib.pyplot as plt
    from matplotlib.colors import BoundaryNorm, ListedColormap
    from matplotlib.patches import Patch
except Exception as e:  # pragma: no cover
    raise SystemExit("Missing dependency: matplotlib (pip install matplotlib).") from e


# ----------------------------
# Path, config, and file helpers
# ----------------------------
def repo_root() -> Path:
    """Return the repository root for this project."""
    return Path(__file__).resolve().parents[2]


def load_config(root: Path) -> Dict[str, Any]:
    """Load the project config from the standard config locations."""
    for p in (root / "config" / "config.yaml", root / "config.yaml"):
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    return {}


def ensure_dir(p: Path) -> None:
    """Create a directory if it does not already exist."""
    p.mkdir(parents=True, exist_ok=True)


def setup_logging(log_path: Path) -> None:
    """Configure file and console logging for this script."""
    ensure_dir(log_path.parent)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler()],
    )


def first_existing(*paths: Path) -> Optional[Path]:
    """Return the first path that exists, or None if none exist."""
    for p in paths:
        if p.exists():
            return p
    return None


def read_table(base: Path) -> Optional[pd.DataFrame]:
    """Read one table from parquet or CSV, whichever exists first."""
    p = first_existing(base.with_suffix(".parquet"), base.with_suffix(".csv"))
    if p is None:
        return None
    return pd.read_parquet(p) if p.suffix == ".parquet" else pd.read_csv(p)


def atomic_write_text(text: str, out_path: Path) -> None:
    """Write a text file through a temporary file for safer output."""
    ensure_dir(out_path.parent)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(out_path)


def relpath(from_dir: Path, to_path: Path) -> str:
    """Return a relative path string for links inside the report."""
    try:
        return str(to_path.relative_to(from_dir))
    except Exception:
        return str(Path("..") / to_path.relative_to(from_dir.parent))


def fmt_int(x: Any) -> str:
    """Format one value as an integer string, or NA if missing."""
    v = pd.to_numeric(pd.Series([x]), errors="coerce").iloc[0]
    return "NA" if pd.isna(v) else f"{int(v):,}"


def fmt_num(x: Any, digits: int = 3) -> str:
    """Format one value as a decimal string, or NA if missing."""
    v = pd.to_numeric(pd.Series([x]), errors="coerce").iloc[0]
    return "NA" if pd.isna(v) else f"{float(v):.{digits}f}"


def fmt_pct(x: Any, digits: int = 1) -> str:
    """Format one value as a percent string, or NA if missing."""
    v = pd.to_numeric(pd.Series([x]), errors="coerce").iloc[0]
    return "NA" if pd.isna(v) else f"{100.0 * float(v):.{digits}f}%"


def reach_label(x: Any) -> str:
    """Convert stored reach codes into clearer display labels."""
    s = str(x)
    lookup = {
        "zion_line": "Zion Line",
        "other": "Other reaches",
        "zion": "Zion",
        "non_zion": "Non-Zion",
        "all": "All reaches pooled",
    }
    return lookup.get(s.lower(), s)


def df_html(df: pd.DataFrame) -> str:
    """Convert one DataFrame into a simple HTML table block."""
    if df is None or df.empty:
        return "<p><em>No table available.</em></p>"
    x = df.copy()
    x = x.replace({pd.NA: "", np.nan: ""})
    return x.to_html(index=False, border=0, justify="left", classes="tbl")


def choose_primary_baseflow_row(res: pd.DataFrame, cfg: Dict[str, Any]) -> Optional[pd.Series]:
    """Pick the baseflow row that should be described first in the report."""
    if res is None or res.empty:
        return None
    bm = (cfg.get("baseflow_model") or {}) if isinstance(cfg, dict) else {}
    response = str(bm.get("response", "recruitment_index_age0"))
    lag_years = int(bm.get("lag_years", 0))

    x = res.copy()
    x["lag_years"] = pd.to_numeric(x.get("lag_years"), errors="coerce")
    pick = x[
        (x.get("response").astype(str) == response)
        & (x["lag_years"] == lag_years)
    ]
    if not pick.empty:
        ok = pick[pick.get("status").astype(str) == "OK"]
        return ok.iloc[0] if not ok.empty else pick.iloc[0]

    ok = x[x.get("status").astype(str) == "OK"]
    return ok.iloc[0] if not ok.empty else x.iloc[0]


# ----------------------------
# Report figure helpers
# ----------------------------
def make_juvenile_plot(annual: Optional[pd.DataFrame], out_path: Path) -> Optional[Path]:
    """Create the report-specific juvenile index figure when possible."""
    if annual is None or annual.empty:
        return None
    need = {"year", "reach"}
    if not need.issubset(set(annual.columns)):
        return None

    d = annual.copy()
    d["year"] = pd.to_numeric(d["year"], errors="coerce")
    d = d.dropna(subset=["year", "reach"]).copy()
    if d.empty:
        return None

    metrics = [
        ("N_age0_anchored", "Age-0 anchored"),
        ("N_age1_anchored", "Age-1 anchored"),
        ("N_age2plus_host", "Age-2+ host"),
    ]
    metrics = [(c, lab) for c, lab in metrics if c in d.columns]
    if not metrics:
        return None

    years = sorted(d["year"].dropna().astype(int).unique().tolist())

    fig, axes = plt.subplots(len(metrics), 1, figsize=(8.5, 3.0 * len(metrics)), sharex=True)
    if len(metrics) == 1:
        axes = [axes]

    for i, (ax, (col, lab)) in enumerate(zip(axes, metrics)):
        for reach, g in d.sort_values("year").groupby("reach"):
            y = pd.to_numeric(g[col], errors="coerce")
            ax.plot(g["year"], y, marker="o", label=reach_label(reach))
        ax.set_ylabel("fish count")
        ax.set_title(lab)
        ax.grid(True, alpha=0.25)
        if i == 0:
            ax.legend(title="Reach")

    axes[-1].set_xlabel("year")
    axes[-1].set_xticks(years)
    fig.suptitle("Annual age-structure indices by reach", y=0.995)
    fig.tight_layout()
    ensure_dir(out_path.parent)
    fig.savefig(out_path, dpi=200)
    plt.close(fig)
    return out_path


def make_feasibility_heatmap(mortality: Optional[pd.DataFrame], out_path: Path) -> Optional[Path]:
    """Create a heatmap showing catch-curve status by year and reach."""
    if mortality is None or mortality.empty:
        return None
    need = {"year", "reach", "status"}
    if not need.issubset(set(mortality.columns)):
        return None

    d = mortality.copy()
    d["year"] = pd.to_numeric(d["year"], errors="coerce")
    d = d.dropna(subset=["year", "reach", "status"]).copy()
    if d.empty:
        return None

    score_map = {"OK": 2, "WEAK": 1, "SKIP": 0}
    d["score"] = d["status"].astype(str).map(score_map)

    years = sorted(d["year"].dropna().astype(int).unique().tolist())
    reaches = sorted(d["reach"].dropna().astype(str).unique().tolist())

    pivot = d.pivot_table(index="reach", columns="year", values="score", aggfunc="first")
    pivot = pivot.reindex(index=reaches, columns=years)
    plot_vals = pivot.fillna(-1)

    cmap = ListedColormap(["#e6e6e6", "#440154", "#21918c", "#fde725"])
    norm = BoundaryNorm([-1.5, -0.5, 0.5, 1.5, 2.5], cmap.N)

    fig_h = max(2.5, 0.8 * len(plot_vals.index) + 1.5)
    fig, ax = plt.subplots(figsize=(8.5, fig_h))
    ax.imshow(plot_vals.to_numpy(dtype=float), aspect="auto", cmap=cmap, norm=norm)

    ax.set_xticks(range(len(plot_vals.columns)))
    ax.set_xticklabels([str(int(c)) for c in plot_vals.columns])
    ax.set_yticks(range(len(plot_vals.index)))
    ax.set_yticklabels([reach_label(r) for r in plot_vals.index])
    ax.set_xlabel("year")
    ax.set_ylabel("reach")
    ax.set_title("Catch-curve feasibility (primary run)")

    text_map = {-1: "NO DATA", 0: "SKIP", 1: "WEAK", 2: "OK"}
    for i in range(plot_vals.shape[0]):
        for j in range(plot_vals.shape[1]):
            v = int(plot_vals.iloc[i, j])
            ax.text(j, i, text_map[v], ha="center", va="center", fontsize=8)

    handles = [
        Patch(facecolor=cmap(norm(-1)), edgecolor="black", label="No data"),
        Patch(facecolor=cmap(norm(0)), edgecolor="black", label="Skip"),
        Patch(facecolor=cmap(norm(1)), edgecolor="black", label="Weak"),
        Patch(facecolor=cmap(norm(2)), edgecolor="black", label="OK"),
    ]
    ax.legend(handles=handles, title="Status", loc="upper left", bbox_to_anchor=(1.02, 1.0), borderaxespad=0.0)

    fig.tight_layout()
    ensure_dir(out_path.parent)
    fig.savefig(out_path, dpi=200)
    plt.close(fig)
    return out_path


# ----------------------------
# Report text helpers
# ----------------------------
def age_summary_text(age_assign: Optional[pd.DataFrame], age_mix: Optional[pd.DataFrame]) -> tuple[str, pd.DataFrame]:
    """Build the age-structure text summary and small HTML table."""
    notes = []
    table = pd.DataFrame()

    if age_assign is None or age_assign.empty:
        notes.append("Age-mixture outputs were not found.")
        return " ".join(notes), table

    n_fish = len(age_assign)
    notes.append(f"Fish records reviewed: {fmt_int(n_fish)}.")

    if "age_anchored" in age_assign.columns:
        anch = pd.to_numeric(age_assign["age_anchored"], errors="coerce")
        n_anchor = int(anch.notna().sum())
        notes.append(f"Anchored ages assigned: {fmt_int(n_anchor)} ({fmt_pct(n_anchor / n_fish if n_fish else np.nan)}).")

        counts = (
            anch.dropna()
            .astype(int)
            .value_counts()
            .sort_index()
            .rename_axis("age_anchored")
            .reset_index(name="n_fish")
        )
        if not counts.empty:
            table = counts.copy()
            notes.append("Juvenile ages are the defensible use of the mixture + anchoring workflow.")

    if age_mix is not None and not age_mix.empty and "status" in age_mix.columns:
        stat = age_mix["status"].astype(str).value_counts().to_dict()
        notes.append(
            "Mixture-group status: "
            + ", ".join(f"{k}={fmt_int(v)}" for k, v in stat.items())
            + "."
        )

    notes.append("Older fish should still be interpreted from the host age key, not from mixture age_class alone.")
    return " ".join(notes), table


def mortality_summary_text(mort: Optional[pd.DataFrame], sens: Optional[pd.DataFrame]) -> tuple[str, pd.DataFrame, pd.DataFrame]:
    """Build the mortality text summary and mortality tables."""
    notes = []
    primary_tbl = pd.DataFrame()
    sens_tbl = pd.DataFrame()

    if mort is None or mort.empty:
        notes.append("Mortality outputs were not found.")
        return " ".join(notes), primary_tbl, sens_tbl

    x = mort.copy()
    x["status"] = x.get("status").astype(str)
    ok = x[x["status"] == "OK"].copy()
    notes.append(f"Primary catch-curve run: {fmt_int(len(ok))} OK fit(s) out of {fmt_int(len(x))} group(s).")

    if not ok.empty:
        keep = [c for c in ["year", "reach", "ages_used", "Z", "Z_ci_low", "Z_ci_high", "n_points", "n_total_used"] if c in ok.columns]
        primary_tbl = ok[keep].copy().sort_values([c for c in ["year", "reach"] if c in keep])
        if "reach" in primary_tbl.columns:
            primary_tbl["reach"] = primary_tbl["reach"].map(reach_label)
        notes.append("These are the thesis-grade mortality estimates; precision should still be treated cautiously when n at older ages is small.")
    else:
        notes.append("No thesis-grade Z estimate was feasible under the primary guards.")

    if sens is not None and not sens.empty:
        y = sens.copy()
        y["status"] = y.get("status").astype(str)
        if "includes_age1" in y.columns:
            y["includes_age1"] = y["includes_age1"].fillna(False).astype(bool)
            age1_ok = y[(y["status"] == "OK") & (y["includes_age1"])]
            notes.append(f"Sensitivity runs that include age-1 produced {fmt_int(len(age1_ok))} OK fit(s).")
            keep = [c for c in ["year", "reach", "recruited_age_min", "recruited_age_max", "Z", "includes_age1", "status"] if c in age1_ok.columns]
            sens_tbl = age1_ok[keep].copy().sort_values([c for c in ["year", "reach"] if c in keep])
            if "reach" in sens_tbl.columns:
                sens_tbl["reach"] = sens_tbl["reach"].map(reach_label)

    notes.append("Sensitivity fits that include age-1 should be labelled exploratory because recruitment/selectivity can bias the slope.")
    return " ".join(notes), primary_tbl, sens_tbl


def baseflow_summary_text(res: Optional[pd.DataFrame], cfg: Dict[str, Any]) -> tuple[str, pd.DataFrame]:
    """Build the baseflow text summary and baseflow table."""
    notes = []
    table = pd.DataFrame()

    if res is None or res.empty:
        notes.append("Baseflow model outputs were not found.")
        return " ".join(notes), table

    x = res.copy()
    if "status" not in x.columns:
        x["status"] = "OK"
    x["lag_years"] = pd.to_numeric(x.get("lag_years"), errors="coerce")

    keep = [
        c
        for c in [
            "response",
            "lag_years",
            "predictor_source",
            "window_name",
            "predictor_metric",
            "coef_baseflow",
            "ci_low_baseflow",
            "ci_high_baseflow",
            "p_baseflow",
            "r2",
            "n_years",
            "status",
            "reason",
        ]
        if c in x.columns
    ]
    table = x[keep].copy()

    row = choose_primary_baseflow_row(x, cfg)
    if row is not None:
        response = str(row.get("response", "response"))
        lag = fmt_int(row.get("lag_years"))
        notes.append(
            f"Primary baseflow row: {response} (lag={lag}) | coef={fmt_num(row.get('coef_baseflow'))} | "
            f"95% CI [{fmt_num(row.get('ci_low_baseflow'))}, {fmt_num(row.get('ci_high_baseflow'))}] | "
            f"p={fmt_num(row.get('p_baseflow'))} | years={fmt_int(row.get('n_years'))}."
        )

    age0 = x[(x.get("response").astype(str) == "recruitment_index_age0") & (x["status"].astype(str) == "OK")]
    if not age0.empty:
        r = age0.iloc[0]
        notes.append(
            f"Age-0 is the primary recruitment target; in this run its baseflow result is coef={fmt_num(r.get('coef_baseflow'))}, p={fmt_num(r.get('p_baseflow'))}."
        )

    age1 = x[(x.get("response").astype(str) == "recruitment_index_age1") & (x["status"].astype(str) == "OK")]
    if not age1.empty:
        r = age1.iloc[0]
        notes.append(
            f"Age-1 is a lagged, exploratory check; in this run its baseflow result is coef={fmt_num(r.get('coef_baseflow'))}, p={fmt_num(r.get('p_baseflow'))}."
        )

    notes.append("Because the series is short, baseflow results should be interpreted cautiously even when a coefficient looks notable.")
    return " ".join(notes), table


def ml_summary_text(metrics: Optional[pd.DataFrame]) -> tuple[str, pd.DataFrame]:
    """Build the ML text summary and ML table."""
    notes = []
    table = pd.DataFrame()

    if metrics is None or metrics.empty:
        notes.append("ML outputs were not found or were not run.")
        return " ".join(notes), table

    x = metrics.copy()
    if "status" in x.columns:
        ok = x[x["status"].astype(str) == "OK"].copy()
    else:
        ok = x.copy()

    if ok.empty:
        notes.append("ML was skipped or did not produce any OK model rows.")
        return " ".join(notes), table

    sort_cols = [c for c in ["target", "mae", "rmse"] if c in ok.columns]
    table = ok.sort_values(sort_cols).copy() if sort_cols else ok.copy()
    keep = [c for c in ["target", "response", "model", "mae", "rmse", "n_years", "n_folds", "exploratory"] if c in table.columns]
    table = table[keep]

    best = table.iloc[0]
    notes.append(
        f"Best ML row by sort order: target={best.get('target', 'NA')} | model={best.get('model', 'NA')} | "
        f"MAE={fmt_num(best.get('mae'))} | RMSE={fmt_num(best.get('rmse'))}."
    )
    notes.append("ML should be framed only as a small-N predictive check, not as causal evidence.")
    return " ".join(notes), table


def build_takeaways(
    age_assign: Optional[pd.DataFrame],
    mortality: Optional[pd.DataFrame],
    baseflow_models: Optional[pd.DataFrame],
) -> list[str]:
    """Build the short quick-read takeaway list for the report."""
    out = []

    if age_assign is not None and not age_assign.empty:
        out.append("Juvenile ages (age-0 and age-1) remain the clearest and most defensible age-structure output.")

    if mortality is not None and not mortality.empty and "status" in mortality.columns:
        ok = int((mortality["status"].astype(str) == "OK").sum())
        out.append(f"Strict primary catch-curve fits were feasible in {fmt_int(ok)} of {fmt_int(len(mortality))} groups.")

    if baseflow_models is not None and not baseflow_models.empty:
        x = baseflow_models.copy()
        if "status" not in x.columns:
            x["status"] = "OK"

        age0 = x[
            (x.get("response").astype(str) == "recruitment_index_age0")
            & (x["status"].astype(str) == "OK")
        ]
        if not age0.empty:
            p0 = pd.to_numeric(pd.Series([age0.iloc[0].get("p_baseflow")]), errors="coerce").iloc[0]
            if pd.notna(p0) and p0 < 0.05:
                out.append(f"Age-0 baseflow showed a detectable association in this run (p={fmt_num(p0)}), but the short series still requires caution.")
            else:
                out.append(f"No clear age-0 baseflow effect was detected in the primary run (p={fmt_num(p0)}).")

        age1 = x[
            (x.get("response").astype(str) == "recruitment_index_age1")
            & (x["status"].astype(str) == "OK")
        ]
        if not age1.empty:
            out.append("The age-1 baseflow result should be treated as exploratory because it is lagged and uses fewer years.")

    return out


# ----------------------------
# Report builders
# ----------------------------
def build_markdown(
    title: str,
    project_blurb: str,
    scope_lines: list[str],
    takeaways: list[str],
    age_text: str,
    mort_text: str,
    base_text: str,
    ml_text: str,
    fig_paths: Dict[str, Optional[Path]],
    reports_dir: Path,
) -> str:
    """Build the Markdown version of the final report."""
    lines = [
        f"# {title}",
        "",
        project_blurb,
        "",
    ]

    if takeaways:
        lines += ["## Quick read", ""]
        lines += [f"- {x}" for x in takeaways]
        lines += [""]

    lines += [
        "## Data and scope",
        "",
    ]
    lines += [f"- {x}" for x in scope_lines]

    lines += [
        "",
        "## Age structure",
        "",
        age_text,
        "",
        "## Mortality (catch curves)",
        "",
        mort_text,
        "",
        "## Baseflow models",
        "",
        base_text,
        "",
        "## ML predictive check",
        "",
        ml_text,
        "",
        "## Figures",
        "",
    ]

    for label, p in fig_paths.items():
        if p is not None and p.exists():
            lines += [f"### {label}", "", f"![{label}]({relpath(reports_dir, p)})", ""]

    lines += [
        "## Locked interpretation",
        "",
        "- Juvenile ages (age-0 and age-1) are the strongest and most defensible age-structure outputs.",
        "- Older ages should rely on the host age key, not on mixture age_class alone.",
        "- Primary mortality evidence comes from host-age catch curves where strict guards pass.",
        "- Baseflow inference should emphasize juvenile responses and clear limitations from the short annual series.",
        "- ML is optional and should remain a conservative predictive supplement.",
        "",
    ]
    return "\n".join(lines)


def build_html(
    title: str,
    project_blurb: str,
    scope_lines: list[str],
    takeaways: list[str],
    age_text: str,
    age_table: pd.DataFrame,
    mort_text: str,
    mort_primary: pd.DataFrame,
    mort_sens: pd.DataFrame,
    base_text: str,
    base_table: pd.DataFrame,
    ml_text: str,
    ml_table: pd.DataFrame,
    fig_paths: Dict[str, Optional[Path]],
    reports_dir: Path,
) -> str:
    """Build the HTML version of the final report."""
    figs = []
    for label, p in fig_paths.items():
        if p is not None and p.exists():
            figs.append(
                f"<h3>{html.escape(label)}</h3><p><img src=\"{html.escape(relpath(reports_dir, p))}\" alt=\"{html.escape(label)}\"></p>"
            )

    scope_html = "".join(f"<li>{html.escape(x)}</li>" for x in scope_lines)
    takeaways_html = "".join(f"<li>{html.escape(x)}</li>" for x in takeaways)

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{html.escape(title)}</title>
  <style>
    body {{ font-family: Arial, Helvetica, sans-serif; margin: 40px; max-width: 1000px; line-height: 1.45; }}
    h1, h2, h3 {{ color: #18324a; }}
    .tbl {{ border-collapse: collapse; width: 100%; margin: 12px 0 24px 0; }}
    .tbl th, .tbl td {{ border: 1px solid #d9d9d9; padding: 6px 8px; text-align: left; vertical-align: top; }}
    .tbl th {{ background: #f3f6f9; }}
    img {{ max-width: 100%; height: auto; border: 1px solid #e3e3e3; }}
    .note {{ color: #444; }}
  </style>
</head>
<body>
  <h1>{html.escape(title)}</h1>
  <p>{html.escape(project_blurb)}</p>

  {"<h2>Quick read</h2><ul>" + takeaways_html + "</ul>" if takeaways else ""}

  <h2>Data and scope</h2>
  <ul>{scope_html}</ul>

  <h2>Age structure</h2>
  <p>{html.escape(age_text)}</p>
  {df_html(age_table)}

  <h2>Mortality (catch curves)</h2>
  <p>{html.escape(mort_text)}</p>
  <h3>Primary mortality table</h3>
  {df_html(mort_primary)}
  <h3>Sensitivity rows that include age-1</h3>
  {df_html(mort_sens)}

  <h2>Baseflow models</h2>
  <p>{html.escape(base_text)}</p>
  {df_html(base_table)}

  <h2>ML predictive check</h2>
  <p>{html.escape(ml_text)}</p>
  {df_html(ml_table)}

  <h2>Figures</h2>
  {''.join(figs)}

  <h2>Locked interpretation</h2>
  <ul>
    <li>Juvenile ages (age-0 and age-1) are the strongest and most defensible age-structure outputs.</li>
    <li>Older ages should rely on the host age key, not on mixture age_class alone.</li>
    <li>Primary mortality evidence comes from host-age catch curves where strict guards pass.</li>
    <li>Baseflow inference should emphasize juvenile responses and clear limitations from the short annual series.</li>
    <li>ML is optional and should remain a conservative predictive supplement.</li>
  </ul>
</body>
</html>
"""


# ----------------------------
# main
# ----------------------------
def main() -> int:
    """Load outputs, build the report, and write the final files."""
    root = repo_root()
    cfg = load_config(root)

    paths = (cfg.get("paths") or {}) if isinstance(cfg, dict) else {}
    results_tables = root / paths.get("results_tables", "results/tables")
    results_figures = root / paths.get("results_figures", "results/figures")
    reports_dir = root / paths.get("reports_dir", "reports")

    setup_logging(reports_dir / "90_build_report.log")
    logging.info("Starting build report")

    rep_cfg = (cfg.get("report") or {}) if isinstance(cfg, dict) else {}
    title = str(rep_cfg.get("title", "Baxter Creek Thesis Analysis Report"))
    basename = str(rep_cfg.get("output_basename", "analysis_report"))
    make_juv = bool(rep_cfg.get("make_juvenile_plot", True))
    make_heat = bool(rep_cfg.get("make_catch_curve_feasibility_heatmap", True))
    include_ml = bool(rep_cfg.get("include_ml_section", True))

    # Read the main pipeline outputs that this report uses.
    age_assign = read_table(results_tables / "age_assignments")
    age_mix = read_table(results_tables / "age_mixture_summary")
    mortality = read_table(results_tables / "mortality_Z")
    sensitivity = read_table(results_tables / "catch_curve_sensitivity")
    annual = read_table(results_tables / "annual_metrics_year_reach")
    baseflow_models = read_table(results_tables / "baseflow_models")
    ml_metrics = read_table(results_tables / "ml_metrics") if include_ml else None

    # Build the extra figures used only by the report step.
    fig_paths: Dict[str, Optional[Path]] = {}
    if make_juv:
        fig_paths["Annual age-structure indices by reach"] = make_juvenile_plot(
            annual, results_figures / "report_juvenile_indices.png"
        )
    if make_heat:
        fig_paths["Catch-curve feasibility"] = make_feasibility_heatmap(mortality, results_figures / "catch_curve_feasibility_heatmap.png")

    # Reuse selected figures from earlier pipeline steps when present.
    for label, fname in [
        ("Age-mixture assignments", "age_mixture_assignments.png"),
        ("Baseflow scatter (age-0)", "baseflow_scatter_age0.png"),
        ("Baseflow scatter (age-1)", "baseflow_scatter_age1.png"),
        ("ML predicted vs observed (age0)", "ml_pred_vs_obs__age0.png"),
        ("ML predicted vs observed (age1 lag1)", "ml_pred_vs_obs__age1_lag1.png"),
    ]:
        p = results_figures / fname
        if p.exists():
            fig_paths[label] = p

    # Build a short scope summary for the report header.
    project = (cfg.get("project") or {}) if isinstance(cfg, dict) else {}
    y_min = project.get("analysis_year_min", "NA")
    y_max = project.get("analysis_year_max", "NA")

    n_fish = len(age_assign) if age_assign is not None else np.nan
    n_rows_annual = len(annual) if annual is not None else np.nan
    reaches = []
    if annual is not None and "reach" in annual.columns:
        reaches = [reach_label(x) for x in sorted(pd.Series(annual["reach"]).dropna().astype(str).unique().tolist())]

    project_blurb = (
        "Angler Harvest and Baseflow Effects on Brown Trout in Baxter Creek (MPFRA). "
        "This report compiles the main outputs from the reproducible pipeline and summarizes only the results supported by those outputs."
    )

    scope_lines = [
        f"Analysis years: {y_min} to {y_max}.",
        f"Annual metrics rows: {fmt_int(n_rows_annual)}.",
        f"Fish records available to the report step: {fmt_int(n_fish)}.",
        f"Reach labels present: {', '.join(reaches) if reaches else 'NA' }.",
    ]

    age_text, age_table = age_summary_text(age_assign, age_mix)
    mort_text, mort_primary, mort_sens = mortality_summary_text(mortality, sensitivity)
    base_text, base_table = baseflow_summary_text(baseflow_models, cfg)
    ml_text, ml_table = ml_summary_text(ml_metrics)
    if not include_ml:
        ml_text = "ML section disabled in config."
        ml_table = pd.DataFrame()

    takeaways = build_takeaways(age_assign, mortality, baseflow_models)

    md = build_markdown(
        title,
        project_blurb,
        scope_lines,
        takeaways,
        age_text,
        mort_text,
        base_text,
        ml_text,
        fig_paths,
        reports_dir,
    )

    html_text = build_html(
        title,
        project_blurb,
        scope_lines,
        takeaways,
        age_text,
        age_table,
        mort_text,
        mort_primary,
        mort_sens,
        base_text,
        base_table,
        ml_text,
        ml_table,
        fig_paths,
        reports_dir,
    )

    md_path = reports_dir / f"{basename}.md"
    html_path = reports_dir / f"{basename}.html"
    atomic_write_text(md, md_path)
    atomic_write_text(html_text, html_path)

    logging.info("Wrote report: %s", md_path)
    logging.info("Wrote report: %s", html_path)

    print(f"[report] wrote: {md_path.relative_to(root)}")
    print(f"[report] wrote: {html_path.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
