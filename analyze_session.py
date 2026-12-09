import argparse
import csv
import glob
import json
import os
import numpy as np

from physics_engine import compute_slant_factor
from plot_results import load_epoch_csv, load_sat_csv


def find_latest_session(base_dir="sessions"):
    if not os.path.isdir(base_dir):
        raise SystemExit(f"No '{base_dir}/' directory found. Run data_logger.py first.")
    folders = sorted(
        d for d in glob.glob(os.path.join(base_dir, "*"))
        if os.path.isdir(d) and os.path.exists(os.path.join(d, "epoch_telemetry.csv"))
    )
    if not folders:
        raise SystemExit(f"No recorded sessions found inside '{base_dir}/'.")
    return folders[-1]


def classify_dop(pdop_val):
    if np.isnan(pdop_val):
        return "No Fix"
    if pdop_val <= 2.0:
        return "Ideal / Excellent"
    if pdop_val <= 5.0:
        return "Good"
    if pdop_val <= 10.0:
        return "Moderate"
    if pdop_val <= 20.0:
        return "Fair (Degraded Geometry)"
    return "Poor (Near-Coplanar SVs)"


def load_fix_modes(epoch_path):
    modes = []
    with open(epoch_path, newline="") as f:
        for row in csv.DictReader(f):
            val = row.get("fix_mode", "")
            modes.append(int(float(val)) if val not in ("", None, "None") else 1)
    return np.array(modes, dtype=int)


def analyze_session(session_dir):
    epoch_path = os.path.join(session_dir, "epoch_telemetry.csv")
    sat_path = os.path.join(session_dir, "satellite_observations.csv")
    summary_path = os.path.join(session_dir, "session_summary.json")

    ep = load_epoch_csv(epoch_path)
    sat = load_sat_csv(sat_path)
    fix_modes = load_fix_modes(epoch_path)

    meta = {}
    if os.path.exists(summary_path):
        with open(summary_path) as jf:
            meta = json.load(jf)

    n_epochs = len(ep["hours"])
    if n_epochs == 0:
        print(f"Session '{session_dir}' has 0 logged epochs.")
        return

    # --- 1. Orbital Coverage & Skyplot Trails Analysis ---
    unique_prns = sorted(int(p) for p in np.unique(sat["prn"]))
    elev_all = sat["elev"]
    azim_all = sat["azim"]
    active_mask = sat["active"] == 1

    act_az = azim_all[active_mask]
    total_act = max(len(act_az), 1)
    q_ne = 100.0 * np.sum((act_az >= 0) & (act_az < 90)) / total_act
    q_se = 100.0 * np.sum((act_az >= 90) & (act_az < 180)) / total_act
    q_sw = 100.0 * np.sum((act_az >= 180) & (act_az < 270)) / total_act
    q_nw = 100.0 * np.sum((act_az >= 270) & (act_az < 360)) / total_act

    # --- 2. Instantaneous Geometry & Fix Stability (Snapshot) ---
    pct_3d_fix = 100.0 * np.sum(fix_modes == 3) / n_epochs
    pct_2d_fix = 100.0 * np.sum(fix_modes == 2) / n_epochs
    pct_no_fix = 100.0 * np.sum(fix_modes <= 1) / n_epochs
    mean_sats = float(np.nanmean(ep["active_sats"]))
    min_sats = int(np.nanmin(ep["active_sats"]))
    max_sats = int(np.nanmax(ep["active_sats"]))

    # --- 3. Signal Propagation & C/N0 vs. Elevation Analysis ---
    cn0_all = sat["cn0"]
    slant_all = compute_slant_factor(elev_all)
    model_cn0 = 49.5 - 2.6 * slant_all
    residuals = cn0_all - model_cn0

    rmse_cn0 = float(np.sqrt(np.nanmean(residuals ** 2)))
    bias_cn0 = float(np.nanmean(residuals))

    low_el = (elev_all >= 10.0) & (elev_all < 30.0)
    mid_el = (elev_all >= 30.0) & (elev_all < 60.0)
    high_el = elev_all >= 60.0
    masked_el = elev_all < 10.0

    mean_cn0_low = float(np.nanmean(cn0_all[low_el])) if np.any(low_el) else np.nan
    mean_cn0_mid = float(np.nanmean(cn0_all[mid_el])) if np.any(mid_el) else np.nan
    mean_cn0_high = float(np.nanmean(cn0_all[high_el])) if np.any(high_el) else np.nan
    mean_cn0_masked = float(np.nanmean(cn0_all[masked_el])) if np.any(masked_el) else np.nan

    # --- 4. Geometric DOP & Least-Squares Verification ---
    c_pdop = ep["calc_pdop"]
    c_hdop = ep["calc_hdop"]
    c_vdop = ep["calc_vdop"]
    r_pdop = ep["rx_pdop"]

    mean_pdop = float(np.nanmean(c_pdop))
    med_pdop = float(np.nanmedian(c_pdop))
    min_pdop = float(np.nanmin(c_pdop))
    max_pdop = float(np.nanmax(c_pdop))
    mean_hdop = float(np.nanmean(c_hdop))
    mean_vdop = float(np.nanmean(c_vdop))
    vh_ratio = mean_vdop / mean_hdop if mean_hdop > 0 else np.nan

    dop_diff = np.abs(c_pdop - r_pdop)
    valid_diff = dop_diff[~np.isnan(dop_diff)]
    max_dop_discrepancy = float(np.max(valid_diff)) if len(valid_diff) else 0.0
    mean_dop_discrepancy = float(np.mean(valid_diff)) if len(valid_diff) else 0.0

    # --- 5. Per-Satellite Pass Table ---
    sv_rows = []
    for prn in unique_prns:
        idx = sat["prn"] == prn
        p_el = elev_all[idx]
        p_az = azim_all[idx]
        p_cn0 = cn0_all[idx]
        p_res = residuals[idx]
        p_act = active_mask[idx]
        sv_rows.append({
            "prn": f"G{prn:02d}",
            "epochs_seen": int(np.sum(idx)),
            "active_epochs": int(np.sum(p_act)),
            "min_elev_deg": round(float(np.min(p_el)), 1),
            "max_elev_deg": round(float(np.max(p_el)), 1),
            "azim_span_deg": round(float(np.ptp(p_az)), 1),
            "mean_cn0_dbhz": round(float(np.mean(p_cn0)), 2),
            "model_residual_db": round(float(np.mean(p_res)), 2),
        })

    per_sv_csv = os.path.join(session_dir, "per_satellite_summary.csv")
    with open(per_sv_csv, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(sv_rows[0].keys()))
        writer.writeheader()
        writer.writerows(sv_rows)

    # --- Build Structured Scientific Report ---
    lat_med = float(np.nanmedian(ep["lat"]))
    lon_med = float(np.nanmedian(ep["lon"]))
    alt_med = float(np.nanmedian(ep["alt_m"])) if "alt_m" in ep else np.nan
    alt_str = f"{alt_med:.1f} m" if not np.isnan(alt_med) else "N/A"

    report_lines = [
        "# Post-Run GNSS L1 Scientific Diagnostic Report",
        f"- **Session Folder:** `{session_dir}`",
        f"- **Acquisition Mode:** `{meta.get('mode', 'unknown')}` | **Station:** `{meta.get('station') or 'Unspecified'}`",
        f"- **Receiver Coordinates (Median):** `{lat_med:.5f}° N, {lon_med:.5f}° E, {alt_str}`",
        f"- **Logged Epochs:** `{n_epochs}` | **Unique Space Vehicles Observed:** `{len(unique_prns)}` ({', '.join(r['prn'] for r in sv_rows)})",
        "",
        "## 1. Skyplot Orbital Ground Tracks (`skyplot_trails.png`)",
        f"- **Elevation Envelope:** Observed satellites spanned `{np.min(elev_all):.1f}°` to `{np.max(elev_all):.1f}°` elevation.",
        f"- **Azimuthal Sky Distribution (Active SVs):** NE `{q_ne:.1f}%` | SE `{q_se:.1f}%` | SW `{q_sw:.1f}%` | NW `{q_nw:.1f}%`.",
        f"- **Geometric Interpretation:** {'Balanced 4-quadrant sky coverage minimizes horizontal position error.' if min(q_ne, q_se, q_sw, q_nw) >= 12.0 else 'Asymmetric sky distribution detected (one or more quadrants under-populated, elevating HDOP/VDOP).'}",
        "",
        "## 2. Constellation Geometry & Fix Availability (`skyplot_snapshot.png`)",
        f"- **Solution Availability:** 3D Fix `{pct_3d_fix:.1f}%` | 2D Fix `{pct_2d_fix:.1f}%` | No Fix `{pct_no_fix:.1f}%`.",
        f"- **Active Tracked Satellites (≥ 10° Mask):** Mean `{mean_sats:.2f}` SVs (Min `{min_sats}`, Max `{max_sats}`).",
        "",
        "## 3. Signal Attenuation & Ionospheric Slant Model (`cn0_vs_elevation.png`)",
        "- **Elevation Band $C/N_0$ Profile:**",
        f"  - Masked (`< 10°`): `{mean_cn0_masked:.2f} dB-Hz`",
        f"  - Low Elevation (`10°–30°`): `{mean_cn0_low:.2f} dB-Hz`",
        f"  - Mid Elevation (`30°–60°`): `{mean_cn0_mid:.2f} dB-Hz`",
        f"  - High Elevation (`≥ 60°`): `{mean_cn0_high:.2f} dB-Hz`",
        f"- **Thin-Shell Slant Model Fit ($h_I = 350\\text{{ km}}$):** Mean residual bias `{bias_cn0:+.2f} dB`, RMSE `{rmse_cn0:.2f} dB`.",
        f"- **RF Environment Diagnosis:** {'Signal-to-noise profile closely follows theoretical atmospheric slant attenuation.' if rmse_cn0 < 2.0 else 'Elevated C/N0 scatter (> 2 dB RMSE) indicates multipath reflections, local obstruction, or antenna gain roll-off.'}",
        "",
        "## 4. Dilution of Precision & Least-Squares Validation (`dop_timeseries.png`)",
        f"- **Computed PDOP:** Mean `{mean_pdop:.3f}` | Median `{med_pdop:.3f}` | Best `{min_pdop:.3f}` | Worst `{max_pdop:.3f}` — **{classify_dop(mean_pdop)}**",
        f"- **Horizontal vs. Vertical Precision:** Mean HDOP `{mean_hdop:.3f}`, Mean VDOP `{mean_vdop:.3f}` (VDOP/HDOP ratio = `{vh_ratio:.2f}x`, reflecting unilateral upper-hemisphere visibility).",
        f"- **Engine Cross-Check (`physics_engine.py` vs. NMEA `$GPGSA`):** Mean |ΔPDOP| = `{mean_dop_discrepancy:.4f}` (Max = `{max_dop_discrepancy:.4f}`).",
        "",
        "## 5. Per-Satellite Pass Breakdown (`per_satellite_summary.csv`)",
        "| PRN | Seen Epochs | Active Epochs | Min El (°) | Max El (°) | Az Span (°) | Mean C/N₀ (dB-Hz) | Slant Residual (dB) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for r in sv_rows:
        report_lines.append(
            f"| {r['prn']} | {r['epochs_seen']} | {r['active_epochs']} | "
            f"{r['min_elev_deg']:.1f} | {r['max_elev_deg']:.1f} | {r['azim_span_deg']:.1f} | "
            f"{r['mean_cn0_dbhz']:.2f} | {r['model_residual_db']:+.2f} |"
        )

    report_text = "\n".join(report_lines) + "\n"
    report_path = os.path.join(session_dir, "post_run_analysis.md")
    with open(report_path, "w") as rf:
        rf.write(report_text)

    print("\n" + "=" * 72)
    print(report_text)
    print("=" * 72)
    print(f"Saved scientific report -> {report_path}")
    print(f"Saved per-SV metrics   -> {per_sv_csv}")


if __name__ == "__main__":
    argp = argparse.ArgumentParser(description="Automated Post-Run Scientific Analysis for GNSS Sessions")
    argp.add_argument("--session", default=None, help="Path to a specific session folder (defaults to latest in sessions/)")
    args = argp.parse_args()

    target_dir = args.session or find_latest_session()
    analyze_session(target_dir) 