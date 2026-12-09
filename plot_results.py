import argparse
import csv
import os
from matplotlib.lines import Line2D
import matplotlib.pyplot as plt
import numpy as np

from physics_engine import compute_slant_factor

# Aerospace Telemetry Palette (Obsidian, Slate & Crimson)
BG_BLACK = "#090A0D"
PANEL_BLACK = "#0F1116"
GRID_GRAY = "#1E222B"
SPINE_GRAY = "#323846"
TEXT_PRIMARY = "#ECEEF2"
TEXT_MUTED = "#7E8799"

CRIMSON = "#D92638"
SCARLET = "#FF3B4E"
DEEP_CRIMSON = "#6E121C"
AMBER = "#E8993E"
SLATE_LINE = "#4E5768"

# 12 muted aerospace colors for per-satellite differentiation
SV_PALETTE = [
    "#E63946", "#E8993E", "#4EA8DE", "#52B788",
    "#C77DFF", "#F4A261", "#48CAE4", "#E56B6F",
    "#90BE6D", "#B56576", "#8D99AE", "#F28482",
]


def get_prn_color_map(prns):
    unique_prns = sorted(set(int(p) for p in prns))
    return {
        prn: SV_PALETTE[idx % len(SV_PALETTE)]
        for idx, prn in enumerate(unique_prns)
    }


def apply_dark_red_theme():
    plt.style.use("dark_background")
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.size": 11.5,
        "figure.facecolor": BG_BLACK,
        "axes.facecolor": PANEL_BLACK,
        "axes.edgecolor": SPINE_GRAY,
        "axes.linewidth": 0.9,
        "axes.labelcolor": TEXT_PRIMARY,
        "axes.titlecolor": TEXT_PRIMARY,
        "xtick.color": TEXT_MUTED,
        "ytick.color": TEXT_MUTED,
        "grid.color": GRID_GRAY,
        "grid.linestyle": "-",
        "grid.linewidth": 0.65,
        "legend.facecolor": "#12141B",
        "legend.edgecolor": SPINE_GRAY,
        "legend.labelcolor": TEXT_PRIMARY,
        "legend.fontsize": 10.5,
        "savefig.facecolor": BG_BLACK,
        "savefig.edgecolor": BG_BLACK,
    })


def load_epoch_csv(path="data/epoch_telemetry.csv"):
    hours, lats, lons, active_sats = [], [], [], []
    rx_pdop, calc_pdop, calc_hdop, calc_vdop = [], [], [], []

    with open(path, "r", newline="") as f:
        for row in csv.DictReader(f):
            utc = row["utc_time"]
            h = int(utc[0:2]) + int(utc[2:4]) / 60.0 + float(utc[4:]) / 3600.0
            hours.append(h)
            lats.append(float(row["lat"]) if row.get("lat") else np.nan)
            lons.append(float(row["lon"]) if row.get("lon") else np.nan)
            active_sats.append(int(row["active_sats"]))
            rx_pdop.append(float(row["rx_pdop"]) if row["rx_pdop"] else np.nan)
            calc_pdop.append(float(row["calc_pdop"]) if row["calc_pdop"] else np.nan)
            calc_hdop.append(float(row["calc_hdop"]) if row["calc_hdop"] else np.nan)
            calc_vdop.append(float(row["calc_vdop"]) if row["calc_vdop"] else np.nan)

    return {
        "hours": np.array(hours),
        "lat": np.array(lats),
        "lon": np.array(lons),
        "active_sats": np.array(active_sats),
        "rx_pdop": np.array(rx_pdop),
        "calc_pdop": np.array(calc_pdop),
        "calc_hdop": np.array(calc_hdop),
        "calc_vdop": np.array(calc_vdop),
    }


def load_sat_csv(path="data/satellite_observations.csv"):
    utcs, prns, elevs, azims, cn0s, slants, actives = [], [], [], [], [], [], []

    with open(path, "r", newline="") as f:
        for row in csv.DictReader(f):
            utcs.append(row["utc_time"])
            prns.append(int(row["prn"]))
            elevs.append(float(row["elev_deg"]))
            azims.append(float(row["azim_deg"]))
            cn0s.append(float(row["cn0_dbhz"]))
            slants.append(float(row["slant_factor"]))
            actives.append(int(row["active"]))

    return {
        "utc": np.array(utcs),
        "prn": np.array(prns),
        "elev": np.array(elevs),
        "azim": np.array(azims),
        "cn0": np.array(cn0s),
        "slant": np.array(slants),
        "active": np.array(actives),
    }


def format_station_title(base_title, ep_data, station_name=None):
    valid_lat = ep_data["lat"][~np.isnan(ep_data["lat"])]
    valid_lon = ep_data["lon"][~np.isnan(ep_data["lon"])]
    if len(valid_lat) == 0 or len(valid_lon) == 0:
        return base_title

    lat = float(np.median(valid_lat))
    lon = float(np.median(valid_lon))
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    coords = f"{abs(lat):.2f}°{ns}, {abs(lon):.2f}°{ew}"

    if station_name:
        return f"{base_title} — {station_name} ({coords})"
    return f"{base_title} ({coords})"


def _configure_polar_axes(ax, title):
    ax.set_facecolor(PANEL_BLACK)
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    ax.set_rlabel_position(67.5)
    ax.grid(True, color=GRID_GRAY, linewidth=0.75)
    ax.spines["polar"].set_color(SPINE_GRAY)
    ax.spines["polar"].set_linewidth(1.0)
    ax.set_ylim(0, 90)
    ax.set_yticks([0, 30, 60, 80, 90])
    ax.set_yticklabels(["90°", "60°", "30°", "10° Mask", ""], fontsize=8, color=TEXT_MUTED)
    ax.tick_params(axis="x", colors=TEXT_MUTED, labelsize=8.5)
    ax.set_title(title, pad=22, fontsize=11, fontweight="bold", color=TEXT_PRIMARY)

    mask_theta = np.linspace(0, 2 * np.pi, 360)
    ax.plot(mask_theta, np.full_like(mask_theta, 80.0), color=CRIMSON, linestyle="--", linewidth=0.8, alpha=0.5)


def _split_horizon_breaks(theta, r, max_jump_deg=25.0):
    if len(theta) < 2:
        return theta, r
    dr = np.abs(r[1:] - r[:-1])
    breaks = np.where(dr > max_jump_deg)[0] + 1
    if len(breaks) == 0:
        return theta, r
    return np.insert(theta, breaks, np.nan), np.insert(r, breaks, np.nan)


def plot_skyplot_trails(sat_data, ep_data, out_dir="figures", station_name=None):
    fig = plt.figure(figsize=(8.2, 6.6))
    ax = fig.add_subplot(111, projection="polar")
    title = format_station_title("24-Hour GNSS Orbital Pass Ground Tracks", ep_data, station_name)
    _configure_polar_axes(ax, title)

    color_map = get_prn_color_map(sat_data["prn"])
    for prn, line_color in color_map.items():
        mask = sat_data["prn"] == prn
        theta = np.radians(sat_data["azim"][mask])
        r = 90.0 - sat_data["elev"][mask]
        theta_clean, r_clean = _split_horizon_breaks(theta, r)

        ax.plot(
            theta_clean,
            r_clean,
            color=line_color,
            linewidth=1.15,
            alpha=0.78,
            solid_capstyle="round",
            label=f"G{prn:02d}",
        )
        if len(theta) > 0:
            ax.scatter([theta[-1]], [r[-1]], color=line_color, s=22, zorder=4)

    ax.legend(title="SV PRN", loc="center left", bbox_to_anchor=(1.08, 0.5), frameon=True)
    fig.savefig(os.path.join(out_dir, "skyplot_trails.png"), dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_skyplot_snapshot(sat_data, ep_data, out_dir="figures", station_name=None):
    fig = plt.figure(figsize=(8.2, 6.6))
    ax = fig.add_subplot(111, projection="polar")

    latest_utc = sat_data["utc"][-1]
    snap_mask = sat_data["utc"] == latest_utc
    color_map = get_prn_color_map(sat_data["prn"])

    title = format_station_title(
        f"Instantaneous Constellation Geometry (UTC {latest_utc[:6]})",
        ep_data,
        station_name,
    )
    _configure_polar_axes(ax, title)

    theta_snap = np.radians(sat_data["azim"][snap_mask])
    r_snap = 90.0 - sat_data["elev"][snap_mask]
    prn_snap = sat_data["prn"][snap_mask]
    active_snap = sat_data["active"][snap_mask]
    cn0_snap = sat_data["cn0"][snap_mask]

    legend_handles = []
    for th, rad, prn, is_act, cn0 in zip(theta_snap, r_snap, prn_snap, active_snap, cn0_snap):
        sv_col = color_map[int(prn)] if is_act else PANEL_BLACK
        ax.scatter(
            [th], [rad],
            facecolor=sv_col,
            edgecolor=TEXT_PRIMARY if is_act else TEXT_MUTED,
            s=115 if is_act else 75,
            linewidths=1.3,
            zorder=4,
        )
        tag = f"G{prn:02d}" if is_act else f"G{prn:02d} [masked]"
        ax.annotate(
            tag,
            xy=(th, rad),
            xytext=(9, 7),
            textcoords="offset points",
            fontsize=10.2,
            fontweight="bold" if is_act else "normal",
            color=TEXT_PRIMARY if is_act else TEXT_MUTED,
            zorder=5,
        )
        legend_handles.append(
            Line2D(
                [0], [0], marker="o", color="none",
                markerfacecolor=sv_col,
                markeredgecolor=TEXT_PRIMARY if is_act else TEXT_MUTED,
                markersize=7,
                label=f"G{prn:02d} · {cn0:.0f} dB-Hz",
            )
        )

    ax.legend(handles=legend_handles, title="Tracked SVs", loc="center left", bbox_to_anchor=(1.08, 0.5), frameon=True)
    fig.savefig(os.path.join(out_dir, "skyplot_snapshot.png"), dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_cn0_vs_elevation(sat_data, out_dir="figures"):
    fig, ax = plt.subplots(figsize=(8, 4.8))
    ax.scatter(sat_data["elev"], sat_data["cn0"], s=7, alpha=0.28, color=CRIMSON, edgecolors="none", label="Observed L1 $C/N_0$ Epochs")

    el_grid = np.linspace(1.0, 90.0, 300)
    m_grid = compute_slant_factor(el_grid)
    baseline_cn0 = 49.5 - 2.6 * m_grid
    ax.plot(el_grid, baseline_cn0, color=TEXT_PRIMARY, linewidth=1.8, label=r"Thin-Shell Slant Model: $49.5 - 2.6\,M(E)$ ($h_I = 350\,\mathrm{km}$)")

    ax.axvline(10.0, color=AMBER, linestyle="--", linewidth=1.1, label="10° Elevation Mask")
    ax.set_xlabel("Satellite Elevation Angle $E$ (degrees)")
    ax.set_ylabel("Carrier-to-Noise Density $C/N_0$ (dB-Hz)")
    ax.set_title("L1 Signal Attenuation vs. Elevation Angle & Ionospheric Slant Factor", fontweight="bold")
    ax.set_xlim(0, 90)
    ax.set_ylim(12, 54)
    ax.grid(True)
    ax.legend(loc="lower right")

    fig.savefig(os.path.join(out_dir, "cn0_vs_elevation.png"), dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_dop_timeseries(ep_data, out_dir="figures"):
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 5.8), sharex=True, gridspec_kw={"height_ratios": [3, 1]})

    h = ep_data["hours"]
    rx_pdop = ep_data["rx_pdop"]
    calc_pdop = ep_data["calc_pdop"]
    calc_hdop = ep_data["calc_hdop"]
    calc_vdop = ep_data["calc_vdop"]
    active_sats = ep_data["active_sats"]

    if len(h) > 1 and h[-1] == 0.0:
        h = h[:-1]
        rx_pdop = rx_pdop[:-1]
        calc_pdop = calc_pdop[:-1]
        calc_hdop = calc_hdop[:-1]
        calc_vdop = calc_vdop[:-1]
        active_sats = active_sats[:-1]

    ax1.plot(h, calc_pdop, color=SCARLET, linewidth=1.6, label="Computed PDOP $(H^T H)^{-1}$")
    ax1.plot(h, rx_pdop, color=TEXT_PRIMARY, linestyle="--", linewidth=1.1, alpha=0.85, label="Receiver Reported PDOP")
    ax1.plot(h, calc_vdop, color=AMBER, linewidth=1.15, alpha=0.9, label="Computed VDOP")
    ax1.plot(h, calc_hdop, color=SLATE_LINE, linewidth=1.15, alpha=0.95, label="Computed HDOP")
    ax1.set_ylabel("Dilution of Precision (DOP)")
    ax1.set_ylim(0, max(10.0, float(np.nanpercentile(calc_pdop, 99)) * 1.25))
    ax1.set_title("24-Hour Geometric Dilution of Precision & Active Satellite Telemetry", fontweight="bold")
    ax1.grid(True)
    ax1.legend(loc="upper right", ncol=2)

    ax2.step(h, active_sats, where="post", color=SCARLET, linewidth=1.3)
    ax2.fill_between(h, active_sats, step="post", color=DEEP_CRIMSON, alpha=0.35)
    ax2.set_ylabel("Active SVs")
    ax2.set_xlabel("Time (UTC Hours)")
    ax2.set_xlim(0, 24)
    ax2.set_xticks(range(0, 25, 3))
    ax2.set_yticks(range(int(active_sats.min()), int(active_sats.max()) + 1))
    ax2.grid(True)

    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "dop_timeseries.png"), dpi=300, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    argp = argparse.ArgumentParser(description="Plot GNSS Telemetry Diagnostics")
    argp.add_argument("--station", default=None, help="Optional site label (e.g. 'IISER Mohali')")
    args = argp.parse_args()

    apply_dark_red_theme()
    os.makedirs("figures", exist_ok=True)
    ep_data = load_epoch_csv()
    sat_data = load_sat_csv()

    plot_skyplot_trails(sat_data, ep_data, station_name=args.station)
    plot_skyplot_snapshot(sat_data, ep_data, station_name=args.station)
    plot_cn0_vs_elevation(sat_data)
    plot_dop_timeseries(ep_data)
    print("Saved 4 figures to 'figures/': skyplot_trails.png, skyplot_snapshot.png, cn0_vs_elevation.png, dop_timeseries.png") 