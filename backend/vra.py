"""Histórico VRA em tabelas próprias, sem dependências dos cenários de tripulação."""
import gzip
import hashlib
import json
from pathlib import Path

from psycopg.types.json import Jsonb

BUNDLE = Path(__file__).with_name("semana_vra.json.gz")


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
    """)
    raw = BUNDLE.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    current = con.execute("SELECT digest FROM vra_period WHERE id=1").fetchone()
    if current and current["digest"] == digest:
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


def summary(con):
    return con.execute("SELECT info FROM vra_period WHERE id=1").fetchone()["info"]


def flights(con, day, airport, company, status, number, page, size):
    clauses, params = [], []
    for column, value in (("day", day), ("company", company), ("status", status), ("number", number)):
        if value:
            clauses.append(column + "=%s")
            params.append(value)
    if airport:
        clauses.append("(origin=%s OR dest=%s)")
        params.extend([airport, airport])
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    total = con.execute("SELECT count(*) AS n FROM vra_flights" + where, params).fetchone()["n"]
    order = " ORDER BY day,coalesce(planned_dep,actual_dep),id LIMIT %s OFFSET %s"
    rows = con.execute("SELECT * FROM vra_flights" + where + order, [*params, size, (page-1)*size])
    return dict(total=total, items=rows.fetchall())
