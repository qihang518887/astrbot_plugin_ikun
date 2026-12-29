"""Catalog hints only: absent keys mean unknown, not unavailable or unlicensed."""

STANDARD = ("hires", "flac", "320k", "128k")


def select_quality(preference: str, mode: str, tiers: dict[str, bool]) -> str:
    if preference not in STANDARD:
        preference = "auto"
        candidates = ("320k", "128k") if mode == "record" else STANDARD
    elif tiers.get(preference) is False:
        candidates = STANDARD[STANDARD.index(preference) + 1 :]
    else:
        return preference
    return next((q for q in candidates if tiers.get(q)), preference)


def size_tiers(sizes: dict) -> dict[str, bool]:
    result = {}
    for quality, size in sizes.items():
        if isinstance(size, str) and size.isascii() and size.isdecimal():
            result[quality] = bool(size.strip("0"))
        elif type(size) is int and size >= 0:
            result[quality] = size > 0
    return result


def netease_tiers(row: dict) -> dict[str, bool]:
    sizes = {}
    for field, quality in (
        ("l", "128k"),
        ("h", "320k"),
        ("sq", "flac"),
        ("hr", "hires"),
    ):
        entry = row.get(field)
        if isinstance(entry, dict):
            sizes[quality] = entry.get("size", entry.get("br"))
        elif field in row and entry is None:
            sizes[quality] = 0
    tiers = size_tiers(sizes)
    # NetEase often omits fields above the catalog ceiling instead of returning null.
    privilege = row.get("privilege")
    if isinstance(privilege, dict):
        level = privilege.get("maxBrLevel")
        ceiling = {
            "hires": "hires",
            "lossless": "flac",
            "exhigh": "320k",
            "standard": "128k",
        }
        if isinstance(level, str) and level in ceiling:
            highest = ceiling[level]
            for quality in STANDARD[: STANDARD.index(highest)]:
                tiers[quality] = False
            tiers.setdefault(highest, True)
    return tiers


def qq_tiers(files: dict) -> dict[str, bool]:
    if not isinstance(files, dict):
        return {}
    return size_tiers(
        {
            "128k": files.get("size_128mp3"),
            "320k": files.get("size_320mp3"),
            "flac": files.get("size_flac"),
            "hires": files.get("size_hires"),
        }
    )


def kugou_tiers(row: dict) -> dict[str, bool]:
    sizes = {"hires": row.get("ResFileSize")}
    if str(row.get("Bitrate")) == "128":
        sizes["128k"] = row.get("FileSize")
    if str(row.get("HQBitrate")) in ("320", "0"):
        sizes["320k"] = row.get("HQFileSize")
    if str(row.get("SQExtName", "")).lower() == "flac" or row.get("SQFileSize") in (
        0,
        "0",
    ):
        sizes["flac"] = row.get("SQFileSize")
    return size_tiers(sizes)


def kuwo_tiers(row: dict) -> dict[str, bool]:
    found = set()
    for key in ("MINFO", "N_MINFO"):
        info = row.get(key)
        if not isinstance(info, str):
            continue
        for entry in info.split(";"):
            fields = dict(
                part.split(":", 1) for part in entry.split(",") if ":" in part
            )
            fmt, rate = fields.get("format"), fields.get("bitrate")
            if fields.get("level", "").lower() == "hires":
                found.add("hires")
            elif fmt == "flac":
                found.add("flac")
            elif fmt == "mp3" and rate in ("128", "320"):
                found.add(rate + "k")
    return {q: q in found for q in STANDARD} if found else {}
