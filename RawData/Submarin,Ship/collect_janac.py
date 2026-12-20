"""미 해군 NHHC에서 JANAC 1947 원문을 받거나 v5의 보관본을 복구한다."""

import re
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError

from html_tools import JANAC_LF, check_file, fetch, run_collector


ORIGINAL = (
    "https://www.history.navy.mil/research/library/online-reading-room/"
    "title-list-alphabetically/j/japanese-naval-merchant-shipping-losses-wwii.html"
)
ARCHIVE = (
    "https://raw.githubusercontent.com/tjsrnjs17/WWII_Japanese_Merchant_Ship_Sinking_Data_Analysis/"
    "0f9b1101da1959dd711734ed5bcb50e4299f6f2a/RawData/Submarin%2CShip/janac_1947.html"
)
DOCUMENT = Path("janac_1947.html")


def check_contents(raw):
    html = raw.decode("utf-8", errors="replace")
    text = " ".join(re.sub(r"<[^>]+>", " ", html).lower().split())
    headings = [
        "joint army-navy assessment committee",
        "japanese merchant vessel sunk during world war ii (chronological)",
        "date name of vessel type of vessel",
        "sunk by individual united states submarines",
        "by united states submarines uss albacore date name of vessel",
    ]
    if any(heading not in text for heading in headings):
        raise ValueError("JANAC 보고서의 상선 손실 연표와 잠수함별 부록을 확인하세요.")
    return sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def check_archive(raw):
    digest = check_contents(raw)
    if digest != JANAC_LF:
        raise ValueError("JANAC 보관본과 v5의 SHA-256이 다릅니다.")
    return digest


def collect(args, folder, reference):
    if reference is not None:
        raw = check_file(folder / DOCUMENT, reference, reference=True)
        check_archive(raw)
    elif args.action == "archive":
        print("GitHub의 v5 보관본에서 복구합니다.")
        fetch(folder, DOCUMENT, ARCHIVE, check_archive)
    else:
        print(f"미 해군 NHHC 원문을 요청합니다. {ORIGINAL}")
        try:
            digest = fetch(folder, DOCUMENT, ORIGINAL, check_contents)
        except HTTPError as error:
            raise ValueError(f"NHHC 응답 HTTP {error.code}. v5 보관본은 archive로 복구하세요.") from error
        if digest != JANAC_LF:
            print("수집한 문서가 v5 보관본과 다릅니다. 분석 전에 본문을 대조하세요.")
            return
    print("JANAC · 원문 1개 · 줄바꿈 통일 후 v5와 SHA-256 일치")


if __name__ == "__main__":
    run_collector("JANAC 상선 손실 연표와 잠수함별 부록 수집 및 검증", collect)
