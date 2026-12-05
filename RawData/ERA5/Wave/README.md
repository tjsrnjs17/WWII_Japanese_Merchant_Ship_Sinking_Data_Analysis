---
license: cc-by-4.0
---

# ERA5 daily significant wave height in the western Pacific and Southeast Asian waters

**Complete** · 69/69 months · 2072/2,072 days.
Target period: 1940-01-01 through 1945-09-02. ERA5 begins in 1940.
See `manifest.csv` for available months, coverage and SHA-256 checksums.

Each `YYYY-MM.json` contains `date_utc`, `latitude`, `longitude`, and
`swh_m[day][latitude][longitude]`. CDS computed UTC daily means of hourly ERA5
significant height of combined wind waves and swell. Integer-degree grid points
were selected from the 0.5-degree wave grid (35°S–55°N, 90°E–179°E).
Values were rounded to 0.01 m. Missing values are JSON null.

Source · Copernicus Climate Change Service / ECMWF.
[ERA5 post-processed daily statistics](https://doi.org/10.24381/cds.4991cf48).
Contains modified Copernicus Climate Change Service information 2026.
The European Commission and ECMWF are not responsible for any use of this material.
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
