import math
import numpy as np
from physics_engine import compute_dop, compute_slant_factor


def format_nmea(body):
    checksum = 0
    for ch in body:
        checksum ^= ord(ch)
    return f"${body}*{checksum:02X}"


class GNSSConstellationSimulator:
    def __init__(self, seed=42):
        self.rng = np.random.default_rng(seed)
        self.prns = [2, 5, 8, 10, 12, 15, 18, 21, 24, 27, 29, 31]
        self.phases = np.linspace(0, 2 * np.pi, len(self.prns), endpoint=False)
        self.rates = np.full(len(self.prns), 2 * np.pi / 43200.0)
        self.az_bases = np.linspace(10.0, 340.0, len(self.prns))
        self.max_elevs = np.array([84.0, 62.0, 75.0, 58.0, 41.0, 88.0, 53.0, 34.0, 71.0, 48.0,79.0, 66.0])

    def step(self, t_sec):
        sats = []
        hour_utc = (t_sec / 3600.0) % 24.0
        # Post-sunset low-latitude scintillation window (14:00 - 17:00 UTC / 19:30 - 22:30 IST)
        scintillation_active = 14.0 <= hour_utc <= 17.0

        for i, prn in enumerate(self.prns):
            angle = self.phases[i] + self.rates[i] * t_sec
            elev = self.max_elevs[i] * np.sin(angle)
            if elev <= 0.0:
                continue

            azim = (self.az_bases[i] + np.degrees(angle) * 0.65) % 360.0
            slant = compute_slant_factor(elev)

            cn0 = 49.5 - 2.6 * slant + self.rng.normal(0.0, 0.6)
            if scintillation_active and elev < 45.0:
                cn0 -= abs(self.rng.normal(0.0, 3.5))

            cn0 = float(np.clip(cn0, 14.0, 52.0))
            active = bool(elev >= 10.0 and cn0 >= 24.0)

            sats.append({
                "prn": int(prn),
                "elev": round(float(elev), 1),
                "azim": round(float(azim), 1),
                "cn0": round(cn0, 1),
                "active": active,
            })

        return sats

    def generate_epoch_sentences(self, t_sec):
        sats = self.step(t_sec)
        total_sats = len(sats)
        active_sats = [s for s in sats if s["active"]]

        # Format UTC timestamp HHMMSS.00
        sec_day = int(t_sec) % 86400
        hh = sec_day // 3600
        mm = (sec_day % 3600) // 60
        ss = sec_day % 60
        utc_str = f"{hh:02d}{mm:02d}{ss:02d}.00"

        dop = compute_dop(sats)
        fix_mode = 3 if len(active_sats) >= 4 and dop["pdop"] is not None else 1
        fix_quality = 1 if fix_mode == 3 else 0
        pdop = f"{dop['pdop']:.2f}" if dop["pdop"] is not None else ""
        hdop = f"{dop['hdop']:.2f}" if dop["hdop"] is not None else ""
        vdop = f"{dop['vdop']:.2f}" if dop["vdop"] is not None else ""

        sentences = []

        # 1. $GPGGA (Guwahati coordinates: 26°08.67'N, 91°44.17'E, 55.0m MSL)
        gga_body = (
            f"GPGGA,{utc_str},2608.6700,N,09144.1700,E,"
            f"{fix_quality},{len(active_sats):02d},{hdop or '99.9'},55.0,M,-56.2,M,,"
        )
        sentences.append(format_nmea(gga_body))

        # 2. $GPGSA (up to 12 active PRN slots)
        prn_slots = [f"{s['prn']:02d}" for s in active_sats[:12]]
        prn_slots += [""] * (12 - len(prn_slots))
        gsa_body = f"GPGSA,A,{fix_mode}," + ",".join(prn_slots) + f",{pdop},{hdop},{vdop}"
        sentences.append(format_nmea(gsa_body))

        # 3. $GPGSV (4 satellites per message)
        total_msgs = max(1, math.ceil(total_sats / 4))
        for msg_idx in range(total_msgs):
            chunk = sats[msg_idx * 4 : (msg_idx + 1) * 4]
            sat_fields = []
            for s in chunk:
                sat_fields.extend([
                    f"{s['prn']:02d}",
                    f"{int(round(s['elev'])):02d}",
                    f"{int(round(s['azim'])):03d}",
                    f"{int(round(s['cn0'])):02d}",
                ])
            gsv_body = f"GPGSV,{total_msgs},{msg_idx + 1},{total_sats:02d}"
            if sat_fields:
                gsv_body += "," + ",".join(sat_fields)
            sentences.append(format_nmea(gsv_body))

        return sentences
