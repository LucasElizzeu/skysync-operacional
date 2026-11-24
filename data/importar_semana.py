"""Recria a semana histórica a partir do VRA mensal, do TXT e do catálogo ANAC."""
import argparse
import csv
import gzip
import hashlib
import json
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
SOURCE = "https://sistemas.anac.gov.br/dadosabertos/Voos%20e%20opera%C3%A7%C3%B5es%20a%C3%A9reas/Voo%20Regular%20Ativo%20(VRA)/2026/09%20-%20Setembro/VRA_20269.csv"
FIRST = date(2026, 9, 21)
LAST = FIRST + timedelta(days=6)
HEADER = ["ICAO Empresa Aérea", "Número Voo", "Código Autorização (DI)", "Código Tipo Linha",
          "ICAO Aeródromo Origem", "ICAO Aeródromo Destino", "Partida Prevista", "Partida Real",
          "Chegada Prevista", "Chegada Real", "Situação Voo", "Código Justificativa"]


def airport_directory(raw):
    catalog = json.loads((BACKEND / "cobertura_2025.json").read_text("utf8"))["airports"]
    airports = {}
    for line in raw.decode("utf-8-sig").splitlines():
        if not re.match(r"^[A-Z]{2};", line):
            continue
        uf, city, name, iata, category = (v.strip() for v in line.split(";"))
        if iata in airports or not re.fullmatch("[A-Z]{3}", iata):
            raise ValueError(f"Código IATA inválido ou repetido: {iata}")
        matches = [a for a in catalog if a["iata"] == iata and a["state"] == uf]
        if len(matches) > 1:
            raise ValueError(f"Correspondência ambígua: {iata}")
        match = matches[0] if matches else {}
        region, = {a["region"] for a in catalog if a["state"] == uf}
        airports[iata] = dict(iata=iata, icao=match.get("icao"), state=uf, city=city, name=name,
                              category=category, region=region, lat=match.get("lat"), lon=match.get("lon"))
    return airports


def build(airport_file, monthly_file):
    raw = airport_file.read_bytes()
    airports = airport_directory(raw)
    by_icao = {a["icao"]: a["iata"] for a in airports.values() if a["icao"]}
    if len(by_icao) != sum(bool(a["icao"]) for a in airports.values()):
        raise ValueError("Mais de um registro do TXT associado ao mesmo ICAO")
    monthly = monthly_file.read_bytes()
    lines = (line for line in monthly.decode("utf-8-sig").splitlines() if line.strip())
    updated = date.fromisoformat(next(lines).removeprefix("Atualizado em: ").strip())
    reader = csv.reader(lines, delimiter=";")
    if next(reader) != HEADER:
        raise ValueError("Cabeçalho VRA diferente do esperado")
    flights, routes, movements, counts = [], Counter(), Counter(), Counter()
    days, companies = set(), set()
    for row_id, row in enumerate(reader, 1):
        company, number, di, line_type, origin, dest, dep, actual, arr, landed, status, reason = (
            None if v.strip().lower() in ("null", "") else v.strip() for v in row
        )
        day = (dep or actual or "")[:10]
        if not FIRST.isoformat() <= day <= LAST.isoformat() or origin not in by_icao or dest not in by_icao:
            continue
        a, b = by_icao[origin], by_icao[dest]
        counts[status] += 1
        companies.add(company)
        days.add(day)
        if status == "REALIZADO":
            routes[a, b] += 1
            movements.update([a, b])
        flights.append([row_id, day, company, number, di, line_type, a, b, dep, actual, arr, landed, status, reason])
    if len(days) != 7:
        raise ValueError("A fonte não cobre os sete dias da seleção")
    for a in airports.values():
        a["movements"] = movements[a["iata"]]
    info = dict(start=FIRST.isoformat(), end=LAST.isoformat(), updated=updated.isoformat(),
                source=SOURCE, timezone="America/Sao_Paulo", source_sha256=hashlib.sha256(monthly).hexdigest(),
                airport_sha256=hashlib.sha256(raw).hexdigest(), flights=len(flights), counts=counts,
                companies=sorted(companies), days=sorted(days), active_airports=len(movements),
                airports=list(airports.values()), routes=[dict(origin=a, dest=b, count=n)
                for (a,b), n in sorted(routes.items(), key=lambda item: (-item[1], item[0]))])
    return dict(info=info, flights=flights)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aeroportos", type=Path)
    parser.add_argument("vra_mensal", type=Path)
    parser.add_argument("--saida", type=Path, default=BACKEND / "semana_vra.json.gz")
    args = parser.parse_args()
    bundle = build(args.aeroportos, args.vra_mensal)
    encoded = json.dumps(bundle, separators=(",", ":"), ensure_ascii=False).encode()
    args.saida.write_bytes(gzip.compress(encoded, mtime=0))
    info = bundle["info"]
    print(len(info["airports"]), "aeroportos;", info["flights"], "registros;", info["counts"],
          "aeroportos com etapas realizadas:", info["active_airports"], "rotas direcionais:", len(info["routes"]))
