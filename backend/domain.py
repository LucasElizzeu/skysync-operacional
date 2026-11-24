"""Instância determinística e representação dos horários em minutos desde a época."""

import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .coverage import extend_airports

RULES = json.loads(Path(__file__).with_name("rules.json").read_text(encoding="utf-8"))
EPOCH = datetime(2026, 11, 23, tzinfo=timezone(timedelta(hours=-4)))
ROLES = ("Comandante", "Copiloto", "Comissário")
COMPOSITION = dict(zip(ROLES, (1, 1, 2)))
KINDS = (
    "Fechamento de aeroporto",
    "Atraso",
    "Cancelamento",
    "Troca de aeronave",
    "Indisponibilidade de tripulante",
)


def stamp(minutes):
    return (EPOCH + timedelta(minutes=minutes)).strftime("%d/%m %H:%M")


def seed(scale=1):
    # Latitudes e longitudes aproximadas dos terminais. A programação e as equipes são fictícias.
    ports = [
        (
            "MAO",
            "SBEG",
            "Manaus",
            "Eduardo Gomes",
            "America/Manaus",
            "AM",
            "Norte",
            -3.04,
            -60.05,
        ),
        (
            "BEL",
            "SBBE",
            "Belém",
            "Val-de-Cans",
            "America/Belem",
            "PA",
            "Norte",
            -1.38,
            -48.48,
        ),
        (
            "STM",
            "SBSN",
            "Santarém",
            "Maestro Wilson Fonseca",
            "America/Santarem",
            "PA",
            "Norte",
            -2.42,
            -54.79,
        ),
        (
            "BVB",
            "SBBV",
            "Boa Vista",
            "Atlas Brasil Cantanhede",
            "America/Boa_Vista",
            "RR",
            "Norte",
            2.84,
            -60.69,
        ),
        (
            "PVH",
            "SBPV",
            "Porto Velho",
            "Governador Jorge Teixeira",
            "America/Porto_Velho",
            "RO",
            "Norte",
            -8.71,
            -63.90,
        ),
        (
            "SLZ",
            "SBSL",
            "São Luís",
            "Marechal Cunha Machado",
            "America/Fortaleza",
            "MA",
            "Nordeste",
            -2.59,
            -44.24,
        ),
        (
            "FOR",
            "SBFZ",
            "Fortaleza",
            "Pinto Martins",
            "America/Fortaleza",
            "CE",
            "Nordeste",
            -3.78,
            -38.53,
        ),
        (
            "REC",
            "SBRF",
            "Recife",
            "Guararapes",
            "America/Recife",
            "PE",
            "Nordeste",
            -8.13,
            -34.92,
        ),
        (
            "BSB",
            "SBBR",
            "Brasília",
            "Presidente Juscelino Kubitschek",
            "America/Sao_Paulo",
            "DF",
            "Centro-Oeste",
            -15.87,
            -47.92,
        ),
        (
            "CGB",
            "SBCY",
            "Várzea Grande",
            "Marechal Rondon",
            "America/Cuiaba",
            "MT",
            "Centro-Oeste",
            -15.65,
            -56.12,
        ),
        (
            "GRU",
            "SBGR",
            "Guarulhos",
            "Governador André Franco Montoro",
            "America/Sao_Paulo",
            "SP",
            "Sudeste",
            -23.44,
            -46.47,
        ),
        (
            "CNF",
            "SBCF",
            "Confins",
            "Tancredo Neves",
            "America/Sao_Paulo",
            "MG",
            "Sudeste",
            -19.63,
            -43.97,
        ),
        (
            "CWB",
            "SBCT",
            "São José dos Pinhais",
            "Afonso Pena",
            "America/Sao_Paulo",
            "PR",
            "Sul",
            -25.53,
            -49.18,
        ),
        (
            "POA",
            "SBPA",
            "Porto Alegre",
            "Salgado Filho",
            "America/Sao_Paulo",
            "RS",
            "Sul",
            -29.99,
            -51.17,
        ),
    ]
    # Cada sequência começa e termina na base. A primeira inclui uma conexão interestadual a jusante.
    rotations = [
        (["MAO", "BEL", "SLZ", "MAO"], [125, 65, 142]),
        (["MAO", "STM"], [70]),
        (["MAO", "BVB"], [70]),
        (["MAO", "PVH"], [80]),
        (["BEL", "FOR"], [110]),
        (["FOR", "REC"], [70]),
        (["BSB", "GRU"], [100]),
        (["BSB", "CGB"], [85]),
        (["BSB", "CNF"], [70]),
        (["BSB", "BEL"], [145]),
        (["CGB", "PVH"], [110]),
        (["GRU", "CWB"], [60]),
        (["GRU", "POA"], [95]),
        (["GRU", "CNF"], [70]),
        (["GRU", "REC"], [175]),
        (["CWB", "POA"], [60]),
        (["CNF", "REC"], [125]),
        (["REC", "BSB"], [150]),
    ]
    bases = [legs[0] for legs, _ in rotations]
    reserve = [
        "MAO",
        "MAO",
        "MAO",
        "BEL",
        "FOR",
        "BSB",
        "BSB",
        "CGB",
        "GRU",
        "CWB",
        "CNF",
        "REC",
    ]
    n_rotations = len(rotations)
    teams = 2 * n_rotations + len(reserve)
    airports = {
        p[0]: dict(
            id=p[0],
            icao=p[1],
            iata=p[0],
            city=p[2],
            name=p[3],
            timezone=p[4],
            state=p[5],
            region=p[6],
            lat=p[7],
            lon=p[8],
            base=p[0] in bases,
        )
        for p in ports
    }
    crew, flights = {}, {}
    for n in range(teams * scale):
        team = n % teams
        standby = team >= 2 * n_rotations
        base = reserve[team - 2 * n_rotations] if standby else bases[team % n_rotations]
        for slot, role in enumerate((ROLES[0], ROLES[1], ROLES[2], ROLES[2])):
            cid = f"TR{n * 4 + slot + 1:03}"
            crew[cid] = dict(
                id=cid,
                role=role,
                base=base,
                types=["E190", "A320"] if standby else ["E190"],
                prev_month=720,
                prev_quarter=3240,
                prev_year=12480,
                prev_duty=1180,
                prev_days_off=10,
                days_off=[6] if standby else [1 if team < n_rotations else 0],
                available_until=840 if not standby and team % n_rotations < 4 else 1440,
            )
    flight_number = 1000
    for series in range(scale):
        for day in range(7):
            for k, (stops, durations) in enumerate(rotations):
                route = stops if len(stops) > 2 else stops + [stops[0]]
                lengths = durations if len(stops) > 2 else durations * 2
                team = series * teams + (day % 2) * n_rotations + k
                dep = day * 1440 + 390 + (k % 5) * 25
                for origin, dest, duration in zip(route, route[1:], lengths):
                    fid = f"SS{flight_number}"
                    flight_number += 1
                    flights[fid] = dict(
                        id=fid,
                        origin=origin,
                        dest=dest,
                        dep=dep,
                        arr=dep + duration,
                        aircraft="E190",
                        required=COMPOSITION.copy(),
                        crew=[f"TR{team * 4 + i + 1:03}" for i in range(4)],
                        rotation=f"R{series}-{day}-{k:02}",
                        cancelled=False,
                    )
                    dep += duration + 35
    return dict(airports=extend_airports(airports), flights=flights, crew=crew)


def active(flights):
    return [f for f in flights.values() if not f["cancelled"]]


def duties(flights, crew_id):
    days = defaultdict(list)
    for f in flights:
        if crew_id in f["crew"]:
            days[f["dep"] // 1440].append(f)
    return {d: sorted(seq, key=lambda f: f["dep"]) for d, seq in sorted(days.items())}


def covered(f, people):
    counts = Counter(people[c]["role"] for c in set(f["crew"]) if c in people)
    return all(counts[r] >= n for r, n in f["required"].items())


def overview(data):
    flights = active(data["flights"])
    return dict(
        flights=len(flights),
        uncovered=sum(not covered(f, data["crew"]) for f in flights),
        crew=len(data["crew"]),
        airports=len(data["airports"]),
    )


def compare(old, new):
    prior, after = old["flights"], new["flights"]
    people = new["crew"]
    affected, moved, deltas, off, reposition = [], set(), Counter(), set(), set()
    for key in sorted(set(prior) | set(after)):
        a, b = prior.get(key), after.get(key)
        if a == b:
            continue
        ac = set(a["crew"]) if a and not a["cancelled"] else set()
        bc = set(b["crew"]) if b and not b["cancelled"] else set()
        moved.update(ac ^ bc)
        for c in ac:
            deltas[c] -= a["arr"] - a["dep"]
        for c in bc:
            deltas[c] += b["arr"] - b["dep"]
            if b["dep"] // 1440 in people[c]["days_off"]:
                off.add((c, b["dep"] // 1440))
        affected.append(dict(id=key, before=a, after=b))
    for c in people:
        location = people[c]["base"]
        for seq in duties(active(after), c).values():
            for f in seq:
                if location != f["origin"]:
                    reposition.add(c)
                location = f["dest"]
        if location != people[c]["base"]:
            reposition.add(c)
    return dict(
        before=overview(old),
        after=overview(new),
        moved=len(moved),
        changes=affected,
        hours={c: round(v / 60, 2) for c, v in deltas.items() if v},
        days_off=len(off),
        reposition=sorted(reposition),
    )
