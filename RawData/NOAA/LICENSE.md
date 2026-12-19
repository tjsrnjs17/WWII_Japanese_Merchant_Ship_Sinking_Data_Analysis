# NOAA 20CRv3 전운량 자료 이용 조건

이 안내는 같은 폴더의 [noaa_cloud_report_grid.npz](noaa_cloud_report_grid.npz)에 적용됩니다. [NOAA PSL의 20CRv3 배포 안내](https://psl.noaa.gov/data/gridded/data.20thC_ReanV3.html)에 따르면 NOAA는 이 자료에 대해 [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/)을 적용합니다. 복제, 수정, 재배포와 상업적 이용이 가능합니다. NOAA PSL은 자료를 이용한 문서와 논문에 제공처와 연구 지원 기관을 밝혀 줄 것을 요청합니다.

## 출처와 연구 지원

NOAA-CIRES-DOE Twentieth Century Reanalysis, version 3 (20CRv3). Data supplied by the [NOAA Physical Sciences Laboratory](https://psl.noaa.gov/), Boulder, Colorado, USA.

The 20CRv3 project received support from the U.S. Department of Energy’s Office of Science (Biological and Environmental Research), NOAA’s Climate Program Office, and the Physical Sciences Laboratory of NOAA’s Earth System Research Laboratory.

## 가공 내용

[1941~1945년 일평균 전운량 자료](https://downloads.psl.noaa.gov/Datasets/20thC_ReanV3/Dailies/miscSI/)에서 분석에 필요한 날짜와 1° 격자 조합 3,144개를 추출했습니다. 이 가운데 한 지점의 전운량은 결측입니다. 변수 `tcdc.eatm`은 대기 전체의 구름이 하늘을 덮은 비율(%)입니다. UTC 날짜별 재분석값이므로 교전 순간의 관측과 다를 수 있습니다.

파일에는 날짜(`day`), 위도(`lat`), 경도(`lon`, 동경 0~360° 체계), 전운량(`cloud_pct`)만 들어 있습니다. 노트북이 보고 날짜와 좌표에 맞춰 이 값을 연결합니다.

SHA-256 `2e2733b3cff18d8d29d0380669f3edac5321850bf3af55f5bd7bc300ee794f12`
