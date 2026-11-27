"""Pré-cadastro de pessoal do TXT, independente de versões de escala."""
import re
import secrets
from collections import Counter, defaultdict

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from .crew_rotations import COMPOSITION

SCHEMA = """
    CREATE TABLE IF NOT EXISTS crew_directory (
        id text PRIMARY KEY CHECK (id ~ '^[0-9]{1,20}$'),
        first_name text NOT NULL CHECK (length(first_name) BETWEEN 1 AND 120),
        last_name text NOT NULL CHECK (length(last_name) BETWEEN 1 AND 120),
        role text NOT NULL CHECK (role IN ('Comandante','Copiloto','Tripulante de Cabine')),
        base text NOT NULL CHECK (base ~ '^[A-Z]{3}$'),
        status text NOT NULL CHECK (status IN ('Disponível','Reserva'))
    );
    ALTER TABLE crew_directory ADD COLUMN IF NOT EXISTS company text CHECK (company ~ '^[A-Z]{3}$');
    ALTER TABLE crew_directory ADD COLUMN IF NOT EXISTS registration_key uuid UNIQUE
"""
MEMBER_FIELDS = ("first_name", "last_name", "role", "base", "status", "company")
COLUMNS = ("id", *MEMBER_FIELDS)
PUBLIC_COLUMNS = ", ".join(COLUMNS)
HEADER = ["ID", "Nome", "Sobrenome", "Cargo", "Base", "Status"]
ROLES = {"Comandante", "Copiloto", "Tripulante de Cabine"}


def companies(con):
    return [r["code"] for r in con.execute("""SELECT DISTINCT jsonb_array_elements_text(info->'companies') AS code
        FROM vra_weeks ORDER BY code""")]


def assign_legacy_companies(con):
    """Vincula apenas fichas do TXT sem companhia, agrupando as funções na base."""
    rows = con.execute("SELECT id,base,role,company FROM crew_directory ORDER BY id").fetchall()
    if all(p["company"] for p in rows):
        return 0
    traffic = defaultdict(dict)
    for row in con.execute("""SELECT origin,company,count(*) AS flights FROM vra_flights
            WHERE status='REALIZADO' GROUP BY origin,company ORDER BY origin,flights DESC,company"""):
        traffic[row["origin"]][row["company"]] = row["flights"]
    counts = defaultdict(Counter)
    waiting = defaultdict(list)
    for p in rows:
        key = (p["base"],p["role"])
        if p["company"]:
            counts[key][p["company"]] += 1
        elif traffic[p["base"]]:
            waiting[key].append(p["id"])
    links = []
    for base,role in sorted(waiting):
        demand = traffic[base]
        seats = COMPOSITION[role]
        current = counts[base,role]
        for cid in waiting[base,role]:
            # Distribui blocos de uma equipe na proporção de partidas da base.
            company = min(demand,key=lambda c: ((current[c]//seats+1)/demand[c],c))
            links.append({"id":cid,"company":company})
            current[company] += 1
    if links:
        con.execute("""UPDATE crew_directory p SET company=l.company
            FROM jsonb_to_recordset(%s) AS l(id text,company text)
            WHERE p.id=l.id AND p.company IS NULL""", (Jsonb(links),))
    return len(links)


def person(fields):
    first, last, role, base, status = (value.strip() for value in fields[:5])
    company = fields[5].strip().upper() if len(fields) == 6 else None
    if company is not None and not re.fullmatch(r"[A-Z]{3}", company):
        raise ValueError("Informe o código ICAO da companhia operadora com três letras.")
    base = base.upper()
    if not all(1 <= len(v) <= 120 and v.isprintable() for v in (first,last)):
        raise ValueError("Confira o nome e o sobrenome.")
    if role not in ROLES or status not in {"Disponível", "Reserva"}:
        raise ValueError("Cargo ou situação inválidos.")
    if not re.fullmatch(r"[A-Z]{3}",base):
        raise ValueError("Informe o código IATA da base.")
    return dict(zip(MEMBER_FIELDS,(first,last,role,base,status,company)))


def add(con, fields, registration_key=None):
    row = person(fields)
    if row["company"] not in companies(con):
        raise ValueError("Selecione uma companhia operadora do cadastro ANAC.")
    if not con.execute("SELECT 1 FROM vra_airports WHERE iata=%s",(row["base"],)).fetchone():
        raise ValueError("A base indicada não consta no cadastro de aeroportos.")
    for _ in range(12):
        cid = str(10_000_000 + secrets.randbelow(90_000_000))
        added = con.execute("""INSERT INTO crew_directory(id,first_name,last_name,role,base,status,company,registration_key)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
            (cid, *(row[k] for k in MEMBER_FIELDS), registration_key)).fetchone()
        if added:
            return added["id"], True
        if registration_key:
            prior = con.execute("SELECT * FROM crew_directory WHERE registration_key=%s",(registration_key,)).fetchone()
            if prior:
                if any(prior[k] != row[k] for k in MEMBER_FIELDS):
                    raise HTTPException(409,"Este cadastro já foi salvo com outros dados. Confira a lista de tripulantes.")
                return prior["id"], False
    raise HTTPException(503,"Não foi possível gerar a matrícula agora. Tente salvar novamente.")


def parse(content):
    rows = []
    seen = set()
    in_table = ended = False
    for number, line in enumerate(content.lstrip("\ufeff").splitlines(), 1):
        parts = [value.strip() for value in line.split("|")]
        if not in_table:
            if parts in (HEADER, HEADER + ["Companhia"]):
                in_table = True
                width = len(parts)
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
        if ended or len(parts) != width:
            raise ValueError(f"Linha {number}: esperados {width} campos separados por |.")
        try:
            if not re.fullmatch(r"[0-9]{1,20}", parts[0]):
                raise ValueError("Informe uma matrícula com até 20 dígitos.")
            row = {"id": parts[0], **person(parts[1:])}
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
    unknown = {r["company"] for r in rows if r["company"]} - set(companies(con))
    if unknown:
        raise ValueError("Companhias ausentes do cadastro ANAC: " + ", ".join(sorted(unknown)))
    current = {r["id"]: r for r in con.execute(
        "SELECT * FROM crew_directory WHERE id = ANY(%s)", ([r["id"] for r in rows],)
    )}
    new = []
    for row in rows:
        previous = current.get(row["id"])
        if previous is None:
            new.append(row)
        elif any(previous[k] != row[k] for k in COLUMNS if k != "company" or row[k] is not None):
            raise ValueError(f"Matrícula {row['id']} já cadastrada com dados diferentes. Confira o arquivo.")
    if confirm and new:
        con.execute("""
            INSERT INTO crew_directory (id,first_name,last_name,role,base,status,company)
            SELECT id,first_name,last_name,role,base,status,company
            FROM jsonb_populate_recordset(NULL::crew_directory,%s)
        """, (Jsonb(new),))
    return dict(total=len(rows), new=len(new), existing=len(current),
                status=Counter(r["status"] for r in rows))


def listing(con, q, page):
    where = " WHERE strpos(lower(concat_ws(' ',id,first_name,last_name,role,base,status,company)),lower(%s))>0"
    total = con.execute("SELECT count(*) n FROM crew_directory" + where, (q,)).fetchone()["n"]
    items = con.execute(f"SELECT {PUBLIC_COLUMNS} FROM crew_directory" + where + " ORDER BY id LIMIT 20 OFFSET %s",
                        (q, (page - 1) * 20)).fetchall()
    return dict(total=total, items=items, companies=companies(con))
