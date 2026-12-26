from collections import defaultdict
from dataclasses import dataclass
from datetime import date

ROSTER_SESSION_BID = 376274
STATUS_CODES = {
    "PR": "P",
    "FJ": "FJ",
    "QVJ": "FJ",
    "FAJ": "FJ",
    "FI": "FI",
    "ME": "AMP",
    "MP": "AMP",
    "QV": "FQV",
    "PNO": "PNO",
    "FA": "F",
}
LABELS = {
    "P": "Presença (P)",
    "FJ": "Falta Justificada (FJ)",
    "FI": "Falta Injustificada (FI)",
    "AMP": "Ausência em Missão Parlamentar (AMP)",
    "FQV": "Falta ao Quórum de Votação",
    "PNO": "Presença Noutro Órgão (PNO)",
    "F": "Falta",
}


@dataclass
class Deputy:
    bid: int
    name: str
    party: str


def identifier(value):
    if not isinstance(value, (int, float)) or value <= 0 or int(value) != value:
        raise ValueError(f"Identificador inválido: {value!r}")
    return int(value)


def parse_plenary(plenary, previous):
    if plenary["DetalheOrgao"]["siglaLegislatura"] != "XVII":
        raise ValueError("Legislatura inesperada.")
    ids = defaultdict(list)
    for member in plenary["Composicao"]:
        ids[member["DepNomeParlamentar"]].append(identifier(member["DepCadId"]))

    sessions = {}
    for meeting in plenary["Reunioes"]:
        sid = identifier(meeting["Reuniao"]["reuId"])
        attendance = meeting["Presencas"]
        day = date.fromisoformat(attendance["dtReuniao"]).isoformat()
        rows = attendance["presencas"]
        by_name = {r["nomeDeputado"]: r for r in rows}
        if sid in sessions or len(rows) != 230 or len(by_name) != 230:
            raise ValueError(f"Reunião repetida ou presenças incompletas: {sid}")
        sessions[sid] = (day, by_name)

    roster = []
    records = {}
    for name, row in sessions[ROSTER_SESSION_BID][1].items():
        if len(ids[name]) != 1 or ids[name][0] in records:
            raise ValueError(f"Identificação ambígua: {name}")
        bid = ids[name][0]
        roster.append(Deputy(bid, name, row["siglaGrupo"]))
        records[bid] = []
    if previous.get("deputados.json") and set(records) != {
        d["bid"] for d in previous["deputados.json"]
    }:
        raise ValueError("A composição da reunião de referência mudou.")

    for sid, (day, rows) in sessions.items():
        for deputy in roster:
            if deputy.name not in rows:
                continue
            row = rows[deputy.name]
            raw = row["siglaFalta"]
            if raw not in STATUS_CODES:
                raise ValueError(f"Estado desconhecido na reunião {sid}: {raw}")
            code = STATUS_CODES[raw]
            records[deputy.bid].append(
                {
                    "data": day,
                    "reuniao_bid": sid,
                    "estado": code,
                    "estado_label": LABELS[code],
                    "motivo": row["motivoFalta"],
                }
            )

    for bid, entries in records.items():
        old = previous.get(f"deputado/{bid}.json", {}).get("sessoes", [])
        if {s["reuniao_bid"] for s in old} - {s["reuniao_bid"] for s in entries}:
            raise ValueError(f"Presenças incompletas para o deputado {bid}.")
        entries.sort(key=lambda s: (s["data"], s["reuniao_bid"]), reverse=True)
    return roster, records
