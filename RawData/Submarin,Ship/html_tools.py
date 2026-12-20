"""SORG와 JANAC의 원문 및 공동 수집 목록 관리."""

import argparse
import csv
import io
import os
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen


HOME = Path(__file__).resolve().parent
MANIFEST = Path("sorg/manifest.csv")
FIELDS = ["filename", "source_id", "source_url", "retrieved_at_utc", "bytes", "sha256"]
V5_MANIFEST = "5e3f265314373a0db11943cbe675eae0f476f0a203c0dbf34363ab6e8ceb44c0"
JANAC_LF = "d58a54e6bb90bb7606a7c6ad617eaa9127259e06bf240f23a2fed21902b8b3f2"


def read_manifest(folder, reference=False):
    path = folder / MANIFEST
    if not reference and not path.exists():
        return {}
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if reference and sha256(raw).hexdigest() != V5_MANIFEST:
        raise ValueError(f"v5의 수집 목록과 다릅니다. {path}")

    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if reader.fieldnames != FIELDS:
        raise ValueError(f"수집 목록의 열을 확인하세요. {path}")
    records = {}
    for row in reader:
        name = row["filename"]
        if not all(row.get(field) for field in FIELDS) or name in records or name != row["source_id"] + ".html":
            raise ValueError(f"수집 목록의 {reader.line_num}행을 확인하세요. {path}")
        records[name] = row
    return records


def check_file(path, records, reference=False):
    record = records.get(path.name)
    if record is None:
        raise ValueError(f"수집 목록에 파일이 없습니다. {path.name}")
    raw = path.read_bytes()
    if len(raw) == int(record["bytes"]) and sha256(raw).hexdigest() == record["sha256"]:
        return raw
    # Git이 HTML의 줄바꿈을 바꿔 체크아웃하는 경우가 있다.
    if reference:
        lf = raw.replace(b"\r\n", b"\n")
        expected = JANAC_LF if path.name == "janac_1947.html" else record["sha256"]
        if sha256(lf).hexdigest() == expected:
            return raw
    raise ValueError(f"수집 목록과 파일의 크기 또는 SHA-256이 다릅니다. {path}")


def save_record(folder, path, url, raw):
    # 두 수집기가 같은 목록을 사용하므로 저장할 때만 잠근다.
    manifest = folder / MANIFEST
    manifest.parent.mkdir(parents=True, exist_ok=True)
    with manifest.with_suffix(".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)

        records = read_manifest(folder)
        if path.name in records or path.exists():
            raise FileExistsError(f"이미 수집한 파일입니다. {path}")
        records[path.name] = {
            "filename": path.name,
            "source_id": path.stem,
            "source_url": url,
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "bytes": len(raw),
            "sha256": sha256(raw).hexdigest(),
        }
        with TemporaryDirectory(dir=manifest.parent) as directory:
            pending = Path(directory) / "manifest.csv"
            with pending.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS)
                writer.writeheader()
                writer.writerows(records.values())
            new_page = Path(directory) / path.name
            new_page.write_bytes(raw)
            new_page.replace(path)
            pending.replace(manifest)


def fetch(folder, relative, url, validate):
    path = folder / relative
    if (folder / MANIFEST).resolve() == (HOME / MANIFEST).resolve() or path.resolve() == (HOME / relative).resolve():
        raise ValueError("기존 자료를 보호하기 위해 --output에 별도 폴더를 지정하세요.")
    records = read_manifest(folder)
    if path.name in records:
        if records[path.name]["source_url"] != url:
            raise ValueError("이전 수집 주소와 다릅니다. 새 --output 폴더를 지정하세요.")
        return validate(check_file(path, records))
    if path.exists():
        raise FileExistsError(f"목록에 없는 기존 파일입니다. 다른 --output을 지정하세요. {path}")

    request = Request(url, headers={"User-Agent": "NavalEDA/1.0 (historical data research)"})
    with urlopen(request, timeout=40) as response:
        if response.status != 200:
            raise ValueError(f"HTTP {response.status} · {url}")
        raw = response.read()
    result = validate(raw)
    save_record(folder, path, url, raw)
    print(f"저장 · {path} · {len(raw):,}바이트")
    return result


def run_collector(description, collect, sorg=False):
    parser = argparse.ArgumentParser(description=description)
    actions = ["verify", "download"] if sorg else ["verify", "download", "archive"]
    help_text = "verify는 v5 원문 검증, download는 원 출처 수집"
    if not sorg:
        help_text += ", archive는 JANAC 보관본 복구"
    parser.add_argument("action", choices=actions, nargs="?", default="verify", help=help_text)
    parser.add_argument("--output", type=Path, help="새 원문을 저장할 폴더 (기본값은 Submarin,Ship/_rebuild)")
    parser.add_argument("--data-dir", type=Path, help="검증할 Submarin,Ship 폴더 (기본값은 기존 자료 폴더)")
    if sorg:
        parser.add_argument("--hull", type=int, help="한 척만 처리할 때 쓸 함번. 예시 78")
    args = parser.parse_args()
    if args.action == "verify" and args.output:
        parser.error("검증할 폴더는 --data-dir으로 지정하세요.")
    if args.action != "verify" and args.data_dir:
        parser.error("새 원문을 저장할 폴더는 --output으로 지정하세요.")
    try:
        if args.action == "verify":
            collect(args, args.data_dir or HOME, read_manifest(HOME, reference=True))
        else:
            collect(args, args.output or HOME / "_rebuild", None)
    except KeyboardInterrupt:
        parser.exit(130, "중지했습니다. 같은 명령으로 이어서 수집할 수 있습니다.\n")
    except (OSError, ValueError, csv.Error, HTTPException) as error:
        parser.exit(1, f"작업 중단 · {error}\n")
