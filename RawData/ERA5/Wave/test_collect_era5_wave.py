"""CDS에 접속하지 않고 월별 변환, 오류 처리, 요청 순서를 검사한다."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from netCDF4 import Dataset
import numpy as np

import collect_era5_wave as wave


def make_sample(path):
    """마지막 이틀을 모의한다. 위도는 남쪽부터, 파고 배열은 경도부터 기록한다."""
    with Dataset(path, "w") as nc:
        for name, values in [("valid_time", [0, 24]), ("latitude", np.arange(-35, 55.5, .5)),
                             ("longitude", np.arange(90, 179.5, .5))]:
            nc.createDimension(name, len(values))
            nc.createVariable(name, "f8", (name,))[:] = values
        nc["valid_time"].units = "hours since 1945-09-01"
        z = nc.createVariable("swh", "f4", ("longitude", "valid_time", "latitude"), fill_value=-9999.)
        z.units = "m"
        z[:] = 15.
        z[::2, :, ::2] = 1.234
        z[0, 0, -1] = 2.718
        z[2, 0, -1] = -9999.
        z[-1, 1, 0] = 4.567


class WaveTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_requests(self):
        self.assertEqual(len(wave.DATES_BY_MONTH), 69)
        self.assertEqual(sum(map(len, wave.DATES_BY_MONTH.values())), 2072)
        self.assertEqual(wave.month_request("1940-02")["day"][-1], "29")
        self.assertEqual(wave.month_request("1945-09")["day"], ["01", "02"])
        self.assertEqual(wave.month_request("1940-01")["area"], [55, 90, -35, 179])

    def test_verify_uses_adjacent_data_without_creating_files(self):
        with patch.object(wave, "WAVE_DIR", self.root), patch.object(wave, "verify_archive") as verify:
            for arguments in ([], ["verify"]):
                self.assertEqual(wave.main(arguments), 0)
                verify.assert_called_once_with(self.root)
                verify.reset_mock()
            other = self.root / "other"
            self.assertEqual(wave.main(["--verify", str(other)]), 0)
            verify.assert_called_once_with(other)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_download_and_convert_use_separate_directory(self):
        work = self.root / "_rebuild" / "wave"
        original = self.root / "manifest.csv"
        original.write_bytes(b"original")
        with patch.object(wave, "WAVE_DIR", self.root), patch.object(wave, "download") as download:
            self.assertEqual(wave.main(["--status"]), 0)
            self.assertFalse(work.exists())
            with patch.object(wave, "verify_archive") as verify:
                self.assertEqual(wave.main(["download", "--keep-raw"]), 0)
                download.assert_called_once_with(work, list(wave.DATES_BY_MONTH), {}, True)
                verify.assert_called_once_with(work / "dataset")
            sample = self.root / "sample.nc"
            make_sample(sample)
            self.assertEqual(wave.main(["--convert", str(sample)]), 0)
            self.assertTrue((work / "dataset/1945-09.json").is_file())
            self.assertEqual(original.read_bytes(), b"original")
            self.assertFalse((self.root / "1945-09.json").exists())
            self.assertEqual(download.call_count, 1)

    def test_original_cannot_be_used_as_output(self):
        original = self.root / "dataset"
        original.mkdir()
        with patch.object(wave, "WAVE_DIR", original), patch.object(wave, "download") as download:
            self.assertEqual(wave.main(["download", "--root", str(self.root)]), 1)
            download.assert_not_called()
        self.assertEqual(list(original.iterdir()), [])

    def test_convert_nc_and_zip(self):
        nc = self.root / "wrong-month.nc"
        make_sample(nc)
        info = wave.save_month(nc, self.root)
        self.assertEqual(info["file"], "1945-09.json")
        payload = (self.root / info["file"]).read_bytes()
        result = json.loads(payload)
        self.assertEqual(result["date_utc"], ["1945-09-01", "1945-09-02"])
        self.assertEqual(result["latitude"], list(range(55, -36, -1)))
        self.assertEqual(result["longitude"], list(range(90, 180)))
        self.assertEqual(result["swh_m"][0][0][:3], [2.72, None, 1.23])
        self.assertEqual(result["swh_m"][1][-1][-1], 4.57)
        self.assertNotIn(b"15.0", payload)
        archive = self.root / "response.zip"
        with ZipFile(archive, "w") as z:
            z.write(nc, "dir/wave.nc")
        self.assertEqual(info, wave.save_month(archive, self.root, "1945-09", self.root / "raw"))
        self.assertEqual((self.root / "raw/1945-09.zip").read_bytes(), archive.read_bytes())
        with self.assertRaises(ValueError):
            wave.save_month(nc, self.root, "1945-08", self.root / "raw")
        self.assertFalse((self.root / "raw/1945-08.nc").exists())
        wave.write_index(self.root, {"1945-09": info})
        (self.root / info["file"]).write_bytes(payload.replace(b"2.72", b"3.72"))
        with self.assertRaises(ValueError):
            wave.inspect_months(self.root)
        with self.assertRaises(ValueError):
            wave.save_month(nc, self.root)

    def test_first_three_missing_months_and_refill(self):
        months = list(wave.DATES_BY_MONTH)[:4]
        done = []
        client = Mock()
        first = Mock(request_id="first")
        first.results_ready = False
        client.get_remote.return_value = first
        (self.root / "1940-01.job").write_text("first", encoding="utf-8")
        client.submit.side_effect = [SimpleNamespace(request_id=m, results_ready=True) for m in months[1:]]

        def save(remote, month, *_):
            done.append((month, client.submit.call_count))
            first.results_ready = True

        with patch.object(wave, "sleep"), patch.object(wave, "save_ready_job", side_effect=save):
            wave.collect_months(client, months, self.root, self.root, {})
        self.assertEqual(done[:2], [("1940-02", 2), ("1940-03", 3)])
        self.assertCountEqual([m for m, _ in done], months)
        client.get_remote.assert_called_once_with("first")
        self.assertEqual(wave.retry_deadline("120", 10), 130)
        self.assertEqual(wave.retry_deadline("10", 10), 70)


if __name__ == "__main__":
    unittest.main()
