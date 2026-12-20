import csv
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests
import Aug10_scraper as scraper


def page(ids, cursor=""):
    r = Mock(status_code=200)
    r.json.return_value = {
        "tweets": [{"id": i, "text": "deprem"} for i in ids],
        "has_next_page": bool(cursor), "next_cursor": cursor,
    }
    return r


@patch.dict(os.environ, {"BLIPBIRD_API_KEY": "separate"}, clear=True)
@patch.object(scraper.requests, "get")
class AugustSearch(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name, "sample.csv")
        self.output.write_text("previous", encoding="utf-8")
        for name, value in [("out_csv", str(self.output)), ("api_key", "legacy"), ("end_local", None)]:
            override = patch.object(scraper, name, value)
            override.start()
            self.addCleanup(override.stop)

    def test_limit_spans_cursors_and_windows(self, get):
        get.side_effect = [page(["1"], "more"), page(["1", "2"]), page(["3"])]
        with patch.object(scraper.time, "sleep"):
            scraper.fetch_forward(blipbird_pages=3)
        with self.output.open(encoding="utf-8") as f:
            self.assertEqual([row["id"] for row in csv.DictReader(f)], ["1", "2", "3"])
        first, second, third = get.call_args_list
        self.assertEqual(first.kwargs["headers"]["X-API-Key"], "separate")
        self.assertFalse(first.kwargs["allow_redirects"])
        self.assertIn("since:2025-08-10_16:53:46_UTC", first.kwargs["params"]["query"])
        self.assertEqual(second.kwargs["params"]["cursor"], "more")
        self.assertNotIn("cursor", third.kwargs["params"])

    def test_empty_window_preserves_output(self, get):
        get.return_value = page([])
        scraper.fetch_forward(blipbird_pages=1)
        self.assertEqual(self.output.read_text(), "previous")
        self.assertEqual(get.call_count, 1)

    def test_late_failure_preserves_output(self, get):
        get.side_effect = [page(["1"]), requests.Timeout()]
        with self.assertRaises(requests.Timeout):
            scraper.fetch_forward(blipbird_pages=2)
        self.assertEqual(self.output.read_text(), "previous")
        self.assertEqual(len(list(self.output.parent.iterdir())), 1)

    def test_missing_key_never_uses_legacy(self, get):
        del os.environ["BLIPBIRD_API_KEY"]
        with self.assertRaisesRegex(SystemExit, "BLIPBIRD_API_KEY"):
            scraper.fetch_forward(blipbird_pages=1)
        get.assert_not_called()

    def test_legacy_410_preserves_output(self, get):
        get.return_value.status_code = 410
        get.return_value.raise_for_status.side_effect = requests.HTTPError()
        with self.assertRaises(requests.HTTPError):
            scraper.fetch_forward()
        self.assertEqual(get.call_args.args[0], scraper.base_url)
        self.assertEqual(get.call_args.kwargs["headers"]["X-API-Key"], "legacy")
        self.assertEqual(self.output.read_text(), "previous")
