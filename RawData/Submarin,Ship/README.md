# WWII Japanese Merchant Ship Sinking Data Analysis

This project analyzes Japanese merchant ship sinkings during World War II using historical naval records and geospatial data.

## Data Sources

- **World War II Database (WW2DB)**  
  Historical information on World War II ships and events.  
  Website: https://ww2db.com/

- **Naval History and Heritage Command (NHHC)**  
  Official U.S. Navy historical records and archival materials.  
  Website: https://www.history.navy.mil/

## Attribution and Copyright

NHHC materials produced by the U.S. government are generally in the public domain unless otherwise specified.

WW2DB materials remain subject to their respective copyright and usage terms.

All original sources are credited to their respective providers. Data processing, record matching, and analysis were conducted independently for academic research purposes.

## Windows BAT 사용법

Python 3.10 이상을 설치하고 자료 옆의 `collect_*.bat`를 더블클릭합니다. SORG는 `sorg/collect_sorg.bat`, JANAC은 `collect_janac.bat`를 엽니다. `run_collector.bat`은 자동으로 실행됩니다.

- **1번**으로 기존 파일을 오프라인에서 검증합니다.
- **2번**으로 원 출처에서 자료를 다시 받아 `_rebuild` 폴더에 저장합니다.
- **3번**은 JANAC 전용입니다. 원문을 받을 수 없을 때 GitHub 보관본을 복구합니다.
