"""Histórico VRA em tabelas próprias, sem dependências dos cenários de tripulação."""
import gzip
import hashlib
import json
from pathlib import Path
from collections import defaultdict

from psycopg.types.json import Jsonb

BUNDLE = Path(__file__).with_name("semana_vra.json.gz")
FLIGHT_FIELDS = ("id","day","company","number","di","line_type","origin","dest","planned_dep",
                 "actual_dep","planned_arr","actual_arr","status","reason")


def install(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS vra_period (
            id integer PRIMARY KEY CHECK (id=1), digest text NOT NULL, info jsonb NOT NULL);
        CREATE TABLE IF NOT EXISTS vra_airports (
            iata text PRIMARY KEY, icao text UNIQUE, record jsonb NOT NULL);
        CREATE TABLE IF NOT EXISTS vra_flights (
            id integer PRIMARY KEY, day date NOT NULL, company text NOT NULL, number text NOT NULL,
            di text, line_type text, origin text NOT NULL REFERENCES vra_airports,
            dest text NOT NULL REFERENCES vra_airports, planned_dep text, actual_dep text,
            planned_arr text, actual_arr text, status text NOT NULL, reason text);
        CREATE INDEX IF NOT EXISTS vra_chronology ON vra_flights(day, (coalesce(planned_dep,actual_dep)), id);
        CREATE INDEX IF NOT EXISTS vra_origin ON vra_flights(origin);
        CREATE INDEX IF NOT EXISTS vra_dest ON vra_flights(dest);
        CREATE TABLE IF NOT EXISTS vra_weeks (
            start_date date PRIMARY KEY, info jsonb NOT NULL);
        CREATE TABLE IF NOT EXISTS vra_week_days (
            day date PRIMARY KEY, week date NOT NULL REFERENCES vra_weeks, records jsonb NOT NULL);
        CREATE INDEX IF NOT EXISTS vra_days_week ON vra_week_days(week);
        CREATE TABLE IF NOT EXISTS vra_sync (
            id int PRIMARY KEY CHECK(id=1), due timestamptz NOT NULL DEFAULT now(),
            checked timestamptz, status text NOT NULL DEFAULT 'pendente', next_week date, lease text);
        INSERT INTO vra_sync(id) VALUES (1) ON CONFLICT DO NOTHING;
    """)
    raw = BUNDLE.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    current = con.execute("SELECT digest FROM vra_period WHERE id=1").fetchone()
    if current and current["digest"] == digest:
        con.execute("""INSERT INTO vra_weeks SELECT (info->>'start')::date, info FROM vra_period
                       ON CONFLICT DO NOTHING""")
        return
    bundle = json.loads(gzip.decompress(raw))
    info = bundle["info"]
    con.execute("DELETE FROM vra_flights")
    con.execute("DELETE FROM vra_airports")
    with con.cursor() as cur:
        cur.executemany("INSERT INTO vra_airports VALUES (%s,%s,%s)", [
            (a["iata"], a["icao"], Jsonb(a)) for a in info["airports"]
        ])
        with cur.copy("COPY vra_flights FROM STDIN") as copy:
            for record in bundle["flights"]:
                copy.write_row(record)
    totals = {r["status"]: r["n"] for r in con.execute("SELECT status,count(*) n FROM vra_flights GROUP BY status")}
    if totals != info["counts"] or sum(totals.values()) != info["flights"]:
        raise ValueError("Divergência na carga do VRA")
    con.execute("""INSERT INTO vra_period VALUES(1,%s,%s) ON CONFLICT(id) DO UPDATE
                   SET digest=excluded.digest,info=excluded.info""", (digest, Jsonb(info)))
    con.execute("""INSERT INTO vra_weeks VALUES (%s,%s) ON CONFLICT(start_date)
                   DO UPDATE SET info=excluded.info""",(info["start"],Jsonb(info)))


def add_week(con, bundle):
    info = bundle["info"]
    inserted = con.execute("""INSERT INTO vra_weeks VALUES (%s,%s) ON CONFLICT DO NOTHING
                              RETURNING start_date""",(info["start"],Jsonb(info))).fetchone()
    if not inserted:
        return False
    days = defaultdict(list)
    for row in bundle["flights"]:
        days[row[1]].append(dict(zip(FLIGHT_FIELDS,row,strict=True)))
    if sorted(days) != info["days"] or len(days)!=7 or sum(map(len,days.values())) != info["flights"]:
        raise ValueError("Divergência na carga semanal.")
    with con.cursor() as cur:
        cur.executemany("INSERT INTO vra_week_days VALUES (%s,%s,%s)",
                        [(day,info["start"],Jsonb(records)) for day,records in days.items()])
    return True


def summary(con, week=None):
    if week is None:
        row = con.execute("SELECT info FROM vra_weeks ORDER BY start_date DESC LIMIT 1").fetchone()
    else:
        row = con.execute("SELECT info FROM vra_weeks WHERE start_date=%s",(week,)).fetchone()
    if not row:
        return None
    weeks = [w["start_date"] for w in con.execute("SELECT start_date FROM vra_weeks ORDER BY start_date DESC")]
    sync = con.execute("SELECT checked,status,next_week FROM vra_sync WHERE id=1").fetchone()
    return dict(row["info"],weeks=weeks,sync=sync)


def flights(con, day, airport, company, status, number, page, size, week=None):
    clauses, params = [], []
    period = con.execute("""SELECT start_date,start_date=(SELECT (info->>'start')::date FROM vra_period WHERE id=1) AS seed
                            FROM vra_weeks WHERE start_date=coalesce(%s,(SELECT max(start_date) FROM vra_weeks))""",
                         (week,)).fetchone()
    if not period:
        return None
    source = "vra_flights"
    if not period["seed"]:
        source = """vra_week_days d CROSS JOIN LATERAL jsonb_to_recordset(d.records) AS f(
            id int,company text,number text,di text,line_type text,origin text,dest text,
            planned_dep text,actual_dep text,planned_arr text,actual_arr text,status text,reason text)"""
        clauses.append("d.week=%s")
        params.append(period["start_date"])
    for column, value in (("day", day), ("company", company), ("status", status), ("number", number)):
        if value:
            clauses.append(column + "=%s")
            params.append(value)
    if airport:
        clauses.append("(origin=%s OR dest=%s)")
        params.extend([airport, airport])
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    total = con.execute("SELECT count(*) AS n FROM " + source + where, params).fetchone()["n"]
    order = " ORDER BY day,coalesce(planned_dep,actual_dep),id LIMIT %s OFFSET %s"
    rows = con.execute("SELECT " + ",".join(FLIGHT_FIELDS) + " FROM " + source + where + order, [*params,size,(page-1)*size])
    return dict(total=total, items=rows.fetchall())
