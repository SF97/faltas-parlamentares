from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from .alteracoes import Alteracao, substitutions
from .fetch import DATA_URL, fetch
from .parse import ROSTER_SESSION_BID, parse_plenary

SITE_DATA = Path(__file__).resolve().parents[2] / "site" / "src" / "data"


def data_snapshot() -> dict:
    """Compare data content independently of formatting and refresh timestamps."""
    snapshot = {}
    for path in SITE_DATA.rglob("*.json"):
        content = json.loads(path.read_text(encoding="utf-8"))
        if path.name == "meta.json":
            content.pop("checked_at", None)
            content.pop("updated_at", None)
        snapshot[str(path.relative_to(SITE_DATA))] = content
    return snapshot


def events_for(name: str, alteracoes: list[Alteracao]) -> list[dict]:
    """Return substitution events that concern `name`, tagged entrada/saida."""
    out: list[dict] = []
    for a in alteracoes:
        if a.substituto == name:
            out.append(
                {
                    "data": a.data,
                    "origem": a.origem,
                    "tipo": "entrada",
                    "motivo": a.motivo,
                    "contraparte": a.substituido,
                }
            )
        elif a.substituido == name:
            out.append(
                {
                    "data": a.data,
                    "origem": a.origem,
                    "tipo": "saida",
                    "motivo": a.motivo,
                    "contraparte": a.substituto,
                }
            )
    out.sort(key=lambda e: e["data"])
    return out


def main() -> int:
    previous_data = data_snapshot()
    meta_path = SITE_DATA / "meta.json"
    previous_meta = (
        json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    )
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    (SITE_DATA / "deputado").mkdir(exist_ok=True)

    plenary = json.loads(fetch(DATA_URL))["Plenario"]
    roster_rows, attendances = parse_plenary(plenary, previous_data)
    alteracoes, pending = substitutions(plenary["Composicao"])
    if pending:
        print(
            f"::warning::{len(pending)} alterações por rever em substituicoes-pendentes.json",
            file=sys.stderr,
        )
    (SITE_DATA / "substituicoes-pendentes.json").write_text(
        json.dumps(pending, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    (SITE_DATA / "substituicoes.json").write_text(
        json.dumps(
            [asdict(a) for a in alteracoes],
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    summary: list[dict] = []
    for r in sorted(roster_rows, key=lambda x: x.name):
        entries = attendances[r.bid]
        codes = Counter(e["estado"] for e in entries)

        detail = {
            "bid": r.bid,
            "nome": r.name,
            "gp": r.party,
            "totais": dict(codes),
            "total_reunioes": len(entries),
            "eventos": events_for(r.name, alteracoes),
            "sessoes": entries,
        }
        (SITE_DATA / "deputado" / f"{r.bid}.json").write_text(
            json.dumps(detail, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )

        summary.append(
            {
                "bid": r.bid,
                "nome": r.name,
                "gp": r.party,
                "total_reunioes": len(entries),
                "presencas": codes.get("P", 0),
                "faltas_justificadas": codes.get("FJ", 0),
                "faltas_injustificadas": codes.get("FI", 0),
                "faltas_nao_classificadas": codes.get("F", 0),
                "missao_parlamentar": codes.get("AMP", 0),
                "falta_quorum_votacao": codes.get("FQV", 0),
            }
        )

    summary.sort(key=lambda d: -(d["faltas_injustificadas"]))
    (SITE_DATA / "deputados.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    meta = {
        "legislatura": "XVII",
        "roster_session_bid": ROSTER_SESSION_BID,
        "deputados": len(summary),
        "substituicoes": len(alteracoes),
    }
    current_data = data_snapshot()
    current_data["meta.json"] = meta.copy()
    now = datetime.now(UTC).isoformat()
    meta["checked_at"] = now
    meta["updated_at"] = (
        now if current_data != previous_data else previous_meta.get("updated_at") or now
    )
    (SITE_DATA / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )

    print(f"wrote {len(summary)} deputados to {SITE_DATA}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
