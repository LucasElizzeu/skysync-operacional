"""Cenários em memória sobre uma rotação da proposta ANAC."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from . import optimizer
from .crew_rotations import COMPOSITION, Member, Rotation
from .domain import RULES
from .personal import BRASILIA, airport_zones

MINUTE = timedelta(minutes=1)
ABSENCE = "Indisponibilidade de tripulante"
TEST_RESERVE = "reserva-teste"


def snapshot(con):
    con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    return con.execute("SELECT created,summary FROM vra_proposal_summary WHERE id=1").fetchone()


def choices(con, day, include_unstaffed=False):
    saved = snapshot(con)
    condition = "NOT cancelled AND dep IS NOT NULL AND arr>dep"
    if not include_unstaffed:
        condition += " AND cardinality(crew)>0"
    days = [r["day"] for r in con.execute(f"""SELECT DISTINCT dep::date AS day FROM vra_proposal_legs
            WHERE {condition} ORDER BY day""")]
    selected = day if day in days else (days[0] if days else None)
    flights = con.execute(f"""SELECT id, company, number, origin, dest, dep, crew FROM vra_proposal_legs
        WHERE dep::date=%s AND {condition} ORDER BY (cardinality(crew)>0) DESC,dep,id""", (selected,)).fetchall()
    ids = {cid for leg in flights for cid in leg["crew"]}
    people = con.execute("""SELECT id,first_name || ' ' || last_name AS name,role FROM crew_directory
        WHERE id=ANY(%s) ORDER BY id""", (sorted(ids),)).fetchall()
    return dict(version=saved["created"] if saved else None, days=days, day=selected,
                flights=flights, people={p["id"]:p for p in people})


def load(con, request, *, operational=False):
    saved = (con.execute("SELECT created,summary FROM vra_proposal_summary WHERE id=1 FOR UPDATE").fetchone()
             if operational else snapshot(con))
    if not saved or saved["created"] != request.version:
        raise HTTPException(409,"A proposta mudou. Atualize a lista de voos e simule novamente.")
    legs = con.execute("""SELECT id,company,number,origin,dest,dep,arr,crew FROM vra_proposal_legs
        WHERE coalesce(rotation_id,id)=(SELECT coalesce(rotation_id,id) FROM vra_proposal_legs
            WHERE id=%s AND NOT cancelled AND (%s OR cardinality(crew)>0)) AND NOT cancelled
            AND dep IS NOT NULL AND arr>dep ORDER BY dep,id""",(request.flight_id,operational)).fetchall()
    if not legs:
        raise HTTPException(404,"O voo escolhido não tem equipe nesta proposta.")
    base, company = legs[0]["origin"], legs[0]["company"]
    people = {p["id"]:p for p in con.execute("""SELECT id,first_name || ' ' || last_name AS name,role,base,company
        FROM crew_directory WHERE base=%s AND company=%s ORDER BY id""",(base,company))}
    if any(f["company"] != company or not set(f["crew"]).issubset(people) for f in legs):
        raise HTTPException(409,"Os vínculos da equipe mudaram. Recalcule a proposta antes de simular.")
    week = date.fromisoformat(saved["summary"]["start"])
    epoch = datetime.combine(week,time.min,BRASILIA)
    def minutes(stamp):
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=BRASILIA)
        return (stamp - epoch) // MINUTE

    zone = ZoneInfo(airport_zones(con)[base])
    offset = int((epoch.astimezone(zone).utcoffset()-epoch.utcoffset()).total_seconds()/60)
    members = {cid:Member(cid,False,day_offset=offset) for cid in people}
    fixed = con.execute("""SELECT min(dep) AS first,max(arr) AS last,crew FROM vra_proposal_legs
        WHERE crew && %s::text[] AND NOT (id=ANY(%s)) GROUP BY coalesce(rotation_id,id),crew""",
        (list(people),[f["id"] for f in legs])).fetchall()
    for duty in fixed:
        start = minutes(duty["first"]) - RULES["report_minutes"]
        end = minutes(duty["last"]) + RULES["release_minutes"]
        for cid in duty["crew"]:
            if cid in members:
                members[cid].shifts.append((start,end))
                members[cid].minutes += end-start
    blocks = defaultdict(list)
    reserves = defaultdict(list)
    for row in con.execute("""SELECT member_id,begins,ends,leg_ids FROM vra_duty_absences
            WHERE member_id=ANY(%s)""",(list(people),)):
        blocks[row["member_id"]].append((minutes(row["begins"]),minutes(row["ends"])))
        members[row["member_id"]].absent_legs |= frozenset(row["leg_ids"])
    for row in con.execute("""SELECT member_id,day,entry FROM member_days WHERE member_id=ANY(%s)
        AND day BETWEEN %s::date-2 AND %s::date+8 AND entry->>'source'='Gestor'""",
        (list(people),week,week)):
        entry, cid = row["entry"], row["member_id"]
        if entry["kind"] == "Folga":
            begin = datetime.combine(row["day"],time.min,zone)
            blocks[cid].append((minutes(begin),minutes(begin+timedelta(days=1))))
        else:
            begin = minutes(datetime.fromisoformat(entry["report"]))
            end = minutes(datetime.fromisoformat(entry["end"]))
            if entry["kind"] == "Reserva":
                reserves[cid].append((begin,end))
                continue
            rest = RULES["min_rest_minutes"]
            blocks[cid].append((begin-rest,end+rest))
            if 0 <= begin < 7*1440:
                members[cid].shifts.append((begin,end))
                members[cid].minutes += end-begin
    flights = {}
    for leg in legs:
        fid = str(leg["id"])
        flights[fid] = dict(id=fid, label=leg["company"]+leg["number"], origin=leg["origin"],
            dest=leg["dest"], dep=minutes(leg["dep"]), arr=minutes(leg["arr"]), crew=leg["crew"],
            rotation=str(legs[0]["id"]), required=COMPOSITION, cancelled=False)
    return epoch, flights, people, members, blocks, reserves


def simulate(context, request):
    epoch, flights, people, members, blocks, reserves = context
    target = flights[str(request.flight_id)]
    first, last = next(iter(flights.values())), next(reversed(flights.values()))
    event = dict(kind=request.kind,target=target["id"],planned_dep=target["dep"],
                 start=first["dep"],end=last["arr"],delay=request.delay)
    if request.kind == ABSENCE:
        cid = request.member_id
        if cid not in target["crew"]:
            raise HTTPException(422,"Selecione um tripulante escalado no voo.")
        event["target"] = cid
        if request.test_reserve:
            reserve = dict(people[cid],id=TEST_RESERVE,name="Reserva de teste",assignment_penalty=1)
            people = {**people,TEST_RESERVE:reserve}
            members = {**members,TEST_RESERVE:Member(TEST_RESERVE,True)}
    elif request.member_id or request.test_reserve:
        raise HTTPException(422,"A seleção de tripulante e reserva se aplica à simulação de falta.")
    def available(cid,start,end):
        member = members[cid]
        duty_reserves = reserves.get(cid, ())
        if duty_reserves:
            member = Member(cid,member.reserve,member.shifts.copy(),member.minutes,
                            day_offset=member.day_offset,absent_legs=member.absent_legs)
            for begin,finish in duty_reserves:
                if begin <= start and end <= finish:
                    # A convocação ocupa a reserva publicada e conta uma única jornada.
                    start,end = begin,finish
                elif start < finish+RULES["min_rest_minutes"] and end > begin-RULES["min_rest_minutes"]:
                    return False
                elif 0 <= begin < 7*1440:
                    member.shifts.append((begin,finish))
                    member.minutes += finish-begin
        rotation = Rotation(first["origin"],people[cid]["company"],start,end,tuple(map(int,flights)))
        return (member.available(rotation)
                and not any(start < b and end > a for a,b in blocks[cid]))

    data = dict(flights=flights,crew=people,airports={f[k] for f in flights.values() for k in ("origin","dest")})
    candidate, metrics, error = optimizer.solve(data,[event],[],dict(seconds=8,workers=1,seed=117,gap=0),
                                                 available=available)
    if candidate is None:
        raise HTTPException(409,f"CP-SAT · {metrics['solver']}. {error}")
    def times_and_crew(f):
        return dict(dep=epoch+f["dep"]*MINUTE, arr=epoch+f["arr"]*MINUTE, crew=f["crew"])
    result = []
    used = set()
    for fid,old in flights.items():
        new = candidate["flights"][fid]
        status = "Cancelado" if new["cancelled"] else "Com equipe" if new["crew"] else "Sem equipe"
        used.update(old["crew"])
        used.update(new["crew"])
        result.append(dict(id=fid,label=old["label"],origin=old["origin"],dest=old["dest"],status=status,
            before=times_and_crew(old), after=None if new["cancelled"] else times_and_crew(new)))
    return dict(solver=metrics["solver"], seconds=metrics["total"], legs=result,
                people={cid:people[cid] for cid in sorted(used)})
