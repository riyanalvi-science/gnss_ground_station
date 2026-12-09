import argparse
import csv
from datetime import datetime, timezone
import glob
import json
import os
from matplotlib.lines import Line2D
import matplotlib.gridspec as gridspec
import matplotlib.pyplot as plt
import numpy as np
import serial

from analyze_session import analyze_session
from nmea_parser import NMEAStreamParser
from nmea_simulator import GNSSConstellationSimulator
from physics_engine import compute_slant_factor, process_epoch
from plot_results import (
    AMBER,
    CRIMSON,
    DEEP_CRIMSON,
    PANEL_BLACK,
    SCARLET,
    TEXT_PRIMARY,
    format_station_title,
    get_prn_color_map,
    load_epoch_csv,
    load_sat_csv,
    plot_cn0_vs_elevation,
    plot_dop_timeseries,
    plot_skyplot_snapshot,
    plot_skyplot_trails,
)

# High-visibility live dashboard colors
LIVE_BG = "#0B0D12"
LIVE_PANEL = "#12161F"
LIVE_GRID = "#2E3545"
LIVE_SPINE = "#525E75"
LIVE_TEXT_DIM = "#B4BED0"
LIVE_HDOP = "#5FA8D3"

EPOCH_FIELDS = [
    "utc_time", "lat", "lon", "alt_m", "fix_mode",
    "active_sats", "total_sats", "rx_pdop", "rx_hdop",
    "rx_vdop", "calc_pdop", "calc_hdop", "calc_vdop",
]

SAT_FIELDS = [
    "utc_time", "prn", "elev_deg", "azim_deg",
    "cn0_dbhz", "slant_factor", "active",
]


def detect_serial_port():
    ports = sorted(glob.glob("/dev/ttyACM*") + glob.glob("/dev/ttyUSB*"))
    return ports[0] if ports else None


def create_session_dir(base_dir="sessions", station_name=None):
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S_UTC")
    tag = f"_{station_name.replace(' ', '_')}" if station_name else ""
    session_dir = os.path.join(base_dir, f"{stamp}{tag}")
    os.makedirs(session_dir, exist_ok=True)
    return session_dir


def apply_high_visibility_theme():
    plt.style.use("dark_background")
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.size": 12.5,
        "figure.facecolor": LIVE_BG,
        "axes.facecolor": LIVE_PANEL,
        "axes.edgecolor": LIVE_SPINE,
        "axes.linewidth": 1.3,
        "axes.labelcolor": TEXT_PRIMARY,
        "axes.titlecolor": TEXT_PRIMARY,
        "xtick.color": LIVE_TEXT_DIM,
        "ytick.color": LIVE_TEXT_DIM,
        "xtick.labelsize": 11.5,
        "ytick.labelsize": 11.5,
        "grid.color": LIVE_GRID,
        "grid.linestyle": "-",
        "grid.linewidth": 0.95,
        "legend.facecolor": "#161B26",
        "legend.edgecolor": LIVE_SPINE,
        "legend.labelcolor": TEXT_PRIMARY,
        "legend.fontsize": 10.5,
    })


def configure_live_polar(ax, title):
    ax.set_facecolor(LIVE_PANEL)
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    ax.set_rlabel_position(67.5)
    ax.grid(True, color=LIVE_GRID, linewidth=1.0)
    ax.spines["polar"].set_color(LIVE_SPINE)
    ax.spines["polar"].set_linewidth(1.3)
    ax.set_ylim(0, 90)
    ax.set_yticks([0, 30, 60, 80, 90])
    ax.set_yticklabels(["90°", "60°", "30°", "10° Mask", ""], fontsize=11, fontweight="bold", color=LIVE_TEXT_DIM)
    ax.tick_params(axis="x", colors=TEXT_PRIMARY, labelsize=12, pad=8)
    ax.set_title(title, pad=24, fontsize=14.5, fontweight="bold", color=TEXT_PRIMARY)

    mask_theta = np.linspace(0, 2 * np.pi, 360)
    ax.plot(mask_theta, np.full_like(mask_theta, 80.0), color=SCARLET, linestyle="--", linewidth=1.4, alpha=0.85)


class LiveTelemetryDashboard:
    def __init__(self, station_name=None, initial_prn=None):
        apply_high_visibility_theme()
        plt.ion()
        self.station_name = station_name
        self.selected_prn = initial_prn
        self.visible_prns = []
        self.last_processed = None

        self.fig = plt.figure(figsize=(17.5, 9.6))
        self.fig.subplots_adjust(left=0.05, right=0.96, top=0.92, bottom=0.08)
        gs = gridspec.GridSpec(2, 2, figure=self.fig, width_ratios=[1.1, 1.2], hspace=0.36, wspace=0.24)

        self.ax_sky = self.fig.add_subplot(gs[:, 0], projection="polar")
        self.ax_cn0 = self.fig.add_subplot(gs[0, 1])
        self.ax_bottom = self.fig.add_subplot(gs[1, 1])
        self.ax_bottom_twin = None

        self.color_map = {}
        self.sv_trails = {}
        self.sv_history = {}
        self.ep_idx = []
        self.calc_pdop = []
        self.calc_hdop = []
        self.calc_vdop = []
        self.active_sats = []
        self.hist_elev = []
        self.hist_cn0 = []

        self.el_grid = np.linspace(1.0, 90.0, 200)
        self.baseline_cn0 = 49.5 - 2.6 * compute_slant_factor(self.el_grid)

        self.fig.canvas.mpl_connect("pick_event", self._on_pick)
        self.fig.canvas.mpl_connect("button_press_event", self._on_click)
        self.fig.canvas.mpl_connect("key_press_event", self._on_key)

    def _on_pick(self, event):
        gid = event.artist.get_gid()
        if gid and gid.startswith("prn:"):
            prn = int(gid.split(":")[1])
            self.selected_prn = None if self.selected_prn == prn else prn
            if self.last_processed is not None:
                self._render(self.last_processed)

    def _on_click(self, event):
        # Double-click anywhere on the skyplot to clear single-SV focus
        if event.dblclick and event.inaxes == self.ax_sky and self.selected_prn is not None:
            self.selected_prn = None
            if self.last_processed is not None:
                self._render(self.last_processed)

    def _on_key(self, event):
        if event.key in ("0", "escape"):
            self.selected_prn = None
        elif event.key in ("right", "left") and self.visible_prns:
            if self.selected_prn not in self.visible_prns:
                self.selected_prn = self.visible_prns[0]
            else:
                idx = self.visible_prns.index(self.selected_prn)
                step = 1 if event.key == "right" else -1
                self.selected_prn = self.visible_prns[(idx + step) % len(self.visible_prns)]
        else:
            return

        if self.last_processed is not None:
            self._render(self.last_processed)

    def update(self, processed):
        if not plt.fignum_exists(self.fig.number):
            raise KeyboardInterrupt

        sats = processed["satellites"]
        if not sats:
            return

        self.last_processed = processed
        current_ep = len(self.ep_idx) + 1
        self.visible_prns = sorted(s["prn"] for s in sats)

        for s in sats:
            prn = s["prn"]
            if prn not in self.color_map:
                self.color_map = get_prn_color_map(list(self.color_map.keys()) + [prn])
            self.hist_elev.append(s["elev"])
            self.hist_cn0.append(s["cn0"])

            th = np.radians(s["azim"])
            rad = 90.0 - s["elev"]
            trail = self.sv_trails.setdefault(prn, [])
            if trail and abs(rad - trail[-1][1]) > 25.0:
                trail.clear()
            trail.append((th, rad))
            if len(trail) > 120:
                self.sv_trails[prn] = trail[-120:]

            sv_hist = self.sv_history.setdefault(prn, {"ep": [], "elev": [], "azim": [], "cn0": [], "slant": []})
            sv_hist["ep"].append(current_ep)
            sv_hist["elev"].append(s["elev"])
            sv_hist["azim"].append(s["azim"])
            sv_hist["cn0"].append(s["cn0"])
            sv_hist["slant"].append(s["slant_factor"])
            if len(sv_hist["ep"]) > 600:
                for k in sv_hist:
                    sv_hist[k] = sv_hist[k][-600:]

        if len(self.hist_elev) > 3000:
            self.hist_elev = self.hist_elev[-3000:]
            self.hist_cn0 = self.hist_cn0[-3000:]

        calc = processed["computed_dop"]
        self.ep_idx.append(current_ep)
        self.calc_pdop.append(calc.get("pdop") if calc.get("pdop") is not None else np.nan)
        self.calc_hdop.append(calc.get("hdop") if calc.get("hdop") is not None else np.nan)
        self.calc_vdop.append(calc.get("vdop") if calc.get("vdop") is not None else np.nan)
        self.active_sats.append(sum(1 for s in sats if s["active"]))

        self._render(processed)
        plt.pause(0.05)

    def _render(self, processed):
        sats = processed["satellites"]
        focus_prn = self.selected_prn

        # --- Panel 1 (Left): Polar Skyplot (All SVs or Single-SV Lock) ---
        self.ax_sky.clear()
        ep_stub = {
            "lat": np.array([processed["lat"] if processed.get("lat") is not None else np.nan]),
            "lon": np.array([processed["lon"] if processed.get("lon") is not None else np.nan]),
        }
        mode_tag = f"Focus: G{focus_prn:02d}" if focus_prn is not None else "All SVs"
        title = format_station_title(
            f"Live Skyplot [{mode_tag}] (UTC {processed['utc_time'][:6]})",
            ep_stub,
            self.station_name,
        )
        configure_live_polar(self.ax_sky, title)

        legend_handles = []
        for s in sorted(sats, key=lambda item: item["prn"]):
            prn = s["prn"]
            th = np.radians(s["azim"])
            rad = 90.0 - s["elev"]
            is_act = s["active"]
            is_focused = (focus_prn is None) or (prn == focus_prn)
            sv_col = self.color_map[prn] if is_act else PANEL_BLACK

            trail = self.sv_trails.get(prn, [])
            if len(trail) > 1 and is_focused:
                t_th, t_rad = zip(*trail)
                self.ax_sky.plot(
                    t_th, t_rad,
                    color=self.color_map[prn],
                    linewidth=2.6 if focus_prn == prn else 2.0,
                    alpha=0.85 if focus_prn == prn else (0.55 if is_act else 0.25),
                    zorder=3,
                )

            pt = self.ax_sky.scatter(
                [th], [rad],
                facecolor=sv_col,
                edgecolor=TEXT_PRIMARY if (is_act and is_focused) else LIVE_TEXT_DIM,
                s=(250 if focus_prn == prn else 185) if is_focused else 75,
                linewidths=2.2 if focus_prn == prn else 1.5,
                alpha=1.0 if is_focused else 0.22,
                zorder=5 if focus_prn == prn else 4,
                picker=True,
            )
            pt.set_gid(f"prn:{prn}")

            if is_focused:
                if focus_prn == prn:
                    tag = f"G{prn:02d} · El {s['elev']:.1f}° · Az {s['azim']:.1f}° · {s['cn0']:.1f} dB-Hz"
                else:
                    tag = f"G{prn:02d}" if is_act else f"G{prn:02d} [masked]"
                self.ax_sky.annotate(
                    tag, xy=(th, rad), xytext=(11, 8),
                    textcoords="offset points", fontsize=11.5,
                    fontweight="bold",
                    color=TEXT_PRIMARY if is_act else LIVE_TEXT_DIM,
                    bbox=dict(boxstyle="round,pad=0.25", facecolor=LIVE_BG, edgecolor=self.color_map[prn] if focus_prn == prn else "none", alpha=0.88),
                    zorder=6,
                )

            handle = Line2D(
                [0], [0], marker="o", color="none",
                markerfacecolor=sv_col,
                markeredgecolor=TEXT_PRIMARY if is_act else LIVE_TEXT_DIM,
                markersize=9,
                alpha=1.0 if is_focused else 0.35,
                label=f"{'▶ ' if focus_prn == prn else ''}G{prn:02d} · {s['cn0']:.0f} dB-Hz",
            )
            handle.set_gid(f"prn:{prn}")
            legend_handles.append(handle)

        leg_sky = self.ax_sky.legend(
            handles=legend_handles,
            title="Click SV to Focus (0/Esc: All)",
            loc="lower left",
            bbox_to_anchor=(-0.09, -0.08),
            ncol=2,
            frameon=True,
            fontsize=10.2,
        )
        leg_sky.get_title().set_fontsize(10.8)
        leg_sky.get_title().set_fontweight("bold")
        for leg_handle in leg_sky.legend_handles:
            leg_handle.set_picker(True)

        # --- Panel 2 (Top Right): C/N0 vs Elevation ---
        self.ax_cn0.clear()
        self.ax_cn0.plot(self.el_grid, self.baseline_cn0, color=TEXT_PRIMARY, linewidth=2.3, label="Thin-Shell Slant Model")
        self.ax_cn0.axvline(10.0, color=AMBER, linestyle="--", linewidth=1.7, label="10° Mask")

        if focus_prn is not None and focus_prn in self.sv_history:
            sv_h = self.sv_history[focus_prn]
            sv_col = self.color_map.get(focus_prn, SCARLET)
            self.ax_cn0.plot(sv_h["elev"], sv_h["cn0"], color=sv_col, linewidth=2.4, alpha=0.85, label=f"G{focus_prn:02d} Pass Trajectory")
            self.ax_cn0.scatter([sv_h["elev"][-1]], [sv_h["cn0"][-1]], s=120, color=sv_col, edgecolor=TEXT_PRIMARY, linewidth=1.6, zorder=5, label=f"G{focus_prn:02d} Now")
            self.ax_cn0.set_title(f"G{focus_prn:02d} $C/N_0$ vs. Elevation (Slant M={sv_h['slant'][-1]:.2f})", fontsize=14.5, fontweight="bold")
        else:
            self.ax_cn0.scatter(self.hist_elev, self.hist_cn0, s=22, alpha=0.45, color=CRIMSON, edgecolors="none", label="Observed $C/N_0$")
            self.ax_cn0.scatter(
                [s["elev"] for s in sats],
                [s["cn0"] for s in sats],
                s=85, color=SCARLET, edgecolor=TEXT_PRIMARY, linewidth=1.3, zorder=4, label="Current Epoch",
            )
            self.ax_cn0.set_title("Live $C/N_0$ vs. Elevation Angle (All SVs)", fontsize=14.5, fontweight="bold")

        self.ax_cn0.set_xlabel("Elevation Angle $E$ (deg)", fontsize=12.5, fontweight="bold")
        self.ax_cn0.set_ylabel("$C/N_0$ (dB-Hz)", fontsize=12.5, fontweight="bold")
        self.ax_cn0.set_xlim(0, 90)
        self.ax_cn0.set_ylim(12, 54)
        self.ax_cn0.grid(True)
        self.ax_cn0.legend(loc="lower right", ncol=2, fontsize=10.2)

        # --- Panel 3 (Bottom Right): Constellation DOP OR Single-SV Time Series ---
        if self.ax_bottom_twin is not None:
            self.ax_bottom_twin.remove()
            self.ax_bottom_twin = None
        self.ax_bottom.clear()

        if focus_prn is not None and focus_prn in self.sv_history:
            sv_h = self.sv_history[focus_prn]
            sv_col = self.color_map.get(focus_prn, SCARLET)
            l1 = self.ax_bottom.plot(sv_h["ep"], sv_h["cn0"], color=sv_col, linewidth=2.5, label=f"G{focus_prn:02d} C/N₀ (dB-Hz)")
            self.ax_bottom.set_ylabel("$C/N_0$ (dB-Hz)", fontsize=12.5, fontweight="bold", color=sv_col)
            self.ax_bottom.set_ylim(15, 55)
            self.ax_bottom.set_xlabel("Logged Epoch #", fontsize=12.5, fontweight="bold")
            self.ax_bottom.grid(True)

            self.ax_bottom_twin = self.ax_bottom.twinx()
            l2 = self.ax_bottom_twin.plot(sv_h["ep"], sv_h["elev"], color=LIVE_HDOP, linestyle="--", linewidth=2.2, label=f"G{focus_prn:02d} Elevation (°)")
            self.ax_bottom_twin.set_ylabel("Elevation (°)", fontsize=12.5, fontweight="bold", color=LIVE_HDOP)
            self.ax_bottom_twin.set_ylim(0, 90)
            self.ax_bottom_twin.tick_params(axis="y", colors=LIVE_HDOP, labelsize=11.5)

            status = "TRACKING" if sv_h["elev"][-1] >= 10.0 else "BELOW 10° MASK"
            self.ax_bottom.set_title(f"G{focus_prn:02d} Live Telemetry [{status}]", fontsize=14.5, fontweight="bold")
            lines = l1 + l2
            self.ax_bottom.legend(lines, [l.get_label() for l in lines], loc="upper right", ncol=2, fontsize=10.5)
        else:
            self.ax_bottom.plot(self.ep_idx, self.calc_pdop, color=SCARLET, linewidth=2.5, label="PDOP")
            self.ax_bottom.plot(self.ep_idx, self.calc_vdop, color=AMBER, linewidth=2.0, label="VDOP")
            self.ax_bottom.plot(self.ep_idx, self.calc_hdop, color=LIVE_HDOP, linewidth=2.0, label="HDOP")
            self.ax_bottom.fill_between(self.ep_idx, 0, [v * 0.25 for v in self.active_sats], color=DEEP_CRIMSON, alpha=0.35)
            self.ax_bottom.set_title(f"Live Geometric DOP (Active SVs: {self.active_sats[-1]})", fontsize=14.5, fontweight="bold")
            self.ax_bottom.set_xlabel("Logged Epoch #", fontsize=12.5, fontweight="bold")
            self.ax_bottom.set_ylabel("Dilution of Precision", fontsize=12.5, fontweight="bold")
            valid_pdop = [v for v in self.calc_pdop if not np.isnan(v)]
            ymax = max(8.0, (max(valid_pdop) * 1.2) if valid_pdop else 8.0)
            self.ax_bottom.set_ylim(0, ymax)
            self.ax_bottom.grid(True)
            self.ax_bottom.legend(loc="upper right", ncol=3, fontsize=11)

        self.fig.canvas.draw_idle()


def write_processed_epoch(processed, epoch_writer, sat_writer):
    sats = processed["satellites"]
    active_count = sum(1 for s in sats if s["active"])
    rx = processed["rx_dop"]
    calc = processed["computed_dop"]

    epoch_writer.writerow({
        "utc_time": processed["utc_time"],
        "lat": processed.get("lat"),
        "lon": processed.get("lon"),
        "alt_m": processed.get("alt_m"),
        "fix_mode": processed["fix_mode"],
        "active_sats": active_count,
        "total_sats": len(sats),
        "rx_pdop": rx.get("pdop"),
        "rx_hdop": rx.get("hdop"),
        "rx_vdop": rx.get("vdop"),
        "calc_pdop": calc.get("pdop"),
        "calc_hdop": calc.get("hdop"),
        "calc_vdop": calc.get("vdop"),
    })

    for s in sats:
        sat_writer.writerow({
            "utc_time": processed["utc_time"],
            "prn": s["prn"],
            "elev_deg": s["elev"],
            "azim_deg": s["azim"],
            "cn0_dbhz": s["cn0"],
            "slant_factor": s["slant_factor"],
            "active": int(s["active"]),
        })


def finalize_session(session_dir, mode, station_name=None):
    epoch_path = os.path.join(session_dir, "epoch_telemetry.csv")
    sat_path = os.path.join(session_dir, "satellite_observations.csv")

    ep_data = load_epoch_csv(epoch_path)
    sat_data = load_sat_csv(sat_path)

    if len(ep_data["hours"]) == 0:
        print("No complete epochs recorded; skipping plot generation.")
        return

    from plot_results import apply_dark_red_theme
    apply_dark_red_theme()
    plot_skyplot_trails(sat_data, ep_data, out_dir=session_dir, station_name=station_name)
    plot_skyplot_snapshot(sat_data, ep_data, out_dir=session_dir, station_name=station_name)
    plot_cn0_vs_elevation(sat_data, out_dir=session_dir)
    plot_dop_timeseries(ep_data, out_dir=session_dir)

    summary = {
        "session_directory": session_dir,
        "mode": mode,
        "station": station_name,
        "total_epochs": int(len(ep_data["hours"])),
        "unique_prns_observed": sorted(int(p) for p in set(sat_data["prn"])),
        "median_lat_deg": round(float(np.nanmedian(ep_data["lat"])), 6),
        "median_lon_deg": round(float(np.nanmedian(ep_data["lon"])), 6),
        "mean_active_sats": round(float(np.nanmean(ep_data["active_sats"])), 2),
        "mean_computed_pdop": round(float(np.nanmean(ep_data["calc_pdop"])), 3),
        "min_computed_pdop": round(float(np.nanmin(ep_data["calc_pdop"])), 3),
        "mean_cn0_dbhz": round(float(np.nanmean(sat_data["cn0"])), 2),
    }

    summary_path = os.path.join(session_dir, "session_summary.json")
    with open(summary_path, "w") as jf:
        json.dump(summary, jf, indent=2)

    print(f"\nSession complete -> {session_dir}/")
    print("  - epoch_telemetry.csv & satellite_observations.csv")
    print("  - session_summary.json")
    print("  - skyplot_trails.png, skyplot_snapshot.png, cn0_vs_elevation.png, dop_timeseries.png")
    analyze_session(session_dir)

def run_simulation(session_dir, duration_sec=86400, step_sec=60, live_display=None):
    epoch_path = os.path.join(session_dir, "epoch_telemetry.csv")
    sat_path = os.path.join(session_dir, "satellite_observations.csv")

    sim = GNSSConstellationSimulator(seed=42)
    parser = NMEAStreamParser()

    with open(epoch_path, "w", newline="") as ef, open(sat_path, "w", newline="") as sf:
        epoch_writer = csv.DictWriter(ef, fieldnames=EPOCH_FIELDS)
        sat_writer = csv.DictWriter(sf, fieldnames=SAT_FIELDS)
        epoch_writer.writeheader()
        sat_writer.writeheader()

        try:
            for t in range(0, duration_sec + step_sec, step_sec):
                for line in sim.generate_epoch_sentences(t):
                    raw_epoch = parser.feed_line(line)
                    if raw_epoch is not None:
                        processed = process_epoch(raw_epoch)
                        write_processed_epoch(processed, epoch_writer, sat_writer)
                        if live_display is not None:
                            live_display.update(processed)
        except KeyboardInterrupt:
            print("\nShutting down simulation & generating scientific archive...")


def run_serial(session_dir, port="/dev/ttyACM0", baud=9600, live_display=None):
    epoch_path = os.path.join(session_dir, "epoch_telemetry.csv")
    sat_path = os.path.join(session_dir, "satellite_observations.csv")

    parser = NMEAStreamParser()
    print(f"Listening on {port} at {baud} baud (close window or Ctrl+C to finish session)...")

    with serial.Serial(port, baud, timeout=0.25) as ser, \
         open(epoch_path, "w", newline="") as ef, \
         open(sat_path, "w", newline="") as sf:
        epoch_writer = csv.DictWriter(ef, fieldnames=EPOCH_FIELDS)
        sat_writer = csv.DictWriter(sf, fieldnames=SAT_FIELDS)
        epoch_writer.writeheader()
        sat_writer.writeheader()

        try:
            while True:
                if live_display is not None and not plt.fignum_exists(live_display.fig.number):
                    raise KeyboardInterrupt
                line = ser.readline().decode("ascii", errors="ignore").strip()
                if not line:
                    continue
                raw_epoch = parser.feed_line(line)
                if raw_epoch is not None:
                    processed = process_epoch(raw_epoch)
                    write_processed_epoch(processed, epoch_writer, sat_writer)
                    ef.flush()
                    sf.flush()
                    if live_display is not None:
                        live_display.update(processed)
        except KeyboardInterrupt:
            print("\nShutting down receiver & generating scientific archive...")


if __name__ == "__main__":
    argp = argparse.ArgumentParser(description="GNSS L1 Telemetry Acquisition & Diagnostics")
    argp.add_argument("--mode", choices=["auto", "sim", "serial"], default="auto")
    argp.add_argument("--port", default=None)
    argp.add_argument("--baud", type=int, default=9600)
    argp.add_argument("--duration", type=int, default=86400)
    argp.add_argument("--step", type=int, default=300)
    argp.add_argument("--prn", type=int, default=None, help="Start focused on a single PRN (e.g. --prn 2)")
    argp.add_argument("--no-live", action="store_true", help="Disable real-time dashboard window")
    argp.add_argument("--station", default=None, help="Optional site label (e.g. 'Guwahati')")
    args = argp.parse_args()

    mode = args.mode
    port = args.port or detect_serial_port()

    if mode == "auto":
        if port:
            mode = "serial"
        else:
            print("No ESP32-C3 USB receiver detected on /dev/ttyACM* or /dev/ttyUSB* — launching live simulator.")
            mode = "sim"
    elif mode == "serial" and not port:
        raise SystemExit("Error: --mode serial requested, but no USB serial port was found.")

    session_dir = create_session_dir(station_name=args.station)
    display = None if args.no_live else LiveTelemetryDashboard(station_name=args.station, initial_prn=args.prn)

    if mode == "sim":
        run_simulation(session_dir, duration_sec=args.duration, step_sec=args.step, live_display=display)
    else:
        run_serial(session_dir, port=port, baud=args.baud, live_display=display)

    finalize_session(session_dir, mode=mode, station_name=args.station)