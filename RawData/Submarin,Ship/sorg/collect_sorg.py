"""Combined Fleet의 SORG 색인에서 잠수함별 공격 전사표를 수집한다."""

import re
import sys
from pathlib import Path
from time import sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from html_tools import check_file, fetch, run_collector


INDEX = "https://www.combinedfleet.com/sorg.php"
TABLE_COLUMNS = [
    "Patrol Number", "Date", "Hour (00-23)", "Operational Command", "Latitude", "Longitude",
    "Approach Light Condition", "Approach Image Method", "Approach Surfaced or Submerged",
    "Attack Light Condition", "Attack Image Method", "Attack Surfaced or Submerged",
    "Weapon Used", "Number of Torpedoes Fired", "Number of Torpedo Hits Claimed",
    "Target Type", "Result", "Estimated Target Tonnage",
]


def index_hulls(raw):
    html = raw.decode("utf-8", errors="replace")
    listing = re.search(r"""<div\b[^>]*id=['"]shipListDiv['"][^>]*>(.*?)</div>""", html, re.I | re.S)
    if not listing:
        raise ValueError("SORG 색인에 잠수함 목록이 없습니다.")
    links = re.findall(r"""href=['"]\?q=(\d+)['"][^>]*>[^<]*\(SS-(\d+)\)""", listing[1])
    hulls = set()
    for query, label in links:
        if query != label or int(query) in hulls:
            raise ValueError(f"색인의 링크와 함번을 확인하세요. {query}, SS-{label}")
        hulls.add(int(query))
    if len(hulls) != 237:
        raise ValueError(f"잠수함이 v5의 237척과 다릅니다. 색인에서 {len(hulls)}척을 찾았습니다.")
    return sorted(hulls)


def count_reports(raw, hull):
    html = raw.decode("utf-8", errors="replace")
    heading = re.search(rf"<h3>[^<]*\(SS-{hull}\)</h3>", html, re.I)
    if not heading:
        raise ValueError(f"전사표의 잠수함이 SS-{hull}과 다릅니다.")
    table, end, _ = html[heading.end():].partition("</table>")
    columns = re.findall(r"<th>(.*?)</th>", table, re.I | re.S)
    if not end or columns != TABLE_COLUMNS:
        raise ValueError(f"SS-{hull} 전사표의 18개 열을 확인하세요.")
    reports = re.findall(r"<tr>(.*?)</tr>", table, re.I | re.S)[1:]
    if not reports or any(row.count("<td>") != len(columns) for row in reports):
        raise ValueError(f"SS-{hull} 전사표의 행을 확인하세요.")
    return len(reports)


def collect(args, folder, reference):
    index = Path("sorg/sorg_index.html")
    if reference is None:
        hulls = fetch(folder, index, INDEX, index_hulls)
    else:
        hulls = index_hulls(check_file(folder / index, reference, reference=True))
    if args.hull is not None:
        if args.hull not in hulls:
            raise ValueError(f"색인에 SS-{args.hull}이 없습니다.")
        hulls = [args.hull]

    total = 0
    for hull in hulls:
        relative = Path("sorg") / f"sorg_ss{hull}.html"
        if reference is None:
            if not (folder / relative).exists():
                sleep(1.5)
            url = f"{INDEX}?q={hull}"
            total += fetch(folder, relative, url, lambda data: count_reports(data, hull))
        else:
            raw = check_file(folder / relative, reference, reference=True)
            total += count_reports(raw, hull)
    if args.hull is None and total != 6168:
        raise ValueError(f"전사표 {total:,}행을 찾았습니다. v5의 6,168행과 다릅니다.")
    print(f"SORG · 색인 1개 · 전사표 {len(hulls)}개 · 보고 {total:,}행")


if __name__ == "__main__":
    run_collector("SORG 잠수함별 전사표 수집 및 검증", collect, sorg=True)
