"""Distribuição acadêmica do pré-cadastro em rotações do histórico VRA."""
import hashlib
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from psycopg.types.json import Jsonb

from .crew_directory import COLUMNS
from .domain import RULES


START = date(2026, 9, 21)
END = date(2026, 9, 27)
# Identifica o lote do TXT autorizado para esta proposta, mesmo após novos cadastros.
CREW_DIGEST = "50dc0e4647dbcac88c9681c5c5ddbdf29dbb32a1071c257ec822225e9b57bf55"
COMPOSITION = {"Comandante": 1, "Copiloto": 1, "Tripulante de Cabine": 4}
SCHEMA = """
    CREATE TABLE IF NOT EXISTS vra_proposal_summary (
        id int PRIMARY KEY CHECK (id=1), summary jsonb NOT NULL, created timestamptz NOT NULL DEFAULT now());
    CREATE TABLE IF NOT EXISTS vra_proposal_legs (
        id int PRIMARY KEY, day date NOT NULL, company text NOT NULL, number text NOT NULL,
        origin text NOT NULL, dest text NOT NULL, dep timestamp, arr timestamp, crew text[] NOT NULL);
    CREATE INDEX IF NOT EXISTS vra_proposal_order ON vra_proposal_legs (day,dep,id);
"""
MIN = timedelta(minutes=1)


@dataclass
class DutyHistory:
    id: str
    reserve: bool
    last_release: datetime | None = None
    last_day: date | None = None
    duties: int = 0
    minutes: int = 0


def allocate(people, flights, start=START, end=END):
    pools = defaultdict(lambda: defaultdict(list))
    for p in people:
        pools[p["base"]][p["role"]].append(DutyHistory(p["id"], p["status"] == "Reserva"))
    # Entradas só com horários realizados válidos da semana. O resultado ainda exibe as demais etapas.
    ordered = sorted((f for f in flights if f["dep"] and f["arr"] and f["dep"] < f["arr"]
                      and start <= f["dep"].date() <= f["arr"].date() <= end),
                     key=lambda f: (f["dep"], f["id"]))
    routes = defaultdict(list)
    for f in ordered:
        routes[f["company"], f["origin"], f["dest"]].append(f)
    departures = {route: [f["dep"] for f in legs] for route, legs in routes.items()}
    assigned = {}
    for out in ordered:
        base = out["origin"]
        route = (out["company"], out["dest"], base)
        if base not in pools or out["dest"] == base or out["id"] in assigned or route not in routes:
            continue
        report = out["dep"] - RULES["report_minutes"] * MIN
        max_end = report + (RULES["max_duty_minutes"] - RULES["release_minutes"]) * MIN
        pos = bisect_left(departures[route], out["arr"] + RULES["operational"]["min_connection_minutes"] * MIN)
        for idx in range(pos, len(routes[route])):
            back = routes[route][idx]
            if back["dep"] >= max_end:
                break
            if back["id"] in assigned or back["arr"] > max_end:
                continue
            flying = (out["arr"] - out["dep"] + back["arr"] - back["dep"]) / MIN
            if flying > RULES["max_flight_minutes"]:
                continue
            release = back["arr"] + RULES["release_minutes"] * MIN
            length = int((release - report) / MIN)
            team = []
            for role, count in COMPOSITION.items():
                eligible = [p for p in pools[base][role]
                            if p.last_day != report.date() and p.duties < 5
                            and p.minutes + length <= RULES["max_week_duty_minutes"]
                            and (p.last_release is None or report - p.last_release >= RULES["min_rest_minutes"] * MIN)]
                if len(eligible) < count:
                    break
                eligible.sort(key=lambda p: (p.duties, p.reserve, p.minutes, p.id))
                team.extend(eligible[:count])
            if len(team) == sum(COMPOSITION.values()):
                ids = [p.id for p in team]
                assigned[out["id"]] = assigned[back["id"]] = ids
                for p in team:
                    p.last_release, p.last_day = release, report.date()
                    p.duties += 1
                    p.minutes += length
                break
    return assigned


def prepare(con):
    con.execute("LOCK TABLE vra_proposal_summary IN SHARE ROW EXCLUSIVE MODE")
    if con.execute("SELECT 1 FROM vra_proposal_summary WHERE id=1").fetchone():
        return
    people = con.execute("""SELECT * FROM crew_directory WHERE length(id)=4
                           AND id BETWEEN '0001' AND '0900' ORDER BY id""").fetchall()
    if len(people) != 900:
        return
    digest = hashlib.sha256("\n".join("|".join(p[k] for k in COLUMNS) for p in people).encode()).hexdigest()
    if digest != CREW_DIGEST:
        return
    period = con.execute("SELECT info FROM vra_period WHERE id=1").fetchone()["info"]
    if (period["start"], period["end"]) != (START.isoformat(), END.isoformat()):
        return
    flights = con.execute("""SELECT id,day,company,number,origin,dest,actual_dep::timestamp AS dep,
                             actual_arr::timestamp AS arr FROM vra_flights WHERE status='REALIZADO'
                             AND day BETWEEN %s AND %s ORDER BY id""", (START, END)).fetchall()
    assigned = allocate(people, flights)
    used = {cid for team in assigned.values() for cid in team}
    details = dict(start=period["start"], end=period["end"], participants=len(people), used=len(used),
                   performed=len(flights), assigned=len(assigned), uncovered=len(flights)-len(assigned),
                   cancelled=period["counts"].get("CANCELADO", 0),
                   reserves_used=sum(p["id"] in used and p["status"] == "Reserva" for p in people),
                   used_by_role=dict(Counter(p["role"] for p in people if p["id"] in used)),
                   source_sha256=period["source_sha256"], crew_sha256=digest)
    with con.cursor() as cur, cur.copy(
        "COPY vra_proposal_legs (id,day,company,number,origin,dest,dep,arr,crew) FROM STDIN"
    ) as stream:
        stream.set_types(["int4","date","text","text","text","text","timestamp","timestamp","text[]"])
        for f in flights:
            stream.write_row((*[f[k] for k in ("id","day","company","number","origin","dest","dep","arr")],
                              assigned.get(f["id"], [])))
    con.execute("INSERT INTO vra_proposal_summary (id,summary) VALUES (1,%s)", (Jsonb(details),))


def listing(con, scope, airport, page, manager, member):
    snapshot = con.execute("SELECT summary FROM vra_proposal_summary WHERE id=1").fetchone()
    if not snapshot:
        return dict(summary=None, items=[], total=0)
    clauses, args = [], []
    if scope != "all":
        clauses.append("cardinality(crew)>0" if scope == "assigned" else "cardinality(crew)=0")
    if airport:
        clauses.append("(origin=%s OR dest=%s)")
        args.extend([airport, airport])
    if member:
        clauses.append("%s = ANY(crew)")
        args.append(member)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    total = con.execute("SELECT count(*) n FROM vra_proposal_legs" + where, args).fetchone()["n"]
    fields = "id,day,company,number,origin,dest,dep,arr,cardinality(crew) AS seats"
    if manager:
        fields += ",crew"
    items = con.execute("SELECT " + fields + " FROM vra_proposal_legs" + where
                        + " ORDER BY day,dep,id LIMIT 20 OFFSET %s", [*args,(page-1)*20]).fetchall()
    if manager:
        ids = sorted({cid for f in items for cid in f["crew"]})
        persons = {p["id"]: p for p in con.execute("SELECT * FROM crew_directory WHERE id=ANY(%s)", (ids,))}
        for f in items:
            f["crew"] = [persons[cid] for cid in f["crew"]]
    return dict(summary=snapshot["summary"], items=items, total=total)
