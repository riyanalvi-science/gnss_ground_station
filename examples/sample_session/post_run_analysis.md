# Post-Run GNSS L1 Scientific Diagnostic Report
- **Session Folder:** `sessions/2026-12-09_15-22-22_UTC_Guwahati`
- **Acquisition Mode:** `sim` | **Station:** `Guwahati`
- **Receiver Coordinates (Median):** `26.14450° N, 91.73617° E, N/A`
- **Logged Epochs:** `144` | **Unique Space Vehicles Observed:** `12` (G02, G05, G08, G10, G12, G15, G18, G21, G24, G27, G29, G31)

## 1. Skyplot Orbital Ground Tracks (`skyplot_trails.png`)
- **Elevation Envelope:** Observed satellites spanned `0.0°` to `88.0°` elevation.
- **Azimuthal Sky Distribution (Active SVs):** NE `22.0%` | SE `36.4%` | SW `29.5%` | NW `12.0%`.
- **Geometric Interpretation:** Balanced 4-quadrant sky coverage minimizes horizontal position error.

## 2. Constellation Geometry & Fix Availability (`skyplot_snapshot.png`)
- **Solution Availability:** 3D Fix `100.0%` | 2D Fix `0.0%` | No Fix `0.0%`.
- **Active Tracked Satellites (≥ 10° Mask):** Mean `5.36` SVs (Min `5`, Max `6`).

## 3. Signal Attenuation & Ionospheric Slant Model (`cn0_vs_elevation.png`)
- **Elevation Band $C/N_0$ Profile:**
  - Masked (`< 10°`): `41.59 dB-Hz`
  - Low Elevation (`10°–30°`): `43.71 dB-Hz`
  - Mid Elevation (`30°–60°`): `45.83 dB-Hz`
  - High Elevation (`≥ 60°`): `46.75 dB-Hz`
- **Thin-Shell Slant Model Fit ($h_I = 350\text{ km}$):** Mean residual bias `-0.01 dB`, RMSE `0.64 dB`.
- **RF Environment Diagnosis:** Signal-to-noise profile closely follows theoretical atmospheric slant attenuation.

## 4. Dilution of Precision & Least-Squares Validation (`dop_timeseries.png`)
- **Computed PDOP:** Mean `4.940` | Median `3.682` | Best `2.384` | Worst `22.410` — **Good**
- **Horizontal vs. Vertical Precision:** Mean HDOP `2.567`, Mean VDOP `4.197` (VDOP/HDOP ratio = `1.64x`, reflecting unilateral upper-hemisphere visibility).
- **Engine Cross-Check (`physics_engine.py` vs. NMEA `$GPGSA`):** Mean |ΔPDOP| = `0.0547` (Max = `0.7510`).

## 5. Per-Satellite Pass Breakdown (`per_satellite_summary.csv`)
| PRN | Seen Epochs | Active Epochs | Min El (°) | Max El (°) | Az Span (°) | Mean C/N₀ (dB-Hz) | Slant Residual (dB) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| G02 | 72 | 67 | 0.0 | 84.0 | 115.0 | 45.71 | +0.01 |
| G05 | 72 | 65 | 0.0 | 62.0 | 232.0 | 45.21 | +0.03 |
| G08 | 72 | 65 | 0.0 | 75.0 | 232.0 | 45.40 | -0.12 |
| G10 | 72 | 65 | 0.0 | 58.0 | 358.0 | 45.01 | -0.02 |
| G12 | 72 | 61 | 0.0 | 41.0 | 241.0 | 44.33 | +0.05 |
| G15 | 72 | 67 | 0.0 | 88.0 | 241.0 | 45.75 | -0.02 |
| G18 | 72 | 63 | 0.0 | 53.0 | 241.0 | 44.82 | -0.03 |
| G21 | 72 | 59 | 0.0 | 34.0 | 115.0 | 43.85 | -0.01 |
| G24 | 72 | 65 | 0.0 | 71.0 | 115.0 | 45.53 | +0.11 |
| G27 | 72 | 63 | 0.0 | 48.0 | 115.0 | 44.54 | -0.08 |
| G29 | 72 | 67 | 0.0 | 79.0 | 115.0 | 45.61 | +0.01 |
| G31 | 72 | 65 | 0.0 | 66.0 | 115.0 | 45.26 | -0.04 |
