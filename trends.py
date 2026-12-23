"""Trend data for IsoVerify: limits, CSV handling and the trend chart.

Nothing here depends on Streamlit, so it can be tested on its own.
"""
import io

import altair as alt
import pandas as pd

DEFAULT_TOLERANCE_MM = 1.0
DEFAULT_ACTION_LEVEL_MM = 1.5

IN_TOLERANCE = "In tolerance"
OUT_OF_TOLERANCE = "Out of tolerance"
ACTION_REQUIRED = "Above action level"
STATUS_ORDER = [IN_TOLERANCE, OUT_OF_TOLERANCE, ACTION_REQUIRED]

COLUMNS = [
    "date", "machine_id", "operator", "max_2d_mm", "gantry_iso_mm", "tolerance_mm",
    "action_level_mm", "pass_fail", "bb_size_mm", "n_images", "notes",
]
REQUIRED_COLUMNS = ["date", "max_2d_mm"]
NUMERIC_COLUMNS = [
    "max_2d_mm", "gantry_iso_mm", "tolerance_mm", "action_level_mm", "bb_size_mm", "n_images",
]
DATE_FORMAT = "%Y-%m-%d %H:%M"

SERIES_MAX_2D = "Max 2D CAX–BB distance"
SERIES_GANTRY = "Gantry isocenter diameter"


def classify(value_mm, tolerance_mm, action_level_mm):
    """A value equal to a limit is still within that limit."""
    if value_mm > action_level_mm:
        return ACTION_REQUIRED
    if value_mm > tolerance_mm:
        return OUT_OF_TOLERANCE
    return IN_TOLERANCE


def empty_trend():
    return pd.DataFrame(columns=COLUMNS)


def _parse_dates(values):
    """Read ISO dates first, then day-first dates such as those Excel writes in Latin America."""
    text = values.astype("string").str.strip()
    is_iso = text.str.match(r"^\d{4}-\d{2}-\d{2}").fillna(False).astype(bool)
    iso = pd.to_datetime(text.where(is_iso), format="ISO8601", errors="coerce")
    other = pd.to_datetime(text.where(~is_iso), format="mixed", dayfirst=True, errors="coerce")
    return iso.fillna(other)


def _to_numbers(values):
    if pd.api.types.is_numeric_dtype(values):
        return values
    text = values.astype("string").str.strip().str.replace(",", ".", regex=False)
    return pd.to_numeric(text, errors="coerce")


def load_trend_csv(data):
    """Return (trend, warnings) from the bytes of a trend CSV, including one re-saved by Excel."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    header = text.split("\n", 1)[0]
    separator = ";" if header.count(";") > header.count(",") else ","
    df = pd.read_csv(io.StringIO(text), sep=separator, dtype={"machine_id": "string"})
    df.columns = [str(c).strip() for c in df.columns]

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"The CSV is missing these columns: {', '.join(missing)}")

    warnings = []
    for column in NUMERIC_COLUMNS:
        if column in df.columns:
            df[column] = _to_numbers(df[column])

    dates = _parse_dates(df["date"])
    not_iso = dates.notna() & ~df["date"].astype("string").str.match(r"^\s*\d{4}-").fillna(False).astype(bool)
    if not_iso.any():
        warnings.append(f"{int(not_iso.sum())} date(s) were read as day/month/year. Check them in the table.")
    df["date"] = dates.dt.strftime(DATE_FORMAT).fillna(df["date"].astype("string"))

    unreadable = int((dates.isna() | df["max_2d_mm"].isna()).sum())
    if unreadable:
        warnings.append(f"{unreadable} row(s) have no readable date or result. They are kept but not plotted.")

    if "machine_id" not in df.columns:
        df["machine_id"] = "Unknown"
    df["machine_id"] = df["machine_id"].str.strip().fillna("Unknown") if len(df) else df["machine_id"]
    return _sorted(df), warnings


def _sorted(df):
    order = _parse_dates(df["date"]).sort_values(kind="stable", na_position="last").index
    return df.loc[order].reset_index(drop=True)


def _measurement_keys(df):
    result = pd.to_numeric(df["max_2d_mm"], errors="coerce").round(3)
    return pd.Series(
        list(zip(df["machine_id"].astype(str), df["date"].astype(str), result.astype(str))),
        index=df.index, dtype="object",
    )


def merge_trends(current, new):
    """Add the rows of `new` that `current` lacks. Return (trend, number of rows added).

    A row is the same measurement when machine, date and result (to 0.001 mm) all match.
    """
    known = set(_measurement_keys(current)) if len(current) else set()
    fresh = new.loc[~_measurement_keys(new).isin(known)] if len(new) else new
    if fresh.empty:
        return current, 0
    frames = [f for f in (current, fresh) if not f.empty]
    merged = pd.concat(frames, ignore_index=True)
    ordered = [c for c in COLUMNS if c in merged.columns]
    extras = [c for c in merged.columns if c not in COLUMNS]
    return _sorted(merged[ordered + extras]), len(fresh)


def make_row(metrics, machine_id, operator, notes, tolerance_mm, action_level_mm):
    status = classify(metrics["max_2d"], tolerance_mm, action_level_mm)
    return pd.DataFrame([{
        "date": metrics["date"],
        "machine_id": machine_id.strip(),
        "operator": operator,
        # Six decimals keep a value such as 1.0004 mm on the right side of the limit.
        "max_2d_mm": round(float(metrics["max_2d"]), 6),
        "gantry_iso_mm": round(float(metrics["gantry_3d"]), 6),
        "tolerance_mm": tolerance_mm,
        "action_level_mm": action_level_mm,
        "pass_fail": "PASS" if status == IN_TOLERANCE else "FAIL",
        "bb_size_mm": metrics["bb_size"],
        "n_images": metrics["n_images"],
        "notes": notes,
    }], columns=COLUMNS)


def prepare_for_plot(df, machine_id, tolerance_mm, action_level_mm):
    """Return the plottable rows of one machine, with real dates and a status per row."""
    out = df.loc[df["machine_id"] == machine_id].copy()
    out["date"] = _parse_dates(out["date"])
    out = out.dropna(subset=["date", "max_2d_mm"]).sort_values("date", kind="stable")
    for column in ("operator", "notes"):
        out[column] = out[column].astype("string").fillna("") if column in out.columns else ""
    if "gantry_iso_mm" not in out.columns:
        out["gantry_iso_mm"] = float("nan")
    out["max_2d_mm"] = out["max_2d_mm"].astype(float)
    out["gantry_iso_mm"] = out["gantry_iso_mm"].astype(float)
    out["status"] = [classify(v, tolerance_mm, action_level_mm) for v in out["max_2d_mm"]]
    return out.reset_index(drop=True)


def build_chart(plot_df, tolerance_mm, action_level_mm, show_gantry=True):
    """Trend chart. Point color and shape give the status of the max 2D distance."""
    columns = ["date", "max_2d_mm", "gantry_iso_mm", "status", "operator", "notes"]
    data = plot_df[columns]
    top = max(action_level_mm, data["max_2d_mm"].max())
    if show_gantry and data["gantry_iso_mm"].notna().any():
        top = max(top, data["gantry_iso_mm"].max())
    y_scale = alt.Scale(domain=[0, float(top) * 1.12], nice=False)
    x = alt.X("date:T", title=None, axis=alt.Axis(grid=False, labelOverlap=True))

    series = [SERIES_MAX_2D] + ([SERIES_GANTRY] if show_gantry else [])
    series_color = alt.Color(
        "series:N", title=None,
        scale=alt.Scale(domain=series, range=["#257de0", "#00a888"][:len(series)]),
        legend=alt.Legend(orient="top", symbolType="stroke", labelLimit=300),
    )

    def line(field, name, width):
        return (
            alt.Chart(data.dropna(subset=[field])).transform_calculate(series=f"'{name}'")
            .mark_line(strokeWidth=width, strokeJoin="round")
            .encode(x=x, y=alt.Y(f"{field}:Q", title="mm", scale=y_scale), color=series_color)
        )

    limits = pd.DataFrame({
        "mm": [tolerance_mm, action_level_mm],
        "label": [f"Tolerance {tolerance_mm:g} mm", f"Action level {action_level_mm:g} mm"],
    })
    if tolerance_mm == action_level_mm:
        limits = limits.iloc[[1]]
    rules = alt.Chart(limits).mark_rule(strokeDash=[6, 4], strokeWidth=1.5, color="#808080").encode(
        y=alt.Y("mm:Q", scale=y_scale))
    rule_labels = alt.Chart(limits).mark_text(
        align="left", baseline="bottom", dx=4, dy=-3, color="#808080", fontSize=12,
    ).encode(x=alt.value(0), y=alt.Y("mm:Q", scale=y_scale), text="label:N")

    points = alt.Chart(data).mark_point(filled=True, opacity=1).encode(
        x=x,
        y=alt.Y("max_2d_mm:Q", title="mm", scale=y_scale),
        color=alt.Color(
            "status:N", title=None,
            scale=alt.Scale(domain=STATUS_ORDER, range=["#257de0", "#fbb315", "#dc3c3d"]),
            legend=alt.Legend(orient="bottom", labelLimit=300),
        ),
        shape=alt.Shape(
            "status:N", title=None,
            scale=alt.Scale(domain=STATUS_ORDER, range=["circle", "triangle-up", "diamond"]),
            legend=alt.Legend(orient="bottom", labelLimit=300),
        ),
        size=alt.Size(
            "status:N", legend=None,
            scale=alt.Scale(domain=STATUS_ORDER, range=[50, 130, 170]),
        ),
        tooltip=[
            alt.Tooltip("date:T", title="Date", format="%Y-%m-%d %H:%M"),
            alt.Tooltip("max_2d_mm:Q", title="Max 2D (mm)", format=".3f"),
            alt.Tooltip("gantry_iso_mm:Q", title="Gantry iso Ø (mm)", format=".3f"),
            alt.Tooltip("status:N", title="Status"),
            alt.Tooltip("operator:N", title="Operator"),
            alt.Tooltip("notes:N", title="Notes"),
        ],
    )

    lines = [line("gantry_iso_mm", SERIES_GANTRY, 1.5)] if show_gantry else []
    lines.append(line("max_2d_mm", SERIES_MAX_2D, 2))
    return (
        alt.layer(rules, alt.layer(*lines), points, rule_labels)
        .resolve_scale(color="independent", shape="independent")
        .properties(height=380)
    )
