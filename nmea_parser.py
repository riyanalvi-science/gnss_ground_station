def verify_checksum(sentence):
    sentence = sentence.strip()
    if not sentence.startswith("$") or "*" not in sentence:
        return False

    body, _, expected_hex = sentence[1:].partition("*")
    if len(expected_hex) < 2:
        return False

    calc_checksum = 0
    for ch in body:
        calc_checksum ^= ord(ch)

    try:
        return calc_checksum == int(expected_hex[:2], 16)
    except ValueError:
        return False


def parse_nmea_coord(raw_val, hemi):
    if not raw_val or not hemi or "." not in raw_val:
        return None
    try:
        dot_idx = raw_val.index(".")
        deg = float(raw_val[: dot_idx - 2])
        mins = float(raw_val[dot_idx - 2 :])
        dec = deg + mins / 60.0
        if hemi in ("S", "W"):
            dec = -dec
        return round(dec, 5)
    except ValueError:
        return None


def parse_gpgga(fields):
    utc_time = fields[1] if len(fields) > 1 and fields[1] else None
    lat = parse_nmea_coord(fields[2], fields[3]) if len(fields) > 3 else None
    lon = parse_nmea_coord(fields[4], fields[5]) if len(fields) > 5 else None
    fix_quality = int(fields[6]) if len(fields) > 6 and fields[6].isdigit() else 0
    num_sats = int(fields[7]) if len(fields) > 7 and fields[7].isdigit() else 0
    hdop = float(fields[8]) if len(fields) > 8 and fields[8] else None
    alt_m = float(fields[9]) if len(fields) > 9 and fields[9] else None

    return {
        "utc_time": utc_time,
        "lat": lat,
        "lon": lon,
        "fix_quality": fix_quality,
        "num_sats": num_sats,
        "hdop": hdop,
        "alt_m": alt_m,
    }


def parse_gpgsa(fields):
    fix_mode = int(fields[2]) if len(fields) > 2 and fields[2].isdigit() else 1
    active_prns = []
    for raw_prn in fields[3:15]:
        if raw_prn and raw_prn.isdigit():
            active_prns.append(int(raw_prn))

    pdop = float(fields[15]) if len(fields) > 15 and fields[15] else None
    hdop = float(fields[16]) if len(fields) > 16 and fields[16] else None
    vdop = float(fields[17]) if len(fields) > 17 and fields[17] else None

    return {
        "fix_mode": fix_mode,
        "active_prns": active_prns,
        "rx_dop": {
            "pdop": pdop,
            "hdop": hdop,
            "vdop": vdop,
        },
    }


def parse_gpgsv(fields):
    total_msgs = int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else 1
    msg_num = int(fields[2]) if len(fields) > 2 and fields[2].isdigit() else 1
    sats = []

    idx = 4
    while idx + 3 < len(fields):
        raw_prn = fields[idx]
        raw_elev = fields[idx + 1]
        raw_azim = fields[idx + 2]
        raw_cn0 = fields[idx + 3]

        if raw_prn.isdigit() and raw_elev and raw_azim:
            sats.append({
                "prn": int(raw_prn),
                "elev": float(raw_elev),
                "azim": float(raw_azim),
                "cn0": float(raw_cn0) if raw_cn0 else 0.0,
            })
        idx += 4

    return {
        "total_msgs": total_msgs,
        "msg_num": msg_num,
        "satellites": sats,
    }


class NMEAStreamParser:
    def __init__(self):
        self._reset_epoch()

    def _reset_epoch(self):
        self.utc_time = None
        self.lat = None
        self.lon = None
        self.alt_m = None
        self.fix_mode = 1
        self.rx_dop = {"pdop": None, "hdop": None, "vdop": None}
        self.active_prns = set()
        self.sat_map = {}

    def _finalize_epoch(self):
        if self.utc_time is None:
            return None

        satellites = []
        for prn in sorted(self.sat_map.keys()):
            sat = dict(self.sat_map[prn])
            sat["active"] = prn in self.active_prns
            satellites.append(sat)

        return {
            "utc_time": self.utc_time,
            "lat": self.lat,
            "lon": self.lon,
            "alt_m": self.alt_m,
            "fix_mode": self.fix_mode,
            "rx_dop": dict(self.rx_dop),
            "satellites": satellites,
        }

    def feed_line(self, line):
        line = line.strip()
        if not verify_checksum(line):
            return None

        body = line[1:].partition("*")[0]
        fields = body.split(",")
        sentence_id = fields[0]

        if sentence_id in ("GPGGA", "GNGGA"):
            completed = self._finalize_epoch()
            self._reset_epoch()
            gga = parse_gpgga(fields)
            self.utc_time = gga["utc_time"]
            self.lat = gga["lat"]
            self.lon = gga["lon"]
            self.alt_m = gga["alt_m"]
            return completed

        if sentence_id in ("GPGSA", "GNGSA"):
            gsa = parse_gpgsa(fields)
            self.fix_mode = gsa["fix_mode"]
            self.rx_dop = gsa["rx_dop"]
            self.active_prns.update(gsa["active_prns"])

        elif sentence_id in ("GPGSV", "GNGSV"):
            gsv = parse_gpgsv(fields)
            for sat in gsv["satellites"]:
                self.sat_map[sat["prn"]] = sat

        return None
