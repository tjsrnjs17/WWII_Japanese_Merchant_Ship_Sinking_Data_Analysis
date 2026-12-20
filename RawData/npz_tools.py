"""자료별 수집기가 공통으로 사용하는 CLI와 NPZ 검증 함수."""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile


DATA = Path(__file__).resolve().parent
FILES = {
    "depth": ("GEBCO/depth.npz", "4e75361abf11974290974c696823f7c4df9635489e57159a7b15ef3a7790dbe4"),
    "current": ("soda_currents_0p5deg.npz", "7a03aecb69993a1b610844d8752c6a02a18120197db43c83c5facc0e316047a4"),
    "cloud": ("NOAA/noaa_cloud_report_grid.npz", "2e2733b3cff18d8d29d0380669f3edac5321850bf3af55f5bd7bc300ee794f12"),
}


def check_reference(path, expected):
    blob = path.read_bytes()
    if sha256(blob).hexdigest() != expected:
        raise ValueError(f"v5에서 사용한 파일과 SHA-256이 다릅니다. {path}")
    return blob


def confirm_arrays(payload, reference):
    """압축 방식만 다른 경우에도 배열의 이름, 자료형, 크기, 값은 같아야 한다."""
    import numpy as np

    with np.load(BytesIO(payload), allow_pickle=False) as new, np.load(BytesIO(reference), allow_pickle=False) as old:
        if set(new.files) != set(old.files):
            raise ValueError("원본과 NPZ의 배열 이름이 다릅니다.")
        for key in old.files:
            a, b = new[key], old[key]
            if a.dtype != b.dtype or not np.array_equal(a, b, equal_nan=a.dtype.kind == "f"):
                raise ValueError(f"{key}의 자료형, 크기 또는 값이 v5와 다릅니다.")


def save_checked(kind, arrays, data_dir, output):
    import numpy as np

    relative, expected = FILES[kind]
    buf = BytesIO()
    np.savez_compressed(buf, **arrays)
    payload = buf.getvalue()
    digest = sha256(payload).hexdigest()
    if digest == expected:
        print(f"{kind} · v5와 SHA-256 일치 · {digest}")
    else:
        # 운영체제, Python, 압축 라이브러리에 따라 같은 배열의 ZIP 바이트가 달라질 수 있다.
        reference = data_dir / relative
        if not reference.is_file():
            raise ValueError(f"{kind} 해시가 달라 배열 대조용 파일이 필요합니다. {reference}")
        confirm_arrays(payload, check_reference(reference, expected))
        print(f"{kind} · 배열은 일치하지만 파일 해시가 다릅니다. v5에는 기존 파일을 사용하세요.")

    target = output / Path(relative).name
    if target.resolve() in {(DATA / relative).resolve(), (data_dir / relative).resolve()}:
        raise ValueError("기존 RawData를 보호하기 위해 --output에 별도 경로를 지정하세요.")
    target.parent.mkdir(exist_ok=True, parents=True)
    if target.exists():
        if target.read_bytes() != payload:
            raise FileExistsError(f"기존 파일과 다릅니다. 다른 --output을 지정하세요. {target}")
    else:
        with target.open("xb") as stream:
            stream.write(payload)
    print(f"저장 파일  {target}")


def main(kind, download, build):
    """수집기와 같은 폴더의 원본을 검증하고, 새 결과는 별도 폴더에 둔다."""
    relative, digest = FILES[kind]
    work = (DATA / relative).parent / "_rebuild" / kind
    parser = argparse.ArgumentParser(description=f"{Path(relative).name} 자료 수집 및 검증")
    parser.add_argument("action", choices=["verify", "build", "download"], nargs="?", default="verify",
                        help="기존 파일 확인, 오프라인 변환, 수집 후 변환 중 하나를 선택")
    parser.add_argument("--raw-dir", type=Path, default=work / "raw", help="원자료 폴더")
    parser.add_argument("--output", type=Path, default=work / "prepared", help="새 NPZ 저장 폴더")
    parser.add_argument("--data-dir", type=Path, default=DATA, help="기존 파일을 대조할 RawData 폴더")
    if kind == "cloud":
        parser.add_argument("--sorg-dir", type=Path, help="잠수함별 SORG HTML 원문 폴더")
    args = parser.parse_args()
    try:
        if args.action == "verify":
            check_reference(args.data_dir / relative, digest)
            print(f"{relative} · v5와 SHA-256 일치")
            return
        if args.action == "download":
            download(args.raw_dir)
        if kind == "cloud":
            sorg_dir = args.sorg_dir or args.data_dir / "Submarin,Ship" / "sorg"
            arrays = build(args.raw_dir, sorg_dir)
        else:
            arrays = build(args.raw_dir)
        save_checked(kind, arrays, args.data_dir, args.output)
    except ModuleNotFoundError as error:
        parser.exit(1, f"{error.name} 모듈이 없습니다. 수집기 실행에 필요한 패키지를 설치하세요.\n")
    except (OSError, ValueError, BadZipFile, RuntimeError, KeyError) as error:
        parser.exit(1, f"작업 중단 · {error}\n")
