"""Registro transacional de ocorrências na escala de trabalho da ANAC."""
from datetime import datetime, timedelta

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

from . import personal, roster_simulation
from .domain import RULES
from .store import audit


def register(con, request, actor):
    con.execute("SELECT pg_advisory_xact_lock(592711)")
    payload = request.model_dump(mode="json")
    previous = con.execute("SELECT actor,request,result FROM vra_disruptions WHERE request_id=%s",
                           (request.request_id,)).fetchone()
    if previous:
        if previous["request"] != payload or previous["actor"] != actor:
            raise HTTPException(409,"Esta ocorrência já foi registrada com outros dados.")
        return previous["result"]
    context = roster_simulation.load(con,request,operational=True)
    result = roster_simulation.simulate(context,request)
    for leg in result["legs"]:
        after = leg["after"]
        if after is None:
            con.execute("UPDATE vra_proposal_legs SET cancelled=true,crew='{}' WHERE id=%s",(int(leg["id"]),))
        else:
            dep,arr = (after[k].astimezone(personal.BRASILIA).replace(tzinfo=None) for k in ("dep","arr"))
            con.execute("UPDATE vra_proposal_legs SET dep=%s,arr=%s,day=%s,crew=%s WHERE id=%s",
                        (dep,arr,dep.date(),after["crew"],int(leg["id"])))
    summary = con.execute("SELECT summary FROM vra_proposal_summary WHERE id=1").fetchone()["summary"]
    summary.update(con.execute("""SELECT count(*) FILTER (WHERE cardinality(crew)>0) AS assigned,
        count(*) FILTER (WHERE NOT cancelled AND cardinality(crew)=0) AS uncovered,
        count(*) FILTER (WHERE cancelled) AS operational_cancelled FROM vra_proposal_legs""").fetchone())
    role_counts = con.execute("""SELECT role,count(*) AS n,count(*) FILTER (WHERE status='Reserva') AS reserves
        FROM crew_directory JOIN (SELECT DISTINCT unnest(crew) AS id FROM vra_proposal_legs) t USING(id)
        GROUP BY role""").fetchall()
    summary.update(used=sum(r["n"] for r in role_counts),reserves_used=sum(r["reserves"] for r in role_counts),
                   used_by_role={r["role"]:r["n"] for r in role_counts})
    sizes = con.execute("""SELECT n,count(*) AS total FROM (SELECT count(*) AS n FROM vra_proposal_legs
        WHERE cardinality(crew)>0 GROUP BY coalesce(rotation_id,id)) rotations GROUP BY n""").fetchall()
    summary["rotations"] = {str(row["n"]):row["total"] for row in sizes}
    con.execute("UPDATE vra_proposal_summary SET summary=%s,created=clock_timestamp() WHERE id=1",(Jsonb(summary),))
    result["published_days"] = personal.publish_proposal(con,summary["crew_sha256"])
    result = jsonable_encoder(result)
    con.execute("INSERT INTO vra_disruptions(request_id,actor,request,result) VALUES (%s,%s,%s,%s)",
                (request.request_id,actor,Jsonb(payload),Jsonb(result)))
    if request.kind == roster_simulation.ABSENCE:
        legs = result["legs"]
        begins = datetime.fromisoformat(legs[0]["before"]["dep"])-timedelta(minutes=RULES["report_minutes"])
        ends = datetime.fromisoformat(legs[-1]["before"]["arr"])+timedelta(minutes=RULES["release_minutes"])
        con.execute("INSERT INTO vra_duty_absences(request_id,member_id,begins,ends,leg_ids) VALUES (%s,%s,%s,%s,%s)",
                    (request.request_id,request.member_id,begins,ends,[int(leg["id"]) for leg in legs]))
    audit(con,actor,"Disrupção na escala ANAC",request.kind,
          {"voo":request.flight_id,"ocorrência":str(request.request_id),"jornadas atualizadas":result["published_days"]})
    return result
