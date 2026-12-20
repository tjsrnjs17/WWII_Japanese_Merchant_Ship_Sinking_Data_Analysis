"""ERA5 일평균 유의파고를 수집해 월별 JSON으로 저장한다.

Copernicus Climate Data Store(CDS)에서 내려받은 월별 NetCDF(.nc)는
임시 폴더에 저장한다. 0.5° 격자에서 정수 위도·경도의 격자점을 골라
1° 간격으로 추출하고, 파고는 0.01m 단위로 반올림한다. 결측값은
JSON의 null로 기록하고 결과를 _rebuild/wave/dataset/YYYY-MM.json에 저장한다.

verify는 수집기 옆의 월별 JSON과 검증 목록을 대조한다. download로
수집하고 --keep-raw로 CDS 응답도 보관할 수 있다. --convert는 이미
받은 파일을 읽어 변환한다.
"""

import argparse
import csv
import hashlib
import json
import math
import os
import shutil
from collections import deque
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from getpass import getpass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep, time
from zipfile import BadZipFile, ZipFile, is_zipfile


WAVE_DIR = Path(__file__).resolve().parent
API_URL = "https://cds.climate.copernicus.eu/api"
DATASET = "derived-era5-single-levels-daily-statistics"
VARIABLE = "significant_height_of_combined_wind_waves_and_swell"
START, END = date(1940, 1, 1), date(1945, 9, 2)
LATITUDES = list(range(55, -36, -1))
LONGITUDES = list(range(90, 180))
MAX_PENDING = 3
POLL_SECONDS = 60
MIN_RETRY_SECONDS = 60

DATES_BY_MONTH = {}
for offset in range((END - START).days + 1):
    day = (START + timedelta(days=offset)).isoformat()
    DATES_BY_MONTH.setdefault(day[:7], []).append(day)


def read_key():
    key = os.environ.get("CDSAPI_KEY", "").strip()
    config = Path.home() / ".cdsapirc"
    if not key and config.is_file():
        for line in config.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition(":")
            if name.strip() == "key":
                key = value.strip().strip("\"'")
                break
    if not key:
        print("CDS에 로그인해 ERA5 이용 조건에 동의한 뒤 개인 액세스 토큰을 입력하세요.")
        print(f"https://cds.climate.copernicus.eu/datasets/{DATASET}?tab=download")
        key = getpass("CDS 개인 액세스 토큰: ").strip()
    if not key:
        raise ValueError("CDS 토큰이 필요합니다. CDSAPI_KEY 또는 ~/.cdsapirc에 설정할 수 있습니다.")
    return key


def month_request(month):
    return {
        "product_type": "reanalysis",
        "variable": [VARIABLE],
        "year": month[:4],
        "month": [month[5:]],
        "day": [day[-2:] for day in DATES_BY_MONTH[month]],
        "daily_statistic": "daily_mean",
        "time_zone": "utc+00:00",
        "frequency": "1_hourly",
        "area": [55, 90, -35, 179],
    }


def replace_text(path, text):
    partial = path.with_suffix(path.suffix + ".part")
    partial.write_text(text, encoding="utf-8")
    partial.replace(path)


def netcdf_dates(nc):
    from netCDF4 import num2date

    name = "valid_time" if "valid_time" in nc.variables else "time"
    if name not in nc.variables:
        raise ValueError("NetCDF에 valid_time 또는 time이 없습니다.")
    coord = nc[name]
    if coord.ndim != 1 or not getattr(coord, "units", None):
        raise ValueError(f"NetCDF의 {name}은 단위가 있는 1차원 시간 좌표여야 합니다.")
    decoded = num2date(coord[:], coord.units, calendar=getattr(coord, "calendar", "standard"))
    return [value.strftime("%Y-%m-%d") for value in decoded]


def read_wave_grid(nc):
    import numpy as np

    wave = nc.variables.get("swh", nc.variables.get(VARIABLE))
    time_name = "valid_time" if "valid_time" in nc.variables else "time"
    if wave is None or getattr(wave, "units", "") != "m":
        raise ValueError("NetCDF에서 미터 단위 유의파고를 확인할 수 없습니다.")

    for name in ("latitude", "longitude"):
        if name not in nc.variables or nc[name].ndim != 1 or not nc[name].size:
            raise ValueError(f"NetCDF에 유효한 1차원 {name} 좌표가 없습니다.")
    dims = [nc[name].dimensions[0] for name in (time_name, "latitude", "longitude")]
    if not set(dims).issubset(wave.dimensions):
        raise ValueError("NetCDF 파고 자료에 날짜·위도·경도 축이 필요합니다.")
    extra_dims = [name for name in wave.dimensions if name not in dims]
    if any(len(nc.dimensions[name]) != 1 for name in extra_dims):
        raise ValueError(f"예상하지 못한 파고 축 {extra_dims}")
    use = tuple(slice(None) if name in dims else 0 for name in wave.dimensions)
    remaining = [name for name in wave.dimensions if name in dims]
    grid = np.ma.asarray(wave[use], dtype="float64").filled(np.nan)
    grid = grid.transpose([remaining.index(name) for name in dims])

    for axis, name, coords in [(1, "latitude", LATITUDES), (2, "longitude", LONGITUDES)]:
        source_coords = np.asarray(nc[name][:])
        if name == "longitude":
            source_coords = source_coords % 360
        index = np.abs(source_coords[:, None] - coords).argmin(axis=0)
        if not np.allclose(source_coords[index], coords, atol=0.0001, rtol=0):
            raise ValueError(f"요청한 {name} 격자가 CDS 응답에 없습니다.")
        grid = np.take(grid, index, axis=axis)

    valid = np.isfinite(grid)
    if not valid.any(axis=(1, 2)).all() or (grid[valid] < 0).any():
        raise ValueError("하루의 파고가 모두 비었거나 음수인 값이 있습니다.")
    values = np.round(grid, 2).astype(object)
    values[~valid] = None
    return values.tolist()


@contextmanager
def open_netcdf(response_file):
    from netCDF4 import Dataset

    if is_zipfile(response_file):
        with ZipFile(response_file) as archive:
            files = [name for name in archive.namelist() if name.lower().endswith(".nc")]
            if len(files) != 1:
                raise ValueError("CDS 응답에서 단일 NetCDF 파일을 확인할 수 없습니다.")
            with Dataset("wave.nc", memory=archive.read(files[0])) as nc:
                yield nc
    else:
        with Dataset(response_file) as nc:
            yield nc


def keep_response(path, raw_dir, month):
    raw_dir.mkdir(exist_ok=True)
    suffix = ".zip" if is_zipfile(path) else ".nc"
    target = raw_dir / (month + suffix)
    if target.exists():
        if target.read_bytes() != path.read_bytes():
            raise ValueError(f"기존 {target.name}과 응답이 다릅니다. 별도 폴더에서 확인하세요.")
        return
    partial = target.with_suffix(suffix + ".part")
    shutil.copyfile(path, partial)
    partial.replace(target)


def save_month(response_file, data_dir, expected_month=None, raw_dir=None):
    # 1940년 1월과 2월 파일은 이름과 내용이 뒤바뀌어 있었다.
    with open_netcdf(response_file) as nc:
        dates = netcdf_dates(nc)
        month = dates[0][:7] if dates else ""
        if expected_month is not None and month != expected_month:
            raise ValueError(f"요청한 달은 {expected_month}이지만 응답은 {month}입니다.")
        if dates != DATES_BY_MONTH.get(month):
            raise ValueError(f"{response_file.name}의 날짜가 수집 범위 또는 해당 월의 날짜와 다릅니다.")
        body = {"date_utc": dates, "latitude": LATITUDES, "longitude": LONGITUDES,
                "swh_m": read_wave_grid(nc)}
    destination = data_dir / f"{month}.json"
    payload = json.dumps(body, separators=(",", ":"), allow_nan=False)
    if destination.exists() and destination.read_bytes() != payload.encode("utf-8"):
        raise ValueError(f"{destination.name}과 변환 결과가 달라 기존 파일을 유지했습니다.")
    if raw_dir is not None:
        keep_response(response_file, raw_dir, month)
    if not destination.exists():
        replace_text(destination, payload)
    return check_month(month, destination)


def check_month(month, path):
    raw = path.read_bytes()
    data = json.loads(raw)
    dates = DATES_BY_MONTH[month]
    if (not isinstance(data, dict) or data.get("date_utc") != dates
            or data.get("latitude") != LATITUDES or data.get("longitude") != LONGITUDES):
        raise ValueError(f"{path.name}의 날짜 또는 좌표가 다릅니다.")
    grid = data.get("swh_m")
    if not isinstance(grid, list) or len(grid) != len(dates):
        raise ValueError(f"{path.name}의 일별 격자 수가 다릅니다.")
    for day, plane in zip(dates, grid):
        if (not isinstance(plane, list) or len(plane) != len(LATITUDES)
                or any(not isinstance(row, list) or len(row) != len(LONGITUDES) for row in plane)):
            raise ValueError(f"{day}의 파고 격자 크기가 다릅니다.")
        present = False
        for row in plane:
            for value in row:
                if value is None:
                    continue
                if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
                    raise ValueError(f"{day}에 잘못된 파고가 있습니다.")
                present = True
        if not present:
            raise ValueError(f"{day}의 파고가 전부 비어 있습니다.")
    return {
        "month": month, "file": path.name, "start_utc": dates[0], "end_utc": dates[-1],
        "days": len(dates), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
    }


def verify_archive(data_dir):
    with (data_dir / "manifest.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if [row.get("month") for row in rows] != list(DATES_BY_MONTH):
        raise ValueError("manifest.csv의 월 목록이 전체 수집 기간과 다릅니다.")
    for month, row in zip(DATES_BY_MONTH, rows):
        actual = check_month(month, data_dir / f"{month}.json")
        for key, value in actual.items():
            if row.get(key) != str(value):
                raise ValueError(f"{month}.json의 {key} 값이 manifest.csv와 다릅니다.")
    print(f"검증 완료 · {len(rows)}개월 · {sum(int(row['days']) for row in rows):,}일 · 날짜, 격자, SHA-256 일치")


def write_index(data_dir, completed):
    if not completed:
        return
    rows = [completed[month] for month in DATES_BY_MONTH if month in completed]
    manifest = data_dir / "manifest.csv"
    pending = manifest.with_suffix(".csv.part")
    with pending.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    pending.replace(manifest)

    count = sum(row["days"] for row in rows)
    coverage = "Complete" if len(rows) == len(DATES_BY_MONTH) else "Partial"
    year = datetime.now(timezone.utc).year
    replace_text(data_dir / "README.md", f"""---
license: cc-by-4.0
---

# ERA5 daily significant wave height in the western Pacific and Southeast Asian waters

**{coverage}** · {len(rows)}/69 months · {count}/2,072 days.
Target period: 1940-01-01 through 1945-09-02. ERA5 begins in 1940.
See `manifest.csv` for available months, coverage and SHA-256 checksums.

Each `YYYY-MM.json` contains `date_utc`, `latitude`, `longitude`, and
`swh_m[day][latitude][longitude]`. CDS computed UTC daily means of hourly ERA5
significant height of combined wind waves and swell. Integer-degree grid points
were selected from the 0.5-degree wave grid (35°S–55°N, 90°E–179°E).
Values were rounded to 0.01 m. Missing values are JSON null.

Source · Copernicus Climate Change Service / ECMWF.
[ERA5 post-processed daily statistics](https://doi.org/10.24381/cds.4991cf48).
Contains modified Copernicus Climate Change Service information {year}.
The European Commission and ECMWF are not responsible for any use of this material.
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
""")


def retry_deadline(header, now):
    if header:
        if header.isdecimal():
            return now + max(MIN_RETRY_SECONDS, int(header))
        try:
            deadline = parsedate_to_datetime(header)
            return max(now + MIN_RETRY_SECONDS, deadline.timestamp())
        except (ValueError, TypeError, OverflowError):
            pass
    return now + MIN_RETRY_SECONDS


def submit_job(client, jobs_dir, month):
    print(f"{month} · CDS에 제출")
    remote = client.submit(DATASET, month_request(month))
    replace_text(jobs_dir / f"{month}.job", remote.request_id)
    return remote


def save_ready_job(remote, month, data_dir, completed, raw_dir):
    import requests

    result = remote.get_results()
    with TemporaryDirectory() as scratch:
        raw_file = Path(scratch) / "cds-result"
        with requests.get(result.location, stream=True, timeout=(20, 90)) as response:
            response.raise_for_status()
            with raw_file.open("wb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    output.write(chunk)
        if raw_file.stat().st_size != result.content_length:
            raise ValueError(f"{month} CDS 응답 크기가 다릅니다. 기존 작업을 다시 확인하세요.")
        completed[month] = save_month(raw_file, data_dir, month, raw_dir)
    write_index(data_dir, completed)
    print(f"{month} · {completed[month]['days']}일 저장 · {len(completed)}/69개월 완료")


def collect_months(client, months, jobs_dir, data_dir, completed, raw_dir=None):
    import requests
    from ecmwf.datastores.processing import ProcessingFailedError

    waiting = deque()
    active = {}
    for month in months:
        job_file = jobs_dir / f"{month}.job"
        if not job_file.is_file():
            waiting.append(month)
            continue
        try:
            active[month] = client.get_remote(job_file.read_text(encoding="utf-8").strip())
            print(f"{month} · 기존 CDS 작업에 다시 연결")
        except requests.HTTPError as error:
            if error.response is not None and error.response.status_code in (404, 410):
                job_file.unlink()
                raise ValueError(f"{month} CDS 작업이 만료됐습니다. 다시 실행하세요.") from None
            raise

    # 시작하면 미완료 작업이 3건이 될 때까지 제출합니다.
    while waiting and len(active) < MAX_PENDING:
        month = waiting.popleft()
        active[month] = submit_job(client, jobs_dir, month)

    while active:
        for month, remote in list(active.items()):
            job_file = jobs_dir / f"{month}.job"
            try:
                if not remote.results_ready:
                    continue
                save_ready_job(remote, month, data_dir, completed, raw_dir)
            except ProcessingFailedError:
                job_file.unlink(missing_ok=True)
                raise ValueError(f"{month} CDS 작업 실패. CDS 요청 목록에서 원인을 확인하세요.") from None
            except requests.HTTPError as error:
                if error.response is not None and error.response.status_code in (404, 410):
                    job_file.unlink(missing_ok=True)
                    raise ValueError(f"{month} CDS 작업 또는 다운로드가 만료됐습니다. 다시 실행하세요.") from None
                raise
            job_file.unlink(missing_ok=True)
            del active[month]
            # 제출 순서와 관계없이 파일 하나가 저장되면 다음 한 건을 채웁니다.
            if waiting and len(active) < MAX_PENDING:
                next_month = waiting.popleft()
                active[next_month] = submit_job(client, jobs_dir, next_month)
        if active:
            print(f"CDS 미완료 {' · '.join(active)} · {POLL_SECONDS}초 후 확인")
            sleep(POLL_SECONDS)


def download(root, missing, completed, keep_raw):
    import requests
    from ecmwf.datastores import Client

    jobs_dir = root / "jobs"
    limited_until = jobs_dir / "rate_limit_until.txt"
    if limited_until.exists():
        deadline = float(limited_until.read_text(encoding="utf-8"))
        if deadline > time():
            retry_at = datetime.fromtimestamp(deadline, tz=timezone.utc).astimezone()
            raise ValueError(f"서버 대기 시간은 {retry_at:%Y-%m-%d %H:%M:%S %Z}까지입니다.")
    try:
        client = Client(url=API_URL, key=read_key(), maximum_tries=1, timeout=(20, 90))
        collect_months(client, missing, jobs_dir, root / "dataset", completed,
                       root / "raw" if keep_raw else None)
    except requests.HTTPError as error:
        response = error.response
        if response is not None and response.status_code == 429:
            retry_at = retry_deadline(response.headers.get("Retry-After"), time())
            replace_text(limited_until, str(retry_at))
            local_time = datetime.fromtimestamp(retry_at, tz=timezone.utc).astimezone()
            raise ValueError(f"CDS 요청 제한. {local_time:%Y-%m-%d %H:%M:%S %Z} 이후 다시 실행하세요.") from None
        status = response.status_code if response is not None else "오류"
        raise ValueError(f"CDS HTTP {status}. CDS 계정의 요청과 이용 조건을 확인하세요.") from None
    except requests.RequestException:
        raise ValueError("연결이 끊겼습니다. CDS 요청 목록을 확인한 뒤 다시 실행하세요.") from None


def inspect_months(data_dir):
    completed = {}
    for month in DATES_BY_MONTH:
        path = data_dir / f"{month}.json"
        if path.is_file():
            completed[month] = check_month(month, path)
    # 재개하면서 이미 저장한 파일의 변경을 새 검증 목록으로 덮지 않는다.
    manifest = data_dir / "manifest.csv"
    if manifest.is_file():
        with manifest.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                month = row.get("month")
                if month not in DATES_BY_MONTH or not row.get("sha256"):
                    raise ValueError("기존 manifest.csv의 월과 SHA-256을 확인하세요.")
                if month in completed and completed[month]["sha256"] != row["sha256"]:
                    raise ValueError(f"{month}.json이 기존 manifest.csv와 달라 중단했습니다.")
    missing = [month for month in DATES_BY_MONTH if month not in completed]
    print(f"{len(completed)}/69개월 · {sum(row['days'] for row in completed.values()):,}/2,072일 저장")
    print(f"저장 위치 {data_dir}")
    if missing:
        print(f"다음 수집 월 {missing[0]} · 남은 요청 {len(missing)}건")
    return completed, missing


def run(args):
    if args.verify:
        return verify_archive(args.verify)
    data_dir = args.root / "dataset"
    if args.status:
        inspect_months(data_dir)
        return

    jobs_dir = args.root / "jobs"
    if any(folder.resolve() == WAVE_DIR for folder in (data_dir, jobs_dir, args.root / "raw")):
        raise ValueError("원본 자료 보호를 위해 --root로 다른 작업 폴더를 지정하세요.")
    jobs_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(exist_ok=True)
    with (jobs_dir / "collector.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError("이 폴더에서 수집기가 이미 실행 중입니다.") from None

        completed, missing = inspect_months(data_dir)
        if args.convert:
            for path in args.convert:
                row = save_month(path, data_dir)
                completed[row["month"]] = row
                write_index(data_dir, completed)
                print(f"{path.name} → {row['file']} · {row['days']}일")
            return
        write_index(data_dir, completed)
        if missing:
            download(args.root, missing, completed, args.keep_raw)
        verify_archive(data_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(description="대전기 ERA5 일평균 유의파고 수집")
    parser.add_argument("action", nargs="?", choices=("verify", "download"),
                        help="수집기 옆의 월별 JSON 대조(기본) 또는 CDS에서 수집 후 변환")
    parser.add_argument("--root", type=Path, help="작업 폴더(기본값은 수집기 옆 _rebuild/wave)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true", help="저장한 데이터와 다음 수집 월만 확인")
    mode.add_argument("--verify", type=Path, metavar="DIR", help="기존 69개월 JSON과 manifest.csv를 읽기 전용으로 대조")
    mode.add_argument("--convert", type=Path, nargs="+", metavar="FILE", help="기존 월별 NetCDF 또는 ZIP만 변환")
    mode.add_argument("--keep-raw", action="store_true", help="새로 받는 응답 파일을 raw 폴더에도 저장")
    args = parser.parse_args(argv)
    if args.action == "verify" and (args.keep_raw or args.status or args.convert):
        parser.error("verify는 --keep-raw, --status, --convert와 함께 사용할 수 없습니다.")
    if args.action == "download" and (args.verify or args.status or args.convert):
        parser.error("download는 --verify, --status, --convert와 함께 사용할 수 없습니다.")
    if args.action == "verify" or not (args.action or args.root or args.keep_raw or args.status or args.convert):
        args.verify = args.verify or WAVE_DIR
    args.root = args.root or WAVE_DIR / "_rebuild" / "wave"
    try:
        run(args)
    except KeyboardInterrupt:
        print("\n중지했습니다. 다시 실행하면 저장된 작업부터 이어집니다.")
        return 130
    except ModuleNotFoundError as error:
        print(f"{error.name} 모듈이 없습니다. RawData/requirements.txt의 패키지를 설치하세요.")
        return 1
    except (OSError, ValueError, EOFError, BadZipFile) as error:
        print(f"수집 중단 · {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
