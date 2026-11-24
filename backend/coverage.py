"""Catálogo de evidências comerciais, separado da programação fictícia da semana."""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from psycopg.types.json import Jsonb

REFERENCE = Path(__file__).with_name("cobertura_2025.json")
FILTERS = {
    "direct": "Serviço comercial explícito",
    "taxi_indication": "Apenas indício N/TPX",
    "regular": "Regular",
    "nonregular": "Não regular",
    "cargo": "Com carga ou correio",
    "cargo_only": "Só carga observada",
    "charter": "Fretamento identificado",
    "charter_only": "Só fretamento classificado",
    "taxi": "Táxi-aéreo identificado",
    "scheduled": "Com voos na demonstração",
    "unscheduled": "Sem voos na demonstração",
}


@lru_cache(maxsize=1)
def reference():
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


def extend_airports(ports):
    present = {p["icao"] for p in ports.values()}
    for item in reference()["airports"]:
        if item["icao"] in present:
            continue
        key = item["icao"]
        ports.setdefault(
            key,
            dict(
                id=key,
                icao=key,
                iata=item["iata"],
                name=item["name"],
                city=item["city"],
                state=item["state"],
                region=item["region"],
                lat=item["lat"],
                lon=item["lon"],
                timezone=item["timezone"],
                base=False,
            ),
        )
    return ports


def install_reference(con):
    con.execute("""
       CREATE TABLE IF NOT EXISTS reference_info (id int PRIMARY KEY CHECK(id=1), digest text NOT NULL);
       CREATE TABLE IF NOT EXISTS commercial_airports (
         icao text PRIMARY KEY, uf text NOT NULL, region text NOT NULL, tags text[] NOT NULL, record jsonb NOT NULL);
       CREATE INDEX IF NOT EXISTS commercial_region ON commercial_airports(region,uf);
       CREATE INDEX IF NOT EXISTS commercial_service ON commercial_airports USING gin(tags);
    """)
    digest = hashlib.sha256(REFERENCE.read_bytes()).hexdigest()
    previous = con.execute("SELECT digest FROM reference_info WHERE id=1").fetchone()
    if previous and previous["digest"] == digest:
        return
    rows = reference()["airports"]
    con.execute("DELETE FROM commercial_airports")
    with con.cursor() as cur:
        cur.executemany(
            "INSERT INTO commercial_airports VALUES(%s,%s,%s,%s,%s)",
            [(r["icao"], r["state"], r["region"], r["tags"], Jsonb(r)) for r in rows],
        )
    con.execute(
        "INSERT INTO reference_info VALUES(1,%s) ON CONFLICT(id) DO UPDATE SET digest=excluded.digest",
        (digest,),
    )


def scheduled_ports(data):
    used = {
        k
        for f in data["flights"].values()
        if not f["cancelled"]
        for k in (f["origin"], f["dest"])
    }
    return {data["airports"][key]["icao"] for key in used}


def selection(con, data, q, region, uf, service, facility, page, size, map_only=False):
    clauses = ["true"]
    params = []
    if q:
        clauses.append(
            "concat_ws(' ',icao,record->>'iata',record->>'name',record->>'city',record->>'aliases',record->>'ciad',uf) ILIKE %s"
        )
        params.append("%" + q + "%")
    if region:
        clauses.append("region=%s")
        params.append(region)
    if uf:
        clauses.append("uf=%s")
        params.append(uf)
    if facility:
        clauses.append("record->>'facility'=%s")
        params.append(facility)
    scheduled = scheduled_ports(data)
    if service in ("scheduled", "unscheduled"):
        clauses.append(
            "icao = ANY(%s)" if service == "scheduled" else "NOT (icao = ANY(%s))"
        )
        params.append(list(scheduled))
    elif service:
        clauses.append("tags @> %s")
        params.append([service])
    where = " FROM commercial_airports WHERE " + " AND ".join(clauses)
    total = con.execute("SELECT count(*) AS n" + where, params).fetchone()["n"]
    if map_only:
        rows = con.execute(
            "SELECT icao,record->'lat' AS lat, record->'lon' AS lon"
            + where
            + " ORDER BY icao",
            params,
        )
        points = [
            [r["icao"], r["lon"], r["lat"], r["icao"] in scheduled]
            for r in rows
            if r["lat"] is not None and r["lon"] is not None
        ]
        return dict(points=points, total=total, unmapped=total - len(points))
    rows = [
        v["record"]
        for v in con.execute(
            "SELECT record" + where + " ORDER BY region,uf,icao LIMIT %s OFFSET %s",
            params + [size, (page - 1) * size],
        )
    ]
    return dict(
        items=[row | {"scheduled": row["icao"] in scheduled} for row in rows],
        total=total,
        page=page,
        size=size,
    )
