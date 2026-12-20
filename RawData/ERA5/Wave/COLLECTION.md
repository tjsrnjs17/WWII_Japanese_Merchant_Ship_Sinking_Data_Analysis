# ERA5 일평균 유의파고 수집과 월별 JSON 변환

[분석에 사용한 파고 자료](README.md)는 1940년 1월 1일부터 1945년 9월 2일까지 69개월, 2,072일입니다. EDA 노트북은 변환한 JSON을 읽으므로 CDS 계정 없이 실행할 수 있습니다.

## 기존 자료 확인

Windows에서는 파고 자료 옆의 [collect_era5_wave.bat](collect_era5_wave.bat)을 더블클릭하고 **1**을 선택합니다. 명령으로 실행하려면 이 문서가 있는 `RawData/ERA5/Wave` 폴더에서 다음과 같이 입력합니다. 검증에는 Python 표준 라이브러리만 사용하며 파일을 바꾸거나 네트워크에 접속하지 않습니다.

```sh
python collect_era5_wave.py verify
```

월별 날짜와 격자 크기, 파고의 유효성을 검사하고 파일 크기와 SHA-256을 [manifest.csv](manifest.csv)와 대조합니다. 이 목록은 변환이 끝난 JSON을 기준으로 작성했습니다. 다른 폴더를 확인하려면 `verify` 대신 `--verify 폴더경로`를 사용합니다.

## 파고를 구한 방법

[Copernicus Climate Data Store의 ERA5 일별 통계](https://cds.climate.copernicus.eu/datasets/derived-era5-single-levels-daily-statistics?tab=overview)를 사용했습니다. [수집 코드](collect_era5_wave.py)의 `month_request`에서 요청 조건을 확인할 수 있습니다.

| 항목 | 설정 |
|---|---|
| 자료 | `derived-era5-single-levels-daily-statistics`, `reanalysis` |
| 변수 | `significant_height_of_combined_wind_waves_and_swell` (`swh`, m) |
| 시간 | CDS에서 한 시간 간격의 자료로 계산한 UTC 일평균 |
| 해역 | 북위 55°부터 남위 35°까지, 동경 90°부터 179°까지 |
| 격자 | 원자료의 0.5° 격자에서 위도와 경도가 정수인 지점만 선택. 하루 91행 × 90열 |
| 저장 | 월별 `YYYY-MM.json`, 파고는 0.01m 단위로 반올림, 결측값은 `null` |

1940년 1월부터 3월까지는 NetCDF를 따로 받았습니다. 1월과 2월의 파일명이 뒤바뀌어 있어 파일 안에 기록된 날짜로 월을 구분했습니다. 4월부터는 월별 요청을 자동화했습니다. 복원한 수집기는 빈 폴더에서 1월부터 시작하며 이미 변환한 달은 건너뜁니다.

`save_month`에서 시간 좌표(`valid_time` 또는 `time`)를 확인합니다. `read_wave_grid`에서 축 순서를 날짜·위도·경도로 맞춘 뒤 1° 간격의 지점을 선택합니다. 인접한 값을 평균하거나 보간하지 않습니다. `swh_m[d][i][j]`는 `date_utc[d]`, `latitude[i]`, `longitude[j]`에 해당합니다. 위도는 북쪽부터, 경도는 서쪽부터 정렬합니다.

## 직접 변환하거나 다시 받기

Windows에서는 `collect_era5_wave.bat`에서 **2**를 선택하면 수집에 필요한 패키지를 가상 환경에 설치하고 CDS에 요청합니다. 아래 명령에서도 `python collect_era5_wave.py` 대신 `collect_era5_wave.bat`을 쓸 수 있습니다. Python으로 직접 실행하려면 Python 3.10 이상에서 `python -m pip install -r ../../requirements.txt`로 패키지를 설치하세요.

**이미 받은 파일이 있는 경우**

```sh
python collect_era5_wave.py --convert January.nc February.nc March.zip
python collect_era5_wave.py --status
```

예시 파일명을 실제 경로로 바꾸세요. ZIP 하나에는 NetCDF 파일이 하나만 있어야 합니다. 지정한 파일만 변환하고 원본은 유지합니다. 기존 JSON과 변환 결과가 다르면 덮어쓰지 않습니다.

**CDS에서 받는 경우**

[CDS 안내](https://cds.climate.copernicus.eu/how-to-api)에 따라 개인 액세스 토큰을 준비하고 자료 이용 조건에 동의하세요. 토큰은 `CDSAPI_KEY`, 홈 폴더의 `.cdsapirc`, 실행 중 숨김 입력 순으로 확인합니다. 토큰을 노트북이나 저장소에 적지 마세요.

```sh
python collect_era5_wave.py download --keep-raw
```

위 명령은 CDS의 응답 파일도 보관합니다. `--keep-raw`를 생략하면 임시 폴더에 받은 원본은 변환 후 삭제됩니다. 작업 폴더는 기본적으로 수집기 옆의 `_rebuild/wave/`입니다. 이미 완료한 달까지 새로 받으려면 `download --root new_run --keep-raw`로 새 작업 폴더를 지정하세요.

- `dataset/`에 월별 JSON, 검증 목록과 출처 안내를 저장합니다. 노트북이 읽는 기존 JSON은 그대로 둡니다.
- `raw/`에 `--keep-raw`로 받은 NetCDF 또는 ZIP을 저장합니다.
- `jobs/`에 작업 번호와 요청 제한 대기 시각을 남깁니다. 재시작하면 기존 작업을 이어받습니다.

미완료 요청은 최대 3건입니다. 60초 간격으로 상태를 확인하고 한 달치 저장이 끝나면 다음 달을 요청합니다. 서버가 요청을 제한하면 안내된 시각 이후에 다시 실행하세요.

## 테스트와 출처

`python test_collect_era5_wave.py`는 모의 NetCDF와 ZIP으로 날짜 판별, 격자 선택, 반올림, 결측 처리와 이어받기를 검사합니다. CDS에 접속하지 않습니다. 반올림한 JSON만으로 원래 0.5° 격자 전체나 반올림 전의 값을 복구할 수는 없습니다.

Copernicus Climate Change Service / ECMWF. [ERA5 post-processed daily statistics on single levels](https://doi.org/10.24381/cds.4991cf48). [자료 이용 조건](../LICENSE) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Contains modified Copernicus Climate Change Service information 2026.
The European Commission and ECMWF are not responsible for any use of this material.
