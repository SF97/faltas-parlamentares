import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from ingest import fetch, main
from ingest.alteracoes import infer_changes, substitutions
from ingest.parse import ROSTER_SESSION_BID, parse_plenary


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


def member(i, *states):
    return {
        "DepNomeParlamentar": f"Nome {i}",
        "DepCadId": float(i),
        "DepCPDes": "Braga",
        "DepGP": [{"gpDtInicio": "2025-06-03", "gpDtFim": None, "gpSigla": "GP"}],
        "DepSituacao": [{"sioDtInicio": day, "sioDes": state} for day, state in states],
    }


def plenary():
    people = [member(i) for i in range(1, 231)]
    rows = [
        {
            "nomeDeputado": d["DepNomeParlamentar"],
            "siglaGrupo": "GP",
            "siglaFalta": "PR",
            "motivoFalta": None,
        }
        for d in people
    ]
    return {
        "DetalheOrgao": {"siglaLegislatura": "XVII"},
        "Composicao": people,
        "Reunioes": [
            {
                "Reuniao": {"reuId": ROSTER_SESSION_BID},
                "Presencas": {"dtReuniao": "2026-01-21", "presencas": rows},
            }
        ],
    }


class AttendanceTests(unittest.TestCase):
    def test_mapping_and_fixed_roster(self):
        data = plenary()
        data["Composicao"].append(member(231))
        rows = data["Reunioes"][0]["Presencas"]["presencas"]
        for row, raw in zip(
            rows, ["PR", "ME", "MP", "FJ", "QVJ", "FAJ", "QV", "FA", "FI", "PNO"]
        ):
            row["siglaFalta"] = raw
        rows[3]["motivoFalta"] = "Doença"
        roster, records = parse_plenary(data, {})
        self.assertEqual(len(roster), 230)
        self.assertNotIn(231, records)
        self.assertEqual(
            [records[i][0]["estado"] for i in range(1, 11)],
            ["P", "AMP", "AMP", "FJ", "FJ", "FJ", "FQV", "F", "FI", "PNO"],
        )
        self.assertEqual(records[4][0]["motivo"], "Doença")

    def test_invalid_inputs(self):
        for case in ("name", "duplicate", "unknown", "missing"):
            with self.subTest(case=case):
                data = plenary()
                rows = data["Reunioes"][0]["Presencas"]["presencas"]
                if case == "name":
                    data["Composicao"].append(member(1))
                if case == "duplicate":
                    rows[1] = rows[0]
                if case == "unknown":
                    rows[0]["siglaFalta"] = "?"
                if case == "missing":
                    rows.pop()
                with self.assertRaises(ValueError):
                    parse_plenary(data, {})

    def test_one_request_and_no_writes_on_lost_meeting(self):
        with (
            TemporaryDirectory() as directory,
            patch.object(main, "SITE_DATA", Path(directory)),
            patch.object(
                main, "fetch", return_value=json.dumps({"Plenario": plenary()})
            ) as request,
        ):
            path = Path(directory) / "deputado"
            path.mkdir()
            (path / "1.json").write_text('{"sessoes":[{"reuniao_bid":123}]}')
            before = main.data_snapshot()
            with self.assertRaisesRegex(ValueError, "incompletas"):
                main.main()
            request.assert_called_once_with(fetch.DATA_URL)
            self.assertEqual(main.data_snapshot(), before)


class SubstitutionTests(unittest.TestCase):
    def test_baseline_and_return(self):
        people = [
            member(1, ("2026-11-26", "Suspenso(Eleito)"), ("2026-12-01", "Efetivo")),
            member(2, ("2026-11-26", "Efetivo Temporário"), ("2026-12-01", "Suplente")),
        ]
        events, pending = substitutions(people)
        self.assertFalse(pending)
        self.assertEqual(len(events), 97)
        self.assertEqual(sum(e.origem == "parlamento" for e in events), 96)
        self.assertEqual(
            (events[0].substituido, events[0].substituto, events[0].origem),
            ("Nome 2", "Nome 1", "inferida"),
        )

    def test_no_guessing(self):
        day = "2026-12-20"
        people = [
            member(1, (day, "Suspenso(Eleito)")),
            member(2, (day, "Efetivo Temporário")),
        ]
        events, pending = infer_changes(people, "2026-11-26")
        self.assertEqual(events[0].motivo, "Suspensão")
        self.assertFalse(pending)
        for group in [people[:1], people + [member(3, (day, "Efetivo Temporário"))]]:
            events, pending = infer_changes(group, "2026-11-26")
            self.assertFalse(events)
            self.assertEqual(len(pending), 1)
