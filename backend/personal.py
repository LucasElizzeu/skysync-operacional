"""Convites individuais e jornadas publicadas por matrícula."""
import hashlib
import re
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from .crew_directory import companies
from .domain import RULES

SCHEMA = """
ALTER TABLE accounts ADD COLUMN IF NOT EXISTS member_id text UNIQUE REFERENCES crew_directory(id);
UPDATE accounts SET role='Tripulante' WHERE role='Leitor';
CREATE TABLE IF NOT EXISTS member_invites (
 member_id text PRIMARY KEY REFERENCES crew_directory, email text NOT NULL, digest text UNIQUE NOT NULL,
 expires timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS member_days (
 member_id text REFERENCES crew_directory, day date NOT NULL, entry jsonb NOT NULL,
 PRIMARY KEY(member_id,day));
CREATE TABLE IF NOT EXISTS member_changes (
 id bigserial PRIMARY KEY, member_id text NOT NULL REFERENCES crew_directory, day date NOT NULL,
 created timestamptz NOT NULL DEFAULT now(), previous jsonb, current jsonb, seen timestamptz);
CREATE INDEX IF NOT EXISTS member_changes_person ON member_changes(member_id,id DESC);
"""
BRASILIA = ZoneInfo("America/Sao_Paulo")


def invite(con, cid, email):
    if not con.execute("SELECT id FROM crew_directory WHERE id=%s FOR UPDATE", (cid,)).fetchone():
        raise HTTPException(404, "Matrícula não encontrada.")
    if con.execute("""SELECT 1 FROM accounts WHERE member_id=%s OR
        (email=%s AND (role='Gestor' OR member_id IS NOT NULL))""", (cid,email)).fetchone():
        raise HTTPException(409, "A matrícula ou a conta já possui vínculo.")
    code = secrets.token_urlsafe(24)
    row = con.execute("""INSERT INTO member_invites VALUES (%s,%s,%s,now()+interval '48 hours')
        ON CONFLICT(member_id) DO UPDATE SET email=excluded.email,digest=excluded.digest,
        expires=excluded.expires RETURNING expires""",
        (cid,email,hashlib.sha256(code.encode()).hexdigest())).fetchone()
    return dict(code=code, **row)


def redeem(con, email, code):
    found = con.execute("""DELETE FROM member_invites WHERE digest=%s AND email=%s AND expires>now()
        RETURNING member_id""", (hashlib.sha256(code.strip().encode()).hexdigest(),email)).fetchone()
    if not found:
        raise HTTPException(403, "Convite inválido, vencido ou emitido para outro e-mail.")
    return found["member_id"]


def write_day(con, member, day, old, new):
    if old == new:
        return False
    if new is None:
        con.execute("DELETE FROM member_days WHERE member_id=%s AND day=%s", (member,day))
    else:
        con.execute("""INSERT INTO member_days VALUES (%s,%s,%s) ON CONFLICT(member_id,day)
            DO UPDATE SET entry=excluded.entry""", (member,day,Jsonb(new)))
    con.execute("""INSERT INTO member_changes(member_id,day,previous,current) VALUES (%s,%s,%s,%s)""",
        (member,day,Jsonb(old) if old else None,Jsonb(new) if new else None))
    return True


def operator_matches(flight, company):
    return bool(company and re.fullmatch(company + r"[0-9]{1,4}[A-Z]?", flight))


def set_company(con, cid, company):
    con.execute("SELECT pg_advisory_xact_lock(592711)")
    person = con.execute("SELECT company FROM crew_directory WHERE id=%s FOR UPDATE", (cid,)).fetchone()
    if not person:
        raise HTTPException(404, "Matrícula não encontrada.")
    if company == person["company"]:
        return 0
    if person["company"]:
        raise HTTPException(409, "Esta matrícula já está vinculada a uma companhia.")
    if company not in companies(con):
        raise HTTPException(422, "Selecione uma companhia operadora do cadastro ANAC.")
    con.execute("UPDATE crew_directory SET company=%s WHERE id=%s", (company,cid))
    withdrawn = 0
    for row in con.execute("""SELECT day,entry FROM member_days WHERE member_id=%s
                              AND entry->>'kind'='Jornada' ORDER BY day""", (cid,)):
        if any(not operator_matches(leg["flight"],company) for leg in row["entry"]["legs"]):
            withdrawn += write_day(con,cid,row["day"],row["entry"],None)
    return withdrawn


def airport_zones(con):
    # LAZ, na Bahia, ainda aguarda confirmação de ICAO no catálogo do projeto.
    return {r["iata"]:r["zone"] or BRASILIA.key for r in con.execute("""
        SELECT a.iata,c.record->>'timezone' AS zone FROM vra_airports a
        LEFT JOIN commercial_airports c ON c.icao=a.icao""")}


def publish_proposal(con, expected_digest):
    con.execute("SELECT pg_advisory_xact_lock(592711)")
    row = con.execute("SELECT summary FROM vra_proposal_summary WHERE id=1 FOR SHARE").fetchone()
    if not row or row["summary"].get("crew_sha256") != expected_digest:
        raise HTTPException(409, "A proposta mudou. Atualize e confira antes de publicar.")
    summary = row["summary"]
    zones = airport_zones(con)
    people = {p["id"]:p for p in con.execute("SELECT id,role,company FROM crew_directory")}
    days = {}
    first_days = {}
    owners = {}
    for f in con.execute("""SELECT * FROM vra_proposal_legs WHERE cardinality(crew)>0 ORDER BY dep,id"""):
        dep = f["dep"].replace(tzinfo=BRASILIA)
        arr = f["arr"].replace(tzinfo=BRASILIA)
        local = dep.astimezone(ZoneInfo(zones[f["origin"]]))
        leg = dict(id=f["id"], flight=f['company']+f['number'], origin=f["origin"], dest=f["dest"],
                   dep=local.isoformat(), arr=arr.astimezone(ZoneInfo(zones[f["dest"]])).isoformat())
        rotation = f["rotation_id"] or f["id"]
        report = local - timedelta(minutes=RULES["report_minutes"])
        day = first_days.setdefault(rotation, report.date())
        for cid in f["crew"]:
            if people[cid]["company"] != f["company"]:
                raise HTTPException(409,"A companhia do voo difere da matrícula. Recalcule a proposta antes de publicar.")
            key = cid,day
            if owners.setdefault(key,rotation) != rotation:
                raise HTTPException(409,"Há duas jornadas da mesma matrícula no mesmo dia local. Revise a proposta.")
            if key not in days:
                days[key] = dict(kind="Jornada", origin=f["origin"], role=people[cid]["role"], legs=[],
                    report=report.isoformat(), source="VRA", week=summary["start"])
            days[key]["legs"].append(leg)
            days[key]["end"]=(arr+timedelta(minutes=RULES["release_minutes"])).astimezone(ZoneInfo(zones[f["dest"]])).isoformat()
    old = {(r["member_id"],r["day"]):r["entry"] for r in con.execute(
        """SELECT * FROM member_days WHERE day BETWEEN %s::date-1 AND %s::date+1
           OR entry->>'week'=%s""", (summary["start"],summary["end"],summary["start"]))}
    changes = []
    for key in sorted(days.keys() | old.keys()):
        if key not in days:
            prior=old[key]
            if prior.get("source") != "VRA" or prior.get("week",summary["start"]) != summary["start"]:
                continue
        before, after = old.get(key),days.get(key)
        if before and after and before.get("source")=="Gestor":
            covered_reserve = (before["kind"]=="Reserva"
                and datetime.fromisoformat(before["report"]) <= datetime.fromisoformat(after["report"])
                and datetime.fromisoformat(after["end"]) <= datetime.fromisoformat(before["end"]))
            if not covered_reserve:
                raise HTTPException(409,f"A matrícula {key[0]} já possui um período individual em {key[1]:%d/%m/%Y}. Revise antes de publicar.")
        if before and after and before.get("source") == "VRA":
            original = before.get("scheduled_report",before.get("report"))
            if "scheduled_report" in before and original == after["report"]:
                after.update(report=before["report"],scheduled_report=original)
            if "week" not in before:
                con.execute("UPDATE member_days SET entry=entry || %s WHERE member_id=%s AND day=%s",
                            (Jsonb({"week":summary["start"]}),*key))
                before={**before,"week":summary["start"]}
        if before != after:
            changes.append(dict(member_id=key[0],day=key[1].isoformat(),previous=before,current=after))
    for offset in range(0,len(changes),250):
        batch = Jsonb(changes[offset:offset+250])
        con.execute("""WITH edits AS (
                SELECT * FROM jsonb_to_recordset(%s) AS e(member_id text,day date,previous jsonb,current jsonb)
            ), saved AS (
                INSERT INTO member_days SELECT member_id,day,current FROM edits WHERE current IS NOT NULL
                ON CONFLICT(member_id,day) DO UPDATE SET entry=excluded.entry
            ), removed AS (
                DELETE FROM member_days m USING edits e
                WHERE e.current IS NULL AND (m.member_id,m.day)=(e.member_id,e.day)
            ) INSERT INTO member_changes(member_id,day,previous,current)
              SELECT member_id,day,previous,current FROM edits ORDER BY member_id,day""",(batch,))
    return len(changes)


def planned_duty(con, person, day, start, legs, old):
    if not start or not legs:
        raise HTTPException(422,"Informe a apresentação e os trechos da programação confirmada.")
    zones=airport_zones(con)
    saved_ids={leg["id"] for leg in (old or {}).get("legs",[])}
    normalized=[]
    for leg in legs:
        if not operator_matches(leg["flight"],person["company"]):
            raise HTTPException(422, f"Todos os trechos devem ser operados pela companhia {person['company']}.")
        origin,dest=leg["origin"],leg["dest"]
        if origin not in zones or dest not in zones or origin==dest:
            raise HTTPException(422,"Confira a origem e o destino no cadastro de aeroportos.")
        try:
            departure=datetime.fromisoformat(leg["dep"])
            arrival=datetime.fromisoformat(leg["arr"])
            if departure.tzinfo or arrival.tzinfo:
                raise ValueError
        except ValueError:
            raise HTTPException(422,"Informe as datas e os horários locais de partida e chegada.")
        dep=departure.replace(tzinfo=ZoneInfo(zones[origin]))
        arr=arrival.replace(tzinfo=ZoneInfo(zones[dest]))
        if arr<=dep or (normalized and (origin!=normalized[-1]["dest"] or dep<datetime.fromisoformat(normalized[-1]["arr"]))):
            raise HTTPException(422,"Confira a sequência dos aeroportos e os horários dos trechos.")
        lid=leg["id"] if leg["id"] in saved_ids else secrets.token_hex(12)
        if any(item["id"]==lid for item in normalized):
            raise HTTPException(422,"Trecho repetido na jornada.")
        normalized.append(dict(id=lid,flight=leg["flight"],origin=origin,dest=dest,dep=dep.isoformat(),arr=arr.isoformat()))
    first=normalized[0]
    report=datetime.combine(day,start,ZoneInfo(zones[first["origin"]]))
    first_dep=datetime.fromisoformat(first["dep"])
    if report>first_dep or first_dep-report>timedelta(days=1):
        raise HTTPException(422,"Confira a data e a hora da apresentação em relação à primeira partida.")
    return dict(kind="Jornada",source="Gestor",origin=first["origin"],role=person["role"],legs=normalized,
                report=report.isoformat(),end=(arr+timedelta(minutes=RULES["release_minutes"])).isoformat())


def publish_period(con, cid, day, kind, start, end, expected, legs):
    con.execute("SELECT pg_advisory_xact_lock(592711)")
    person = con.execute("SELECT role,base,company FROM crew_directory WHERE id=%s", (cid,)).fetchone()
    if not person:
        raise HTTPException(404,"Matrícula não encontrada.")
    row = con.execute("SELECT entry FROM member_days WHERE member_id=%s AND day=%s", (cid,day)).fetchone()
    old = row["entry"] if row else None
    if old != expected:
        raise HTTPException(409,"A escala foi atualizada. Consulte a data novamente.")
    if kind == "Jornada" and not person["company"]:
        raise HTTPException(409,"Vincule a matrícula à companhia antes de publicar uma jornada de voo.")
    if old and old.get("source")=="VRA":
        if kind != "Jornada" or not start:
            raise HTTPException(409,"Uma jornada de voo já está publicada nessa data. Ajuste a apresentação.")
        if any(not operator_matches(leg["flight"],person["company"]) for leg in old["legs"]):
            raise HTTPException(409,"A jornada contém voo de outra companhia. Revise a distribuição.")
        first = datetime.fromisoformat(old["legs"][0]["dep"])
        report = datetime.combine(day,start,first.tzinfo)
        if report > first:
            raise HTTPException(422,"A apresentação deve ocorrer até a partida do primeiro voo.")
        new = {**old,"report":report.isoformat()}
        if new["report"] != old["report"]:
            new["scheduled_report"]=old.get("scheduled_report",old["report"])
    elif kind=="Jornada":
        new=planned_duty(con,person,day,start,legs,old)
    elif kind=="Retirar":
        new = None
    elif kind in ("Folga","Reserva"):
        new = dict(kind=kind,origin=person["base"],role=person["role"],legs=[],source="Gestor")
        if kind=="Reserva":
            if not start or not end or end <= start:
                raise HTTPException(422,"Informe o início e o término da reserva no mesmo dia.")
            zone = ZoneInfo(airport_zones(con)[person["base"]])
            new.update(report=datetime.combine(day,start,zone).isoformat(),end=datetime.combine(day,end,zone).isoformat())
    else:
        raise HTTPException(422,"Selecione uma reserva ou folga.")
    if new and new.get("report"):
        overlap=con.execute("""SELECT 1 FROM member_days WHERE member_id=%s AND day<>%s
            AND (entry->>'report')::timestamptz<%s::timestamptz AND (entry->>'end')::timestamptz>%s::timestamptz""",
            (cid,day,new["end"],new["report"])).fetchone()
        if overlap:
            raise HTTPException(409,"Horário sobreposto a outro período publicado da matrícula.")
    return write_day(con,cid,day,old,new)


def mine(con, member):
    con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    person = con.execute("SELECT id,first_name,role,base,company FROM crew_directory WHERE id=%s",(member,)).fetchone()
    days = con.execute("""SELECT day,entry FROM member_days WHERE member_id=%s
        AND (entry->>'kind'<>'Jornada' OR %s) ORDER BY day""",(member,bool(person["company"]))).fetchall()
    changes = con.execute("""SELECT id,day,created,previous,current,seen FROM member_changes
        WHERE member_id=%s ORDER BY id DESC""",(member,)).fetchall()
    return dict(person=person,days=days,changes=changes,zone=airport_zones(con)[person["base"]])
