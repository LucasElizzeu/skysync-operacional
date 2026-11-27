"""Distribuição das equipes propostas sobre as etapas realizadas no VRA."""
import hashlib
from collections import Counter
from datetime import date

from psycopg.types.json import Jsonb

from .crew_directory import COLUMNS, PUBLIC_COLUMNS
from .crew_rotations import plan, weekly_capacity

START = date(2026, 9, 21)
END = date(2026, 9, 27)
ALGORITHM_VERSION = 3
SCHEMA = """
    CREATE TABLE IF NOT EXISTS vra_proposal_summary (
        id int PRIMARY KEY CHECK (id=1), summary jsonb NOT NULL, created timestamptz NOT NULL DEFAULT now());
    CREATE TABLE IF NOT EXISTS vra_proposal_legs (
        id int PRIMARY KEY, day date NOT NULL, company text NOT NULL, number text NOT NULL,
        origin text NOT NULL, dest text NOT NULL, dep timestamp, arr timestamp, crew text[] NOT NULL);
    CREATE INDEX IF NOT EXISTS vra_proposal_order ON vra_proposal_legs (day,dep,id);
    ALTER TABLE vra_proposal_legs ADD COLUMN IF NOT EXISTS rotation_id int;
    CREATE TABLE IF NOT EXISTS vra_proposal_archive (
        id bigserial PRIMARY KEY, created timestamptz NOT NULL DEFAULT now(),
        summary jsonb NOT NULL, assignments jsonb NOT NULL);
"""


def allocate(people, flights, start=START, end=END):
    return plan(people, flights, start, end)[0]


def prepare(con, refresh=False):
    # Cadastro, resumo e etapas são lidos e alterados na mesma transação.
    con.execute("LOCK TABLE crew_directory IN SHARE MODE")
    con.execute("LOCK TABLE vra_proposal_summary IN SHARE ROW EXCLUSIVE MODE")
    saved = con.execute("SELECT summary FROM vra_proposal_summary WHERE id=1").fetchone()
    previous = saved["summary"] if saved else {}
    if previous.get("algorithm") == ALGORITHM_VERSION and not refresh:
        return previous
    people = con.execute("SELECT * FROM crew_directory ORDER BY id").fetchall()
    if not people:
        return None
    digest = hashlib.sha256("\n".join("|".join(p[k] or "" for k in COLUMNS) for p in people).encode()).hexdigest()
    if previous.get("algorithm") == ALGORITHM_VERSION and previous.get("crew_sha256") == digest:
        return previous
    if saved:
        flights = con.execute("""SELECT id,day,company,number,origin,dest,dep,arr
                                 FROM vra_proposal_legs ORDER BY id""").fetchall()
        start, end = date.fromisoformat(previous["start"]), date.fromisoformat(previous["end"])
        cancelled, source_hash = previous["cancelled"], previous["source_sha256"]
    else:
        period = con.execute("SELECT info FROM vra_period WHERE id=1").fetchone()["info"]
        start,end = date.fromisoformat(period["start"]), date.fromisoformat(period["end"])
        cancelled,source_hash = period["counts"].get("CANCELADO",0), period["source_sha256"]
        flights = con.execute("""SELECT id,day,company,number,origin,dest,actual_dep::timestamp AS dep,
                                 actual_arr::timestamp AS arr FROM vra_flights WHERE status='REALIZADO'
                                 AND day BETWEEN %s AND %s ORDER BY id""", (start,end)).fetchall()
    assigned, rotations = plan(people, flights, start, end)
    used = {cid for team in assigned.values() for cid in team}
    sizes = Counter(Counter(rotations.values()).values())
    details = dict(start=start.isoformat(), end=end.isoformat(), participants=len(people), used=len(used),
                   performed=len(flights), assigned=len(assigned), uncovered=len(flights)-len(assigned),
                   cancelled=cancelled, rotations=dict(sizes), algorithm=ALGORITHM_VERSION,
                   max_rotations=sum(weekly_capacity(people).values()),
                   reserves_used=sum(p["id"] in used and p["status"]=="Reserva" for p in people),
                   used_by_role=dict(Counter(p["role"] for p in people if p["id"] in used)),
                   source_sha256=source_hash, crew_sha256=digest)
    if saved:
        con.execute("""INSERT INTO vra_proposal_archive(summary,assignments)
                       SELECT %s,coalesce(jsonb_object_agg(id,jsonb_build_array(crew,rotation_id)),'{}'::jsonb)
                       FROM vra_proposal_legs WHERE cardinality(crew)>0""", (Jsonb(previous),))
        con.execute("CREATE TEMP TABLE updated_teams(id int PRIMARY KEY,crew text[],rotation_id int) ON COMMIT DROP")
        with con.cursor() as cur, cur.copy("COPY updated_teams FROM STDIN") as stream:
            stream.set_types(["int4","text[]","int4"])
            for f in flights:
                fid = f["id"]
                stream.write_row((fid,assigned.get(fid,[]),rotations.get(fid)))
        con.execute("""UPDATE vra_proposal_legs l SET crew=t.crew,rotation_id=t.rotation_id
                       FROM updated_teams t WHERE l.id=t.id AND (l.crew,l.rotation_id)
                       IS DISTINCT FROM (t.crew,t.rotation_id)""")
    else:
        cols = ("id","day","company","number","origin","dest","dep","arr")
        with con.cursor() as cur, cur.copy("COPY vra_proposal_legs (id,day,company,number,origin,dest,dep,arr,crew,rotation_id) FROM STDIN") as stream:
            stream.set_types(["int4","date","text","text","text","text","timestamp","timestamp","text[]","int4"])
            for f in flights:
                stream.write_row((*[f[k] for k in cols],assigned.get(f["id"],[]),rotations.get(f["id"])))
    con.execute("""INSERT INTO vra_proposal_summary(id,summary) VALUES (1,%s)
                   ON CONFLICT (id) DO UPDATE SET summary=excluded.summary,created=now()""",(Jsonb(details),))
    return details


def listing(con, scope, airport, page, manager, member):
    snapshot = con.execute("SELECT summary FROM vra_proposal_summary WHERE id=1 FOR SHARE").fetchone()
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
        persons = {p["id"]: p for p in con.execute(f"SELECT {PUBLIC_COLUMNS} FROM crew_directory WHERE id=ANY(%s)", (ids,))}
        for f in items:
            f["crew"] = [persons[cid] for cid in f["crew"]]
    return dict(summary=snapshot["summary"], items=items, total=total)
