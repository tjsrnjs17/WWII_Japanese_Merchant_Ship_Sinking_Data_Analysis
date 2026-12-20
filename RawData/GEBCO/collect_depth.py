"""NOAA CoastWatch의 GEBCO 2020 표고 격자를 수집하고 북쪽부터 배열한다."""

from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from urllib.parse import quote
from urllib.request import urlopen


# GEBCO_2020의 격자 간격은 15초다. 60칸마다 한 지점을 고르면 0.25°가 된다.
# 위도와 경도는 첫 격자의 중심(-90°, -180°에서 각각 7.5초 안쪽)부터 센다.
LAT_INDEX = range(13230, 34771, 60)
LON_INDEX = range(64830, 86371, 60)
FILENAME = "GEBCO_2020.csv"
BASE = "https://coastwatch.pfeg.noaa.gov/erddap/griddap/GEBCO_2020.csv"
QUERY = "elevation" + "".join(
    f"[{idx.start}:{idx.step}:{idx[-1]}]" for idx in (LAT_INDEX, LON_INDEX)
)
URL = BASE + "?" + quote(QUERY, safe=":")


def _read_csv(path: Path) -> dict:
    import numpy as np
    import pandas as pd

    with path.open(encoding="utf-8-sig") as stream:
        if (stream.readline().strip() != "latitude,longitude,elevation"
                or stream.readline().strip() != "degrees_north,degrees_east,m"):
            raise ValueError(f"{path.name}의 열 이름 또는 표고 단위가 다릅니다.")
        # 기존 NPZ와 동일하게 pandas C 파서의 기본 실수 변환을 사용한다.
        rows = pd.read_csv(stream, engine="c", header=None, dtype=np.float64).to_numpy()

    ny, nx = len(LAT_INDEX), len(LON_INDEX)
    if rows.shape != (ny * nx, 3) or not np.isfinite(rows).all():
        raise ValueError("GEBCO 2020의 표고 격자에 누락된 지점이나 잘못된 값이 있습니다.")

    lat, lon, heights = rows.reshape(ny, nx, 3).transpose(2, 0, 1)
    expected_lat = -90 + (np.asarray(LAT_INDEX) + 0.5) / 240
    expected_lon = -180 + (np.asarray(LON_INDEX) + 0.5) / 240
    if (not np.allclose(lat, expected_lat[:, None], rtol=0, atol=1e-9)
            or not np.allclose(lon, expected_lon[None, :], rtol=0, atol=1e-9)):
        raise ValueError("GEBCO 2020의 위경도 범위 또는 격자 순서가 다릅니다.")
    # ERDDAP은 표고를 int16으로 제공하고 32767을 결측값으로 사용한다.
    limits = np.iinfo(np.int16)
    if np.any(heights != np.rint(heights)) or heights.min() < limits.min or heights.max() >= limits.max:
        raise ValueError("표고는 미터 단위 정수여야 합니다. 단위와 결측값을 확인하세요.")

    # ERDDAP은 남쪽부터 보내고 분석용 NPZ는 북쪽부터 저장한다.
    # 육지와 바다를 모두 보존하고, 분석할 때만 음수 표고를 양수 수심으로 바꾼다.
    return {
        "depth_lat": lat[::-1, 0].copy(),
        "depth_lon": lon[0].copy(),
        "elevation": heights[::-1].astype(np.int16),
    }


def build(raw_dir: Path) -> dict:
    return _read_csv(raw_dir / FILENAME)


def download(raw_dir: Path) -> None:
    """원래 받은 CSV가 있으면 유지하고, 새 파일은 검증 후에 저장한다."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    dest = raw_dir / FILENAME
    if dest.is_file():
        return
    with NamedTemporaryFile(dir=raw_dir, suffix=".part", delete=False) as out:
        partial = Path(out.name)
    try:
        with urlopen(URL, timeout=120) as response, partial.open("wb") as out:
            copyfileobj(response, out)
        _read_csv(partial)
        partial.replace(dest)
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from npz_tools import main

    main("depth", download, build)
