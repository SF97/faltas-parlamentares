import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from ingest import fetch, main
from ingest.parse import (
    AttendanceEntry,
    RosterEntry,
    parse_attendance,
    parse_session_roster,
)


class FetchTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.object(fetch, "CACHE_DIR", Path(directory.name)))
        self.sleep = self.enterContext(patch("ingest.fetch.time.sleep"))

    def request(self, responses):
        transport = httpx.MockTransport(lambda request: responses.pop(0))
        with (
            httpx.Client(transport=transport) as client,
            patch.object(fetch, "_client", client),
        ):
            return fetch.fetch("https://example.org/", cache=False)

    def test_forbidden_stops_immediately(self):
        with self.assertRaises(httpx.HTTPStatusError):
            self.request([httpx.Response(403)])
        self.sleep.assert_not_called()
        self.assertEqual(list(fetch.CACHE_DIR.iterdir()), [])

    def test_rate_limit_respects_retry_after(self):
        self.assertEqual(
            self.request(
                [
                    httpx.Response(429, headers={"Retry-After": "15"}),
                    httpx.Response(200, text="ok"),
                ]
            ),
            "ok",
        )
        self.sleep.assert_called_once_with(15)

    def test_repeated_outage_is_bounded(self):
        with self.assertRaises(httpx.HTTPStatusError):
            self.request([httpx.Response(503) for _ in range(6)])
        self.assertEqual(self.sleep.call_count, 5)


class AttendanceTests(unittest.TestCase):
    def test_attendance_and_reason(self):
        status = '<span id="lblPresenca">Falta Justificada (FJ)</span>'
        attendance = (
            '<a href="DetalheReuniaoPlenaria.aspx?BID=42">2026-01-21</a>' + status
        )
        roster = (
            '<a href="Biografia.aspx?BID=10">Ana</a><span id="lblGP">GP</span>'
            + status
            + '<span id="lblMotivo">Doença</span>'
        )
        self.assertEqual(
            parse_attendance(attendance),
            [AttendanceEntry(42, "2026-01-21", "Falta Justificada (FJ)")],
        )
        self.assertEqual(
            parse_session_roster(roster),
            [RosterEntry(10, "Ana", "GP", "Falta Justificada (FJ)", "Doença")],
        )

    def test_incomplete_refresh_preserves_snapshot(self):
        roster = [RosterEntry(i, str(i), "GP", "", "") for i in range(230)]
        with TemporaryDirectory() as directory:
            data = Path(directory)
            (data / "substituicoes.json").write_text("[]")
            (data / "deputado").mkdir()
            (data / "deputado/0.json").write_text(json.dumps({"total_reunioes": 2}))
            with (
                patch.object(main, "SITE_DATA", data),
                patch.object(main, "fetch_alteracoes", return_value=[object()]),
                patch.object(main, "fetch", return_value=""),
                patch.object(main, "parse_session_roster", return_value=roster),
                patch.object(
                    main,
                    "parse_attendance",
                    return_value=[AttendanceEntry(1, "2026-01-21", "Presença (P)")],
                ),
            ):
                before = main.data_snapshot()
                with self.assertRaisesRegex(SystemExit, "Presenças incompletas"):
                    main.main()
                self.assertEqual(main.data_snapshot(), before)
