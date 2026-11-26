"""Pré-cadastro de pessoal do TXT, independente de versões de escala."""
import re
from collections import Counter

from psycopg.types.json import Jsonb

SCHEMA = """
    CREATE TABLE IF NOT EXISTS crew_directory (
        id text PRIMARY KEY CHECK (id ~ '^[0-9]{1,20}$'),
        first_name text NOT NULL CHECK (length(first_name) BETWEEN 1 AND 120),
        last_name text NOT NULL CHECK (length(last_name) BETWEEN 1 AND 120),
        role text NOT NULL CHECK (role IN ('Comandante','Copiloto','Tripulante de Cabine')),
        base text NOT NULL CHECK (base ~ '^[A-Z]{3}$'),
        status text NOT NULL CHECK (status IN ('Disponível','Reserva'))
    )
"""
COLUMNS = ("id", "first_name", "last_name", "role", "base", "status")
HEADER = ["ID", "Nome", "Sobrenome", "Cargo", "Base", "Status"]
ROLES = {"Comandante", "Copiloto", "Tripulante de Cabine"}


def person(fields):
    cid, first, last, role, base, status = (value.strip() for value in fields)
    base = base.upper()
    if not re.fullmatch(r"[0-9]{1,20}", cid):
        raise ValueError("Informe uma matrícula com até 20 dígitos.")
    if not all(1 <= len(v) <= 120 and v.isprintable() for v in (first,last)):
        raise ValueError("Confira o nome e o sobrenome.")
    if role not in ROLES or status not in {"Disponível", "Reserva"}:
        raise ValueError("Cargo ou situação inválidos.")
    if not re.fullmatch(r"[A-Z]{3}",base):
        raise ValueError("Informe o código IATA da base.")
    return dict(zip(COLUMNS,(cid,first,last,role,base,status)))


def add(con, fields):
    row = person(fields)
    if not con.execute("SELECT 1 FROM vra_airports WHERE iata=%s",(row["base"],)).fetchone():
        raise ValueError("A base indicada não consta no cadastro de aeroportos.")
    added = con.execute("""INSERT INTO crew_directory(id,first_name,last_name,role,base,status)
                           VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING RETURNING id""",
                        tuple(row[k] for k in COLUMNS)).fetchone()
    return row if added else None


def parse(content):
    rows = []
    seen = set()
    in_table = ended = False
    for number, line in enumerate(content.lstrip("\ufeff").splitlines(), 1):
        parts = [value.strip() for value in line.split("|")]
        if not in_table:
            if parts == HEADER:
                in_table = True
            elif len(parts) > 1:
                raise ValueError(f"Linha {number}: confira o cabeçalho do arquivo.")
            continue
        if not line.strip() or re.fullmatch(r"[-+\s]+", line):
            continue
        if line.strip() == "RESUMO POR CARGO":
            ended = True
            continue
        if ended and len(parts) == 1:
            continue
        if ended or len(parts) != len(COLUMNS):
            raise ValueError(f"Linha {number}: esperados seis campos separados por |.")
        try:
            row = person(parts)
        except ValueError as exc:
            raise ValueError(f"Linha {number}: {exc}") from exc
        if row["id"] in seen:
            raise ValueError(f"Linha {number}: matrícula repetida.")
        seen.add(row["id"])
        rows.append(row)
    if not in_table or not 1 <= len(rows) <= 2000:
        raise ValueError("Confira o cabeçalho do arquivo e envie de 1 a 2.000 tripulantes.")
    return rows


def import_file(con, content, confirm):
    rows = parse(content)
    if confirm:
        con.execute("LOCK TABLE crew_directory IN SHARE ROW EXCLUSIVE MODE")
    known_bases = {a["iata"] for a in con.execute("SELECT iata FROM vra_airports")}
    missing = sorted({r["base"] for r in rows} - known_bases)
    if missing:
        raise ValueError("Bases ausentes do cadastro de aeroportos: " + ", ".join(missing))
    current = {r["id"]: r for r in con.execute(
        "SELECT * FROM crew_directory WHERE id = ANY(%s)", ([r["id"] for r in rows],)
    )}
    new = []
    for row in rows:
        previous = current.get(row["id"])
        if previous is None:
            new.append(row)
        elif previous != row:
            raise ValueError(f"Matrícula {row['id']} já cadastrada com dados diferentes. Confira o arquivo.")
    if confirm and new:
        con.execute("""
            INSERT INTO crew_directory (id,first_name,last_name,role,base,status)
            SELECT id,first_name,last_name,role,base,status
            FROM jsonb_populate_recordset(NULL::crew_directory,%s)
        """, (Jsonb(new),))
    return dict(total=len(rows), new=len(new), existing=len(current),
                status=Counter(r["status"] for r in rows))


def listing(con, q, page):
    where = " WHERE strpos(lower(concat_ws(' ',id,first_name,last_name,role,base,status)),lower(%s))>0"
    total = con.execute("SELECT count(*) n FROM crew_directory" + where, (q,)).fetchone()["n"]
    items = con.execute("SELECT * FROM crew_directory" + where + " ORDER BY id LIMIT 20 OFFSET %s",
                        (q, (page - 1) * 20)).fetchall()
    return dict(total=total, items=items)
