import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

HISTORY = Path(__file__).with_name("historico.json")


@dataclass
class Alteracao:
    data: str
    substituido: str
    substituto: str
    circulo: str
    gp: str
    motivo: str
    origem: str


def infer_changes(members, cutoff):
    # Group both sides independently. Source order does not identify a pair.
    names = Counter(member["DepNomeParlamentar"] for member in members)
    groups = defaultdict(lambda: ([], []))
    for member in members:
        current = ""
        for state in sorted(
            member["DepSituacao"] or [], key=lambda s: s["sioDtInicio"]
        ):
            day = date.fromisoformat(state["sioDtInicio"]).isoformat()
            before, current = current, state["sioDes"]
            if day <= cutoff:
                continue
            parties = [
                g["gpSigla"]
                for g in member["DepGP"] or []
                if g["gpDtInicio"] <= day and (not g["gpDtFim"] or day <= g["gpDtFim"])
            ]
            party = parties[0] if len(parties) == 1 else None
            key = (day, member["DepCPDes"], party)
            name = member["DepNomeParlamentar"]
            if current.startswith("Suspenso"):
                groups[key + ("Suspensão",)][0].append(name)
            if current == "Renunciou":
                groups[key + ("Cessação",)][0].append(name)
            if before.startswith("Suspenso"):
                groups[key + ("Termo da suspensão",)][1].append(name)
            elif current == "Efetivo Temporário":
                groups[key + ("Suspensão",)][1].append(name)
            elif current == "Efetivo Definitivo" and not before.startswith("Efetivo"):
                groups[key + ("Cessação",)][1].append(name)
            if before == "Efetivo Temporário" and current == "Suplente":
                groups[key + ("Termo da suspensão",)][0].append(name)

    inferred = []
    pending = []
    for (day, district, party, reason), (outgoing, incoming) in groups.items():
        if (
            district
            and party
            and len(outgoing) == len(incoming) == 1
            and outgoing != incoming
            and names[outgoing[0]] == names[incoming[0]] == 1
        ):
            inferred.append(
                Alteracao(
                    day, outgoing[0], incoming[0], district, party, reason, "inferida"
                )
            )
        else:
            pending.append(
                {
                    "data": day,
                    "circulo": district,
                    "gp": party,
                    "motivo": reason,
                    "saidas": sorted(outgoing),
                    "entradas": sorted(incoming),
                }
            )
    return inferred, pending


def substitutions(members):
    history = [
        Alteracao(**row, origem="parlamento")
        for row in json.loads(HISTORY.read_text(encoding="utf-8"))
    ]
    inferred, pending = infer_changes(members, max(e.data for e in history))
    return sorted(history + inferred, key=lambda e: e.data, reverse=True), pending
