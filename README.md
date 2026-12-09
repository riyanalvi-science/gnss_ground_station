# GNSS L1 Ground Station & Telemetry Diagnostics Pipeline

A real-time GNSS L1 telemetry acquisition, interactive skyplot visualization, and post-run scientific diagnostics pipeline built in Python. Designed to interface with an **ESP32-C3** serial GNSS receiver over NMEA 0183—with a built-in orbital constellation simulator for offline testing and validation.

![Live GNSS Telemetry Dashboard](docs/dashboard_preview.png)

---

## Key Features

- **Dual-Mode Telemetry Acquisition (`data_logger.py`):** Automatically detects connected USB serial receivers (`/dev/ttyACM*` or `/dev/ttyUSB*`) at 9600 baud or seamlessly falls back to a synthetic GNSS constellation simulator (`nmea_simulator.py`).
- **NMEA 0183 Stream Parser (`nmea_parser.py`):** Checksum-validated, epoch-synchronized decoding of `$GPGGA`, `$GPGSA`, `$GPGSV`, and `$GPRMC` sentences.
- **Independent Physics & Geometry Engine (`physics_engine.py`):**
  - Thin-shell ionospheric slant factor modeling ($h_I = 350\text{ km}$) and theoretical $C/N_0(E)$ attenuation baselines.
  - Topocentric ENU line-of-sight geometry matrix $H$ and least-squares Dilution of Precision ($\text{PDOP}, \text{HDOP}, \text{VDOP}$) via $(H^T H)^{-1}$, cross-checked against receiver-reported `$GPGSA` values.
  - Configurable $10^\circ$ elevation mask filtering.
- **Interactive Real-Time Dashboard:**
  - **Polar Skyplot:** Live azimuth/elevation tracking with fading orbital trails and elevation mask boundary.
  - **$C/N_0$ vs. Elevation Angle:** Real-time scatter comparison against the thin-shell slant attenuation curve.
  - **Geometric DOP Time Series:** Continuous tracking of `PDOP`, `VDOP`, `HDOP`, and active satellite counts.
  - **Single-Satellite Focus Mode:** Click any satellite marker or legend entry (or use `Left`/`Right` arrow keys; `0`/`Esc` to reset) to isolate a single spacecraft's orbital track, pass curve, and dual-axis $C/N_0$/elevation time series.
- **Automated Post-Run Scientific Archive (`analyze_session.py` & `plot_results.py`):** Every session automatically exports timestamped CSV datasets, JSON summary statistics, four publication-grade diagnostic PNG figures, per-satellite pass metrics, and a structured Markdown diagnostic report.

---

## Repository Structure

- `data_logger.py` — Main entry point: serial/sim acquisition, live 2×2 dashboard, and session archiving
- `nmea_parser.py` — Checksum-verified NMEA 0183 sentence decoder and epoch assembler
- `nmea_simulator.py` — Orbital pass and $C/N_0$ simulator for hardware-free testing
- `physics_engine.py` — Thin-shell slant factor, elevation masking, and $(H^T H)^{-1}$ DOP solver
- `plot_results.py` — Post-run diagnostic figure generator (skyplots, $C/N_0$, DOP)
- `analyze_session.py` — Automated scientific report and per-satellite pass summary generator
- `live.sh` — Convenience launcher script for local virtual environment execution
- `requirements.txt` — Python dependencies
- `docs/` — Dashboard preview screenshots
- `examples/` — Curated sample session outputs and figures

---

## Installation

1. Clone the repository: `git clone https://github.com/riyanalvi-science/gnss_ground_station.git && cd gnss_ground_station`
2. Create and activate a virtual environment: `python3 -m venv .venv && source .venv/bin/activate`
3. Install dependencies: `pip install -r requirements.txt`

---

## Usage

- **Auto mode (hardware with simulator fallback):** `python data_logger.py --station "Guwahati"`
- **Hardware serial recording (e.g., 1-hour run):** `python data_logger.py --mode serial --port /dev/ttyACM0 --baud 9600 --duration 3600 --station "Guwahati"`
- **Simulation mode with single-SV pre-lock:** `python data_logger.py --mode sim --step 60 --prn 2`
- **Re-run post-session scientific analysis:** `python analyze_session.py --session sessions/<YYYY-MM-DD_HH-MM-SS_UTC>`

---

## Session Output Archive

| File | Description |
| :--- | :--- |
| `epoch_telemetry.csv` | Timestamped receiver coordinates, fix mode, active SV count, and receiver vs. computed DOP |
| `satellite_observations.csv` | Per-epoch, per-PRN elevation, azimuth, $C/N_0$, slant factor, and mask flag |
| `per_satellite_summary.csv` | Aggregated pass duration, elevation envelope, azimuth span, and slant model residual per PRN |
| `session_summary.json` | Machine-readable run metadata and aggregate precision metrics |
| `post_run_analysis.md` | Automated 5-section scientific diagnostic report |
| `skyplot_trails.png` | Full-session polar orbital ground tracks |
| `skyplot_snapshot.png` | Instantaneous constellation geometry and elevation mask state |
| `cn0_vs_elevation.png` | Observed $C/N_0$ distribution vs. thin-shell slant model |
| `dop_timeseries.png` | Time-series evolution of `PDOP`, `HDOP`, `VDOP`, and active satellite count |

---

## Sample Output Preview

A complete simulated 12-hour pass dataset and its generated figures (`skyplot_trails.png`, `skyplot_snapshot.png`, `cn0_vs_elevation.png`, `dop_timeseries.png`) alongside `post_run_analysis.md` are included in [`examples/sample_session/`](examples/sample_session/).

---

## Roadmap

- [x] **v1.0.0:** NMEA 0183 parser, thin-shell slant & DOP physics engine, interactive 2×2 dashboard with single-SV focus, and automated post-run scientific reporting.
- [ ] **v1.1.0:** Multi-hour ESP32-C3 + L1 active patch antenna field logs, raw `.nmea` stream replay, and `.npz` binary archive export.