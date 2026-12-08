"""Offline Open Location Code (Plus Code) encoder based on the open standard."""

from __future__ import annotations

_CODE_ALPHABET = "23456789CFGHJMPQRVWX"
_PAIR_RESOLUTIONS = (20.0, 1.0, 0.05, 0.0025, 0.000125)
_SEPARATOR = "+"
_SEPARATOR_POSITION = 8


def encode_plus_code(lat: float, lng: float, code_length: int = 10) -> str:
    """Encode WGS84 latitude/longitude into a standard Plus Code offline."""
    clamped_lat = max(-90.0, min(90.0, lat))
    if clamped_lat == 90.0:
        clamped_lat -= 0.00001
    norm_lng = ((lng + 180.0) % 360.0) - 180.0

    adjusted_lat = clamped_lat + 90.0
    adjusted_lng = norm_lng + 180.0

    code_chars: list[str] = []
    pair_count = min(5, max(1, code_length // 2))
    for i in range(pair_count):
        res = _PAIR_RESOLUTIONS[i]
        lat_digit = int(adjusted_lat // res)
        lng_digit = int(adjusted_lng // res)
        lat_digit = min(19, max(0, lat_digit))
        lng_digit = min(19, max(0, lng_digit))
        adjusted_lat -= lat_digit * res
        adjusted_lng -= lng_digit * res
        code_chars.append(_CODE_ALPHABET[lat_digit])
        code_chars.append(_CODE_ALPHABET[lng_digit])
        if len(code_chars) == _SEPARATOR_POSITION:
            code_chars.append(_SEPARATOR)

    return "".join(code_chars)
