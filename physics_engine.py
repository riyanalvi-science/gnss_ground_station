import numpy as np

R_EARTH_KM = 6371.0
H_IONO_KM = 350.0


def compute_slant_factor(elev_deg):
    elev_rad = np.radians(elev_deg)
    ratio = (R_EARTH_KM / (R_EARTH_KM + H_IONO_KM)) * np.cos(elev_rad)
    return 1.0 / np.sqrt(1.0 - ratio ** 2)


def compute_dop(satellites):
    active_sats = [s for s in satellites if s.get("active", False)]
    if len(active_sats) < 4:
        return {"pdop": None, "hdop": None, "vdop": None}

    rows = []
    for sat in active_sats:
        el = np.radians(sat["elev"])
        az = np.radians(sat["azim"])
        ux = np.cos(el) * np.sin(az)
        uy = np.cos(el) * np.cos(az)
        uz = np.sin(el)
        rows.append([ux, uy, uz, 1.0])

    H = np.array(rows, dtype=float)
    try:
        Q = np.linalg.inv(H.T @ H)
    except np.linalg.LinAlgError:
        return {"pdop": None, "hdop": None, "vdop": None}

    hdop = float(np.sqrt(Q[0, 0] + Q[1, 1]))
    vdop = float(np.sqrt(Q[2, 2]))
    pdop = float(np.sqrt(Q[0, 0] + Q[1, 1] + Q[2, 2]))

    return {
        "pdop": round(pdop, 3),
        "hdop": round(hdop, 3),
        "vdop": round(vdop, 3),
    }


def process_epoch(epoch):
    enriched_sats = []
    for sat in epoch["satellites"]:
        sat_copy = dict(sat)
        sat_copy["slant_factor"] = round(float(compute_slant_factor(sat["elev"])), 4)
        enriched_sats.append(sat_copy)

    computed_dop = compute_dop(enriched_sats)

    return {
        "utc_time": epoch["utc_time"],
        "lat": epoch.get("lat"),
        "lon": epoch.get("lon"),
        "alt_m": epoch.get("alt_m"),
        "fix_mode": epoch["fix_mode"],
        "rx_dop": epoch["rx_dop"],
        "computed_dop": computed_dop,
        "satellites": enriched_sats,
    }
