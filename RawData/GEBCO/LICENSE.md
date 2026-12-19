# GEBCO 2020 수심 자료 이용 조건

이 안내는 같은 폴더의 [depth.npz](depth.npz)에 적용됩니다. GEBCO는 격자를 퍼블릭 도메인으로 공개하며 복제, 수정, 재배포와 상업적 이용을 허용합니다. 사용할 때는 출처를 밝혀야 합니다. 자료와 출처를 왜곡하거나 GEBCO, 국제수로기구(IHO), 정부간해양학위원회(IOC)가 이 분석을 승인하거나 후원한 것처럼 표시할 수 없습니다.

**항해나 해상 안전 판단에 사용하지 마세요.** 격자에는 보간값이 포함되며 정확성과 완전성이 보장되지 않습니다. 원기관의 [이용 조건 및 면책 조항](https://www.gebco.net/data-products/gridded-bathymetry/terms-of-use)이 적용됩니다.

## 출처와 가공 내용

GEBCO Compilation Group (2020). [GEBCO 2020 Grid](https://doi.org/10.5285/a29c5465-b138-234d-e053-6c86abc040b9).

[GEBCO 2020 원자료](https://www.gebco.net/data-products/gridded-bathymetry-data/gebco-2020)를 [NOAA CoastWatch ERDDAP](https://coastwatch.pfeg.noaa.gov/erddap/griddap/GEBCO_2020.html)에서 받아 분석 해역을 0.25° 간격으로 추출했습니다. 이 저장소에서 만든 부분 격자입니다. 전쟁 당시의 실측 수심을 뜻하지 않습니다.

파일에는 위도와 경도 배열(`depth_lat`, `depth_lon`)과 360 × 360개 지점의 표고(`elevation`, m)가 있습니다. 해저의 표고는 음수이며 노트북에서는 부호를 바꿔 수심으로 표시합니다.

SHA-256 `4e75361abf11974290974c696823f7c4df9635489e57159a7b15ef3a7790dbe4`
