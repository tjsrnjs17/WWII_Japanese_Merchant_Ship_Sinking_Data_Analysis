"""NOAA 20CRv3 연도별 일평균 전운량에서 SORG 보고에 해당하는 격자를 추출한다."""

from datetime import date
from hashlib import sha256
from math import floor
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile
from urllib.request import urlopen


BASE_URL = "https://downloads.psl.noaa.gov/Datasets/20thC_ReanV3/Dailies/miscSI"
SORG_DIR = Path(__file__).resolve().parents[1] / "Submarin,Ship/sorg"
ANNUAL_HASHES = {
    1941: "198a47a065a4a810dbeb625e12feb99046a2deebaf6d955f4cd638d4fe5a3f58",
    1942: "357c6c70dddaff2b21790aef662074a71e7f98b08a6096ccddaf1cad704fec8f",
    1943: "d1227cb62060f818086658aa8ee2585dda6bb940e3607ef5f5cae642ca69e7ac",
    1944: "bf979c50cc49a635763d75ed9b7a147cdf7cda27b74db85788755027f8a66a27",
    1945: "291e879f3be5697562c97d38aae21130c8d7a29b0d56cff6b7f3c2b144001f61",
}


def check_file(path, year):
    if sha256(path.read_bytes()).hexdigest() != ANNUAL_HASHES[year]:
        raise ValueError(f"{year}년 전운량 원자료의 SHA-256이 수집 기록과 다릅니다. {path}")


def download(raw_dir):
    """기존 파일을 유지하고 빠진 연도만 받는다."""
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    for year in ANNUAL_HASHES:
        path = raw_dir / f"tcdc.eatm.{year}.nc"
        if path.exists():
            check_file(path, year)
            continue
        with NamedTemporaryFile(dir=raw_dir, suffix=".part", delete=False) as f:
            partial = Path(f.name)
        try:
            with urlopen(f"{BASE_URL}/{path.name}", timeout=120) as src, partial.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            check_file(partial, year)
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)


def coordinate(value, latitude, legacy):
    """SORG 전사표의 정수 도 단위와 공백 없는 도·분 단위를 구분한다."""
    match = re.fullmatch(r"(\d+)\s*([NS])" if latitude else r"(\d+)\s*([EW])", value.upper())
    if not match:
        return None
    digits, sign = match.groups()
    width = 2 if latitude else 3
    if legacy:
        # 초판은 세 자리 경도 120 E도 1도 20분으로 해석했다.
        has_minutes = 3 <= len(digits) <= 5
    else:
        if len(digits) not in (width, width + 2) or (digits == "015" and sign == "E"):
            return None
        has_minutes = len(digits) == width + 2
    degrees, minutes = divmod(int(digits), 100) if has_minutes else (int(digits), 0)
    angle = degrees + minutes / 60
    if minutes >= 60 or angle > (90 if latitude else 180):
        return None
    return -angle if sign in "SW" else angle


def number(text):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[eE]?", text.replace(",", ""))
    return float(match[1]) if match else float("nan")


def report_keys(sorg_dir):
    """v5 정제 기준을 적용한 뒤 구·신 좌표 규칙의 날짜·위도·경도 합집합을 만든다."""
    from lxml import html

    keys = set()
    count = 0
    files = sorted(Path(sorg_dir).glob("sorg_ss*.html"))
    if not files:
        raise FileNotFoundError(f"SORG 잠수함별 HTML 원문을 찾을 수 없습니다. {sorg_dir}")
    for path in files:
        seen = set()
        for table in html.fromstring(path.read_bytes()).xpath("//table"):
            header = None
            for tr in table.xpath("./tr | ./thead/tr | ./tbody/tr"):
                values = tuple(" ".join(c.text_content().split()) for c in tr.xpath("./th | ./td"))
                if {"Date", "Latitude", "Longitude", "Number of Torpedoes Fired"}.issubset(values):
                    header = values
                    continue
                if header is None or not any(values) or values in seen:
                    continue
                seen.add(values)
                row = dict(zip(header, values, strict=True))
                try:
                    day = date.fromisoformat(row["Date"])
                except ValueError:
                    continue
                if not date(1939, 9, 1) <= day <= date(1945, 9, 2):
                    continue
                fired = number(row["Number of Torpedoes Fired"])
                hits = number(row["Number of Torpedo Hits Claimed"])
                weapon = row["Weapon Used"].upper()
                if not fired.is_integer() or fired <= 0 or hits > fired:
                    continue
                if "TORPEDO" not in weapon and weapon not in ("", "UNKNOWN", "N/A", "-"):
                    continue
                count += 1
                for legacy in (True, False):
                    lat = coordinate(row["Latitude"], True, legacy)
                    lon = coordinate(row["Longitude"], False, legacy)
                    if lat is not None and lon is not None:
                        keys.add((day, floor(lat + .5), floor(lon % 360 + .5) % 360))
    if count != 4747 or len(keys) != 3144:
        raise ValueError(f"SORG 원문 또는 정제 기준을 확인하세요. 보고 {count:,}건, 날짜·격자 {len(keys):,}개")
    return sorted(keys)


def build(raw_dir, sorg_dir=None):
    """검증한 연도별 NetCDF에서 일별 격자를 뽑아 날짜순으로 반환한다."""
    import numpy as np
    from netCDF4 import Dataset, num2date

    keys = report_keys(sorg_dir or SORG_DIR)
    day, lat, lon = zip(*keys)
    days = np.array(day, dtype="datetime64[us]")
    lat = np.array(lat, dtype="int64")
    lon = np.array(lon, dtype="int64")
    cloud = np.full(len(days), np.nan, dtype="float32")
    for year in ANNUAL_HASHES:
        path = Path(raw_dir) / f"tcdc.eatm.{year}.nc"
        check_file(path, year)
        with Dataset(path) as nc:
            time = nc["time"]
            dates = num2date(time[:], time.units, calendar=getattr(time, "calendar", "standard"))
            expected = np.arange(f"{year}-01-01", f"{year+1}-01-01", dtype="datetime64[D]")
            var = nc["tcdc"]
            if (var.dimensions != ("time", "lat", "lon") or var.units != "%"
                    or not np.array_equal(nc["lat"][:], np.arange(-90, 91))
                    or not np.array_equal(nc["lon"][:], np.arange(360))
                    or not np.array_equal([d.strftime("%Y-%m-%d") for d in dates], expected.astype(str))):
                raise ValueError(f"{path.name}의 날짜·좌표·단위가 예상과 다릅니다.")
            # 하루씩 읽어 같은 날짜의 위도와 경도를 쌍으로 조회한다.
            for i, d in enumerate(expected):
                idx = np.flatnonzero(days == d)
                if idx.size:
                    grid = np.ma.filled(var[i], np.nan)
                    cloud[idx] = grid[lat[idx] + 90, lon[idx]]
    if np.isnan(cloud).sum() != 1 or np.any((cloud < 0) | (cloud > 100)):
        raise ValueError("전운량의 결측 수 또는 백분율 범위가 예상과 다릅니다.")
    return {"day": days, "lat": lat, "lon": lon, "cloud_pct": cloud}


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from npz_tools import main

    main("cloud", download, build)
