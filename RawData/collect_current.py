"""IRI Data Library의 SODA 2.2.4에서 서태평양 월평균 유속을 추출한다."""

import json
from pathlib import Path
import time


SOURCE = "https://iridl.ldeo.columbia.edu/SOURCES/.CARTON-GIESE/.SODA/.v2p2p4/dods"
TIME_UNITS = "months since 1960-01-01"
MONTHS = tuple(f"{m // 12:04d}-{m % 12 + 1:02d}" for m in range(1939 * 12 + 8, 1945 * 12 + 9))
LAT = tuple(-34.75 + i / 2 for i in range(180))
LON = tuple(90.25 + i / 2 for i in range(180))


def _months(offsets):
    import numpy as np

    # SODA의 360일 달력에서 월 중순은 0.5로 표시된다. 기준월 이전에도 내림을 쓴다.
    return (np.datetime64("1960-01") + np.floor(offsets).astype(int)).astype("U25")


def _select(axis, target):
    import numpy as np

    start = int(np.searchsorted(axis, target[0]))
    span = slice(start, start + len(target))
    if not np.array_equal(axis[span], target):
        raise ValueError(f"SODA 격자에 {target[0]}부터 {target[-1]}까지의 좌표가 없습니다.")
    return span


def _blocks(raw_dir):
    for first in range(0, len(MONTHS), 12):
        stop = min(first + 12, len(MONTHS))
        for name in ("u", "v"):
            yield first, stop, name, raw_dir / f"soda_{name}_{MONTHS[first]}.npy"


def _check_block(block, count, path):
    if block.shape != (count, 1, len(LAT), len(LON)) or block.dtype.kind != "f":
        raise ValueError(f"{path.name}의 월·수심·위도·경도 축 또는 자료형을 확인하세요.")


def download(raw_dir: Path):
    """원자료 좌표와 결측 코드를 보존하고 빠진 월별 유속 블록만 받는다."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    meta_file = raw_dir / "soda_axes.json"
    missing = [item for item in _blocks(raw_dir) if not item[-1].is_file()]
    if meta_file.is_file() and not missing:
        return

    import numpy as np
    from pydap.client import open_url

    ds = open_url(SOURCE, protocol="dap2", output_grid=False, timeout=180)
    attrs = ds["time"].attributes
    if attrs["units"] != TIME_UNITS or str(attrs["calendar"]) != "360":
        raise ValueError("SODA의 월 단위 또는 달력이 바뀌었습니다.")
    if any(ds[name].attributes["units"] != "m/sec" for name in ("u", "v")):
        raise ValueError("SODA의 유속 단위를 확인하세요.")

    offsets = np.asarray(ds["time"][:].data)
    lat = np.asarray(ds["lat"][:].data)
    lon = np.asarray(ds["lon"][:].data)
    months = _select(_months(offsets), MONTHS)
    rows, cols = _select(lat, LAT), _select(lon, LON)
    depth = float(ds["depth"][0:1].data[0])
    if not np.isclose(depth, 5.01, atol=0.001, rtol=0):
        raise ValueError("SODA 최상층 수심이 약 5.01m인지 확인하세요.")
    meta = {
        "source": SOURCE, "time_units": TIME_UNITS, "calendar": "360",
        "time": offsets[months].tolist(), "depth_m": depth,
        "lat": lat[rows].tolist(), "lon": lon[cols].tolist(), "units": "m/sec",
        "missing_value": {name: float(ds[name].attributes["missing_value"]) for name in ("u", "v")},
    }
    if meta_file.is_file():
        if json.loads(meta_file.read_text(encoding="utf-8")) != meta:
            raise ValueError("기존 SODA 좌표와 새 응답이 다릅니다. 별도 폴더를 지정하세요.")
    else:
        part = meta_file.with_suffix(".json.part")
        part.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        part.replace(meta_file)

    for first, stop, name, path in missing:
        span = slice(months.start + first, months.start + stop)
        block = np.asarray(ds[name][span, 0:1, rows, cols].data)
        _check_block(block, stop - first, path)
        part = path.with_suffix(".npy.part")
        with part.open("wb") as stream:
            np.save(stream, block, allow_pickle=False)
        part.replace(path)
        print(f"SODA {name} · {MONTHS[first]} ～ {MONTHS[stop - 1]}")
        time.sleep(1)


def build(raw_dir: Path) -> dict:
    """서버의 결측 코드를 NaN으로 바꿔 월·위도·경도 순으로 두 유속 성분을 정리한다."""
    import numpy as np

    meta = json.loads((raw_dir / "soda_axes.json").read_text(encoding="utf-8"))
    if (meta["source"] != SOURCE or meta["time_units"] != TIME_UNITS
            or meta["calendar"] != "360" or meta["units"] != "m/sec"):
        raise ValueError("SODA 출처 또는 단위가 다릅니다.")
    if (not np.array_equal(_months(meta["time"]), MONTHS)
            or not np.array_equal(meta["lat"], LAT) or not np.array_equal(meta["lon"], LON)
            or not np.isclose(meta["depth_m"], 5.01, atol=0.001, rtol=0)):
        raise ValueError("SODA의 기간, 위도, 경도 또는 수심이 다릅니다.")

    # 기존 NPZ와 동일하게 DAP2의 좌표 바이트 순서를 유지한다.
    shape = (len(MONTHS), len(LAT), len(LON))
    result = dict(current_lat=np.asarray(meta["lat"], dtype=">f4"),
                  current_lon=np.asarray(meta["lon"], dtype=">f4"),
                  current_months=_months(meta["time"]),
                  current_depth=np.asarray(meta["depth_m"], dtype="float64"),
                  u=np.empty(shape, dtype="<f4"), v=np.empty(shape, dtype="<f4"))
    for first, stop, name, path in _blocks(raw_dir):
        block = np.load(path, allow_pickle=False)
        _check_block(block, stop - first, path)
        values = np.array(block[:, 0], dtype="<f4", copy=True)
        values[values == np.float32(meta["missing_value"][name])] = np.nan
        if np.isinf(values).any() or (values < -1e30).any():
            raise ValueError(f"{path.name}의 결측값 처리를 확인하세요.")
        result[name][first:stop] = values
    paired = np.isfinite(result["u"]) & np.isfinite(result["v"])
    if not paired.any(axis=(1, 2)).all():
        raise ValueError("SODA에서 두 유속 성분을 모두 확인할 수 없는 달이 있습니다.")
    return result


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[0]))
    from npz_tools import main

    main("current", download, build)
