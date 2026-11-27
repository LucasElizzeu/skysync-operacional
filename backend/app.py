import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
from collections import Counter
from contextlib import asynccontextmanager, suppress
from datetime import date, datetime, time as clock_time
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    Response,
)
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.staticfiles import StaticFiles
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from . import personal, catalog, coverage, crew_directory, roster_operations, roster_simulation, vra, vra_proposal, vra_sync
from .domain import EPOCH, KINDS, RULES, active, compare, duties, overview, stamp
from .optimizer import affected_legs, solve
from .store import (
    audit,
    db,
    init,
    password_hash,
    pending,
    published,
    public_deployment,
    state,
    visible_flight,
)
from .validator import validate


@asynccontextmanager
async def lifespan(app):
    init()
    worker = None
    if os.getenv("RENDER") == "true" or os.getenv("SKYSYNC_AUTO_VRA") == "1":
        worker = asyncio.create_task(vra_sync.run())
    try:
        yield
    finally:
        if worker:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


app = FastAPI(
    title="SkySync", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
)
log = logging.getLogger("skysync")


@app.middleware("http")
async def headers(req, call_next):
    if (
        req.method not in ("GET", "HEAD", "OPTIONS")
        and req.headers.get("sec-fetch-site") == "cross-site"
    ):
        return JSONResponse({"detail": "Origem não autorizada."}, 403)
    res = await call_next(req)
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["X-Frame-Options"] = "DENY"
    if req.url.path.startswith("/api/"):
        res.headers["Cache-Control"] = "no-store"
    return res


def reject(msg, status=422):
    raise HTTPException(status, msg)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def user(req: Request):
    with db() as con:
        account = con.execute(
            "SELECT a.email,a.role,a.member_id,s.expires AS expires_at FROM sessions s JOIN accounts a USING(email) WHERE s.token=%s AND s.expires>now()",
            (token_hash(req.cookies.get("skysync", "")),),
        ).fetchone()
        if not account:
            reject("Entre novamente para continuar.", 401)
        return account


def manager(u=Depends(user)):
    if u["role"] != "Gestor":
        reject("Acesso restrito ao perfil Gestor.", 403)
    return u


class Login(BaseModel):
    email: str = Field(max_length=180)
    password: str = Field(max_length=256)
    role: Literal["Gestor", "Tripulante"]


class Registration(Login):
    invitation: str = Field(default="", max_length=128)
    password: str = Field(min_length=12, max_length=256)
    manager_id: str = Field(default="", max_length=128)


@app.exception_handler(RequestValidationError)
async def validation_error(req: Request, exc: RequestValidationError):
    if req.url.path in ("/api/register", "/api/login"):
        return JSONResponse({"detail": "Confira o e-mail, a senha e o perfil informados."}, 422)
    return await request_validation_exception_handler(req, exc)


def session_cookie(res, token):
    res.set_cookie(
        "skysync", token, httponly=True, samesite="strict",
        secure=os.getenv("COOKIE_SECURE") == "1", max_age=28800,
    )


def start_session(con, res, email, role):
    token = secrets.token_urlsafe(32)
    con.execute("DELETE FROM sessions WHERE expires<=now()")
    expiry = con.execute(
        "INSERT INTO sessions VALUES(%s,%s,now()+interval '8 hours') RETURNING expires",
        (token_hash(token), email),
    ).fetchone()
    session_cookie(res, token)
    member = con.execute("SELECT member_id FROM accounts WHERE email=%s",(email,)).fetchone()["member_id"]
    return dict(email=email, role=role, member_id=member, expires_at=expiry["expires"])


@app.post("/api/session/extend")
def extend_session(req: Request, res: Response):
    token = req.cookies.get("skysync", "")
    with db() as con:
        row = con.execute("""UPDATE sessions SET expires=now()+interval '8 hours'
                 WHERE token=%s AND expires>now() RETURNING expires AS expires_at""",
                 (token_hash(token),)).fetchone()
        if not row:
            reject("Entre novamente para continuar.", 401)
        session_cookie(res, token)
        return row


@app.get("/api/manager-invitation")
def manager_invitation(u=Depends(manager)):
    with db() as con:
        return con.execute("SELECT code FROM manager_invitation WHERE id=1").fetchone()


@app.post("/api/register", status_code=201)
def register(b: Registration, res: Response):
    email = b.email.strip().lower()
    local, _, domain = email.partition("@")
    if (not local or len(local) > 64 or local.startswith(".") or local.endswith(".")
            or ".." in local or not re.fullmatch(r"[\w.!#$%&'*+/=?^_\x60{|}~-]+", local)
            or "." not in domain or not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in domain.split("."))):
        reject("Informe um endereço de e-mail válido.")
    if not b.password.strip():
        reject("Informe uma senha com pelo menos 12 caracteres.")
    with db() as con:
        if b.role == "Gestor":
            code = con.execute("SELECT code FROM manager_invitation WHERE id=1").fetchone()["code"]
            if not hmac.compare_digest(b.manager_id.strip().encode(), code.encode()):
                reject("ID global de gestor inválido. Confira o convite recebido.", 403)
        member = personal.redeem(con,email,b.invitation) if b.role == "Tripulante" else None
        salt = secrets.token_hex(16)
        created = con.execute(
            """INSERT INTO accounts(email,role,salt,digest,member_id) VALUES(%s,%s,%s,%s,%s)
               ON CONFLICT(email) DO NOTHING RETURNING email""",
            (email, b.role, salt, password_hash(b.password, salt),member),
        ).fetchone()
        if not created:
            reject("Esse e-mail já está cadastrado. Use a opção Entrar.", 409)
        audit(con, email, "Conta criada", f"Cadastro de {b.role}.")
        return start_session(con, res, email, b.role)


@app.post("/api/login")
def login(b: Login, res: Response):
    with db() as con:
        a = con.execute(
            "SELECT * FROM accounts WHERE email=%s", (b.email.strip().lower(),)
        ).fetchone()
        digest = password_hash(b.password, a["salt"] if a else "00" * 16)
        if not a or not hmac.compare_digest(digest, a["digest"]):
            reject(
                "E-mail ou senha incorretos. Confira os dados e tente novamente.", 401
            )
        if b.role != a["role"]:
            reject(
                f"Esta conta tem perfil {a['role']}. Selecione Acesso {a['role']} para entrar.",
                403,
            )
        return start_session(con, res, a["email"], a["role"])


@app.get("/api/me")
def me(u=Depends(user)):
    return u


@app.post("/api/logout")
def logout(req: Request, res: Response):
    with db() as con:
        con.execute(
            "DELETE FROM sessions WHERE token=%s",
            (token_hash(req.cookies.get("skysync", "")),),
        )
    res.delete_cookie("skysync")
    return {"ok": True}


class CrewInvite(BaseModel):
    email: str = Field(min_length=3,max_length=180,pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class Activation(BaseModel):
    invitation: str = Field(min_length=1,max_length=128)


class PublishRoster(BaseModel):
    crew_sha256: str = Field(min_length=64,max_length=64)


class PlannedLeg(BaseModel):
    id: str | None = Field(default=None,max_length=64)
    flight: str = Field(pattern=r"^[A-Z0-9]{2,3}[0-9]{1,4}[A-Z]?$")
    origin: str = Field(pattern="^[A-Z]{3}$")
    dest: str = Field(pattern="^[A-Z]{3}$")
    dep: str = Field(min_length=16,max_length=19)
    arr: str = Field(min_length=16,max_length=19)


class Period(BaseModel):
    day: date
    kind: Literal["Folga","Reserva","Retirar","Jornada"]
    start: clock_time | None = None
    end: clock_time | None = None
    previous: dict | None = None
    legs: list[PlannedLeg] = Field(default_factory=list,max_length=12)


def tripulante(u=Depends(user)):
    if u["role"] != "Tripulante":
        reject("Disponível no acesso Tripulante.",403)
    return u


@app.post("/api/crew-directory/{cid}/invitation")
def crew_invitation(cid: str, b: CrewInvite,u=Depends(manager)):
    with db() as con:
        result = personal.invite(con,cid,b.email.strip().lower())
        audit(con,u["email"],"Convite individual","Convite de ativação emitido.",{"matrícula":cid})
        return result


@app.post("/api/minha-escala/ativar")
def activate(b: Activation,u=Depends(tripulante)):
    with db() as con:
        member = personal.redeem(con,u["email"],b.invitation)
        if not con.execute("UPDATE accounts SET member_id=%s WHERE email=%s AND member_id IS NULL RETURNING email",
                           (member,u["email"])).fetchone():
            reject("Conta já vinculada.",409)
        audit(con,u["email"],"Ativação de tripulante","Conta vinculada por convite.",{"matrícula":member})
        return {"ok":True}


@app.get("/api/minha-escala")
def personal_roster(u=Depends(tripulante)):
    if not u["member_id"]:
        return {"person":None}
    with db() as con:
        return personal.mine(con,u["member_id"])


@app.post("/api/minha-escala/mudancas/{change_id}/ler")
def read_change(change_id:int,u=Depends(tripulante)):
    with db() as con:
        if not con.execute("UPDATE member_changes SET seen=coalesce(seen,now()) WHERE id=%s AND member_id=%s RETURNING id",
                           (change_id,u["member_id"])).fetchone():
            reject("Aviso não encontrado.",404)
        return {"ok":True}


@app.post("/api/vra-proposal/publish")
def publish_personal_proposal(b: PublishRoster,u=Depends(manager)):
    with db() as con:
        changed=personal.publish_proposal(con,b.crew_sha256)
        if changed:
            audit(con,u["email"],"Publicação de escala ANAC","Escalas individuais atualizadas.",{"jornadas":changed})
        return {"changed":changed}


@app.get("/api/crew-directory/{cid}/period")
def inspect_day(cid:str,day:date,u=Depends(manager)):
    with db() as con:
        row=con.execute("SELECT entry FROM member_days WHERE member_id=%s AND day=%s",(cid,day)).fetchone()
        return {"entry":row["entry"] if row else None}


@app.post("/api/crew-directory/{cid}/period")
def publish_member_period(cid:str,b:Period,u=Depends(manager)):
    with db() as con:
        changed=personal.publish_period(con,cid,b.day,b.kind,b.start,b.end,b.previous,
                                        [leg.model_dump() for leg in b.legs])
        if changed:
            audit(con,u["email"],"Publicação individual",b.kind,{"matrícula":cid,"data":str(b.day)})
        return {"changed":changed}


@app.get("/api/dashboard")
def dashboard(week: date | None = None, u=Depends(manager)):
    with db() as con:
        s = state(con)
        data = published(con, s["version"])
        events = pending(con)
        stats = overview(data)
        impacts = {e["event_id"]: affected_legs(data, e) for e in events}
        impacted = {leg["id"] for legs in impacts.values() for leg in legs}
        scheduled = coverage.scheduled_ports(data)
        in_week = [a for a in data["airports"].values() if a["icao"] in scheduled]
        stats["regions"] = len({p["region"] for p in in_week})
        stats["scheduled_airports"] = len(in_week)
        meta = coverage.reference()["metadata"]
        if u["role"] == "Gestor":
            calculated = validate(data)
            warnings = [
                d
                for r in calculated
                if not r["ok"] and r["key"] in ("rest", "work", "duty")
                for d in r["details"]
            ]
            for c in data["crew"].values():
                previous_end = None
                for seq in duties(active(data["flights"]), c["id"]).values():
                    span = (
                        seq[-1]["arr"]
                        - seq[0]["dep"]
                        + RULES["report_minutes"]
                        + RULES["release_minutes"]
                    )
                    if (
                        RULES["max_duty_minutes"]
                        * RULES["operational"]["near_duty_ratio"]
                        <= span
                        <= RULES["max_duty_minutes"]
                    ):
                        warnings.append(f"{c['id']} · {span} minutos de jornada")
                    if previous_end is not None:
                        rest = seq[0]["dep"] - RULES["report_minutes"] - previous_end
                        if (
                            RULES["min_rest_minutes"]
                            <= rest
                            <= RULES["min_rest_minutes"]
                            + RULES["operational"]["near_rest_minutes"]
                        ):
                            warnings.append(
                                f"{c['id']} · repouso de {rest} min antes do voo {seq[0]['id']}"
                            )
                    previous_end = seq[-1]["arr"] + RULES["release_minutes"]
            stats["warnings"] = len(warnings)
        else:
            stats.pop("crew")
        routes = Counter((f["origin"], f["dest"]) for f in active(data["flights"]))
        return dict(
            stats=stats,
            version=s["version"],
            revision=s["revision"],
            events=len(events),
            duty_alerts=warnings if u["role"] == "Gestor" else [],
            alerts=[public_event(e, u, impacts[e["event_id"]]) for e in events],
            routes=[
                dict(
                    origin=a,
                    dest=b,
                    count=n,
                    affected=any(
                        k in impacted and f["origin"] == a and f["dest"] == b
                        for k, f in data["flights"].items()
                    ),
                )
                for (a, b), n in sorted(routes.items())
            ],
            airports=in_week,
            vra=week_info(con,week),
            coverage=meta,
            epoch=EPOCH.isoformat(),
        )


def week_info(con, week):
    info = vra.summary(con,week)
    if info is None:
        reject("Semana indisponível no histórico.",404)
    return info


@app.get("/api/vra/info")
def vra_info(week: date | None = None):
    with db() as con:
        return {**week_info(con,week), "demo_credentials": not public_deployment()}


@app.get("/api/vra/sync-status")
def vra_sync_status():
    with db() as con:
        return con.execute("SELECT checked,status,next_week FROM vra_sync WHERE id=1").fetchone()


@app.get("/api/vra/voos")
def vra_voos(day: date | None = None, airport: str = "", company: str = "", status: str = "",
             number: str = "", page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
             week: date | None = None, u=Depends(manager)):
    with db() as con:
        result = vra.flights(con, day, airport.upper(), company.upper(), status.upper(),
                             number.strip(), page, size, week)
        if result is None:
            reject("Semana indisponível no histórico.",404)
        return result


@app.get("/api/coverage-info")
def coverage_info():
    return {**coverage.reference()["metadata"], "demo_credentials": not public_deployment()}


@app.get("/api/health")
def health():
    with db() as con:
        if not con.execute("SELECT 1 FROM workspace WHERE id=1").fetchone():
            reject("Inicialização pendente.", 503)
    return {"status": "ok"}


@app.get("/api/live")
def live():
    # O startup já validou o banco. Sondas periódicas deixam o Neon repousar.
    return {"status": "ok"}


@app.get("/api/coverage")
def evidence(
    q: str = Query("", max_length=100),
    region: str = "",
    uf: str = "",
    service: str = "",
    facility: str = "",
    page: int = Query(1, ge=1),
    size: int = Query(12, ge=1, le=100),
    map_only: bool = False,
    u=Depends(manager),
):
    if service and service not in coverage.FILTERS:
        reject("Filtro de serviço desconhecido.")
    with db() as con:
        v = con.execute("SELECT version FROM workspace WHERE id=1").fetchone()[
            "version"
        ]
        return coverage.selection(
            con,
            published(con, v),
            q,
            region,
            uf,
            service,
            facility,
            page,
            size,
            map_only,
        )


def public_event(e, u, legs):
    ids = [leg["id"] for leg in legs]
    if u["role"] == "Gestor":
        return e | {"affected": ids, "legs": legs}
    return dict(
        kind=e["kind"],
        target="Equipe operacional" if e["kind"] == KINDS[4] else e["target"],
        start=e["start"],
        end=e["end"],
        affected=ids,
        legs=legs,
    )


@app.get("/api/list/{kind}")
def listing(
    kind: Literal["flights", "airports", "crew"],
    q: str = Query("", max_length=100),
    airport: str = "",
    region: str = "",
    day: int = -1,
    situation: str = "",
    page: int = Query(1, ge=1),
    size: int = Query(12, ge=1, le=100),
    draft: bool = False,
    version: int = 0,
    u=Depends(manager),
):
    if (kind == "crew" or draft) and u["role"] != "Gestor":
        reject("Acesso restrito ao perfil Gestor.", 403)
    with db() as con:
        s = state(con)
        ver = version or s["version"]
        source = "workspace" if draft else "versions"
        rowid = 1 if draft else ver
        rows = con.execute(
            f"SELECT data FROM {source} WHERE id=%s", (rowid,)
        ).fetchone()
        if not rows:
            reject("Versão inexistente.", 404)
        data = rows["data"]
        ids = (
            sorted({leg["id"] for e in pending(con) for leg in affected_legs(data, e)})
            if ver == s["version"]
            else []
        )
        conditions = [
            "(key ILIKE %s OR concat_ws(' ',value->>'city',value->>'name',value->>'role',value->>'base',value->>'origin',value->>'dest',value->>'icao',value->>'iata',value->>'state') ILIKE %s)"
        ]
        args = [f"%{q}%", f"%{q}%"]
        if kind == "airports" and draft:
            conditions.append("""(value->>'icao' IN (SELECT icao FROM vra_airports)
                              OR value->>'icao' NOT IN (SELECT icao FROM commercial_airports))""")
        if region and kind == "airports":
            conditions.append("value->>'region'=%s")
            args.append(region)
        if kind == "flights":
            if region:
                ports = [
                    p["id"] for p in data["airports"].values() if p["region"] == region
                ]
                conditions.append(
                    "(value->>'origin'=ANY(%s) OR value->>'dest'=ANY(%s))"
                )
                args.extend([ports, ports])
            if airport:
                airport = catalog.port_code(data["airports"], airport)
                conditions.append("(%s IN (value->>'origin',value->>'dest'))")
                args.append(airport)
            if day >= 0:
                conditions.append("(value->>'dep')::int / 1440 = %s")
                args.append(day)
            if situation == "Afetado":
                conditions.append("key = ANY(%s)")
                args.append(ids)
            elif situation == "Cancelado":
                conditions.append("(value->>'cancelled')::boolean")
            elif situation == "Programado":
                conditions.append(
                    "NOT (value->>'cancelled')::boolean AND NOT(key = ANY(%s))"
                )
                args.append(ids)
        fromsql = (
            f" FROM {source}, jsonb_each(data->%s) WHERE id=%s AND "
            + " AND ".join(conditions)
        )
        args = [kind, rowid] + args
        total = con.execute("SELECT count(*) AS n" + fromsql, args).fetchone()["n"]
        order = "(value->>'dep')::int,key" if kind == "flights" else "key"
        items = [
            r["value"]
            for r in con.execute(
                "SELECT value" + fromsql + f" ORDER BY {order} LIMIT %s OFFSET %s",
                args + [size, (page - 1) * size],
            )
        ]
        if kind == "flights":
            items = [
                (visible_flight(f) if u["role"] == "Leitor" else f)
                | {"affected": f["id"] in ids}
                for f in items
            ]
        return dict(
            items=items,
            total=total,
            page=page,
            size=size,
            version=ver,
            revision=s["revision"],
        )


@app.get("/api/versions")
def versions(u=Depends(manager)):
    with db() as con:
        return list(con.execute("SELECT id,created FROM versions ORDER BY id DESC"))


@app.get("/api/duties/{cid}")
def roster(cid: str, version: int = 0, u=Depends(manager)):
    with db() as con:
        v = version or state(con)["version"]
        row = con.execute("SELECT data FROM versions WHERE id=%s", (v,)).fetchone()
        if not row or cid not in row["data"]["crew"]:
            reject("Tripulante ou versão inexistente.", 404)
        data = row["data"]
        seqs = duties(active(data["flights"]), cid)
        records = []
        for seq in seqs.values():
            a = seq[0]["dep"] - RULES["report_minutes"]
            b = seq[-1]["arr"] + RULES["release_minutes"]
            records.extend(
                [
                    dict(kind="Serviço", start=a, end=b, legs=[f["id"] for f in seq]),
                    dict(
                        kind="Repouso",
                        start=b,
                        end=b + RULES["min_rest_minutes"],
                        legs=[],
                    ),
                ]
            )
        for d in data["crew"][cid]["days_off"]:
            start = d * 1440 + RULES["operational"]["day_off_start_minutes"]
            records.append(
                dict(
                    kind="Folga",
                    start=start,
                    end=start + RULES["min_day_off_minutes"],
                    legs=[],
                )
            )
        return sorted(records, key=lambda r: r["start"])


@app.get("/api/periods")
def public_periods(version: int = 0, u=Depends(manager)):
    with db() as con:
        v = version or state(con)["version"]
        row = con.execute("SELECT data FROM versions WHERE id=%s", (v,)).fetchone()
        if not row:
            reject("Versão inexistente.", 404)
        data = row["data"]
        counts = Counter()
        flights = active(data["flights"])
        for cid, c in data["crew"].items():
            for seq in duties(flights, cid).values():
                begin = seq[0]["dep"] - RULES["report_minutes"]
                end = seq[-1]["arr"] + RULES["release_minutes"]
                counts["Serviço", begin, end] += 1
                counts["Repouso", end, end + RULES["min_rest_minutes"]] += 1
            for day in c["days_off"]:
                begin = day * 1440 + RULES["operational"]["day_off_start_minutes"]
                counts["Folga", begin, begin + RULES["min_day_off_minutes"]] += 1
        return [
            dict(kind=k, start=a, end=b, count=n)
            for (k, a, b), n in sorted(counts.items(), key=lambda pair: pair[0][1])
        ]


class Change(BaseModel):
    revision: int
    record: dict


def fresh(s, rev):
    if s["revision"] != rev:
        reject("Os dados mudaram. Atualize o painel e reveja a operação.", 409)


@app.post("/api/catalog/{kind}")
def edit(
    kind: Literal["airports", "flights", "crew", "rosters"],
    b: Change,
    u=Depends(manager),
):
    with db() as con:
        s = state(con, True)
        fresh(s, b.revision)
        try:
            obj = catalog.parse(kind, b.record, s["data"])
        except (TypeError, ValueError) as e:
            reject(str(e))
        catalog.apply(kind, obj, s["data"])
        con.execute(
            "UPDATE workspace SET data=%s,revision=revision+1 WHERE id=1",
            (Jsonb(s["data"]),),
        )
        audit(
            con,
            u["email"],
            "Cadastro atualizado",
            "Alteração preparada no cenário de trabalho.",
            {"tipo": kind, "id": obj["id"]},
        )
        return {"ok": True}


class Import(BaseModel):
    kind: Literal["airports", "flights", "crew", "rosters"]
    fmt: Literal["csv", "json"]
    content: str = Field(max_length=2000000)
    confirm: bool = False
    revision: int


@app.post("/api/import")
def load_records(b: Import, u=Depends(manager)):
    with db() as con:
        s = state(con, b.confirm)
        fresh(s, b.revision)
        try:
            good, errors = catalog.import_rows(b.kind, b.fmt, b.content, s["data"])
        except ValueError as e:
            reject(str(e))
        if b.confirm:
            if errors:
                reject("Corrija as rejeições antes de importar.")
            con.execute(
                "UPDATE workspace SET data=%s,revision=revision+1 WHERE id=1",
                (Jsonb(s["data"]),),
            )
            audit(
                con,
                u["email"],
                "Importação confirmada",
                f"{len(good)} registros preparados.",
                {"tipo": b.kind},
            )
        return dict(
            count=len(good), preview=good[:5], errors=errors, confirmed=b.confirm
        )


class CrewFile(BaseModel):
    content: str = Field(min_length=1, max_length=2000000)
    confirm: bool = False


class DirectoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    registration_key: UUID | None = None
    first_name: str = Field(min_length=1, max_length=120)
    last_name: str = Field(min_length=1, max_length=120)
    role: str = Field(max_length=50)
    base: str = Field(max_length=3)
    status: str = Field(max_length=15)
    company: str = Field(min_length=3,max_length=3)


class CompanyLink(BaseModel):
    company: str = Field(pattern="^[A-Z]{3}$")


@app.post("/api/crew-directory/{cid}/company")
def link_company(cid: str, b: CompanyLink, u=Depends(manager)):
    with db() as con:
        withdrawn = personal.set_company(con,cid,b.company)
        vra_proposal.synchronize(con)
        audit(con,u["email"],"Vínculo de companhia","Companhia da matrícula confirmada.",
              {"matrícula":cid,"companhia":b.company,"jornadas retiradas":withdrawn})
        return {"company":b.company,"withdrawn":withdrawn}


@app.post("/api/crew-directory", status_code=201)
def create_directory_entry(b: DirectoryEntry, u=Depends(manager)):
    with db() as con:
        con.execute("SELECT pg_advisory_xact_lock(592711)")
        try:
            cid, created = crew_directory.add(con, [getattr(b,k) for k in crew_directory.MEMBER_FIELDS], b.registration_key)
        except ValueError as exc:
            reject(str(exc))
        if created:
            vra_proposal.synchronize(con)
            audit(con,u["email"],"Cadastro de tripulante","Tripulante incluído no cadastro.",{"matrícula":cid})
        return {"id": cid}


@app.get("/api/crew-directory")
def list_crew_directory(q: str = Query("", max_length=120), page: int = Query(1, ge=1, le=1000000),
                        u=Depends(manager)):
    with db() as con:
        return crew_directory.listing(con, q.strip(), page)


@app.post("/api/crew-directory/import")
def import_crew_directory(b: CrewFile, u=Depends(manager)):
    with db() as con:
        if b.confirm:
            con.execute("SELECT pg_advisory_xact_lock(592711)")
        try:
            result = crew_directory.import_file(con, b.content, b.confirm)
        except ValueError as e:
            reject(str(e))
        if b.confirm and result["new"]:
            vra_proposal.synchronize(con)
            audit(con, u["email"], "Importação de tripulantes",
                  f"{result['new']} incluídos no cadastro.",
                  {"incluídos": result["new"], "existentes": result["existing"]})
        return result


@app.get("/api/vra-proposal")
def proposed_roster(scope: Literal["all", "assigned", "uncovered"] = "assigned",
                    airport: str = Query("", max_length=3), member: str = Query("", max_length=20),
                    page: int = Query(1, ge=1, le=1000000), u=Depends(manager)):
    is_manager = u["role"] == "Gestor"
    if member and not is_manager:
        reject("A consulta por matrícula exige o perfil Gestor.", 403)
    with db() as con:
        return vra_proposal.listing(con, scope, airport.strip().upper(), page, is_manager, member.strip())


@app.post("/api/vra-proposal/recalculate")
def recalculate_vra_proposal(u=Depends(manager)):
    with db() as con:
        summary = vra_proposal.synchronize(con)
        if not summary:
            reject("Cadastre os tripulantes antes de recalcular a proposta.")
        audit(con,u["email"],"Revisão da escala proposta","Distribuição semanal conferida.",
              {"etapas com equipe":summary["assigned"],"tripulantes":summary["used"]})
        return summary


class RosterScenario(BaseModel):
    version: datetime
    flight_id: int = Field(gt=0)
    kind: Literal["Atraso","Cancelamento","Indisponibilidade de tripulante"]
    delay: int = Field(default=60,ge=1,le=720)
    member_id: str | None = Field(default=None,max_length=20)
    test_reserve: bool = False


@app.get("/api/simulador")
def simulation_options(day: date | None = None, u=Depends(manager)):
    with db() as con:
        return roster_simulation.choices(con, day)


@app.post("/api/simulador")
def simulate_roster(b: RosterScenario, u=Depends(manager)):
    with db() as con:
        context = roster_simulation.load(con, b)
    return roster_simulation.simulate(context, b)


class RegisteredDisruption(RosterScenario):
    request_id: UUID
    test_reserve: Literal[False] = False


@app.get("/api/operacao/voos")
def operational_flights(day: date | None = None, u=Depends(manager)):
    with db() as con:
        options = roster_simulation.choices(con,day,include_unstaffed=True)
    if options["version"] is None:
        with db() as con:
            vra_proposal.synchronize(con,allow_empty=True)
        with db() as con:
            options = roster_simulation.choices(con,day,include_unstaffed=True)
    return options


@app.post("/api/operacao/disrupcoes")
def register_disruption(b: RegisteredDisruption, u=Depends(manager)):
    with db() as con:
        return roster_operations.register(con,b,u["email"])


class Event(BaseModel):
    kind: Literal[
        "Fechamento de aeroporto",
        "Atraso",
        "Cancelamento",
        "Troca de aeronave",
        "Indisponibilidade de tripulante",
    ]
    target: str = Field(max_length=30)
    start: int = Field(ge=0, lt=10080)
    end: int = Field(gt=0, le=10080)
    delay: int = Field(default=60, ge=1, le=720)
    aircraft: Literal["E190", "A320"] = "A320"
    reason: str = Field(min_length=3, max_length=500)
    revision: int


@app.post("/api/events/preview")
@app.post("/api/events")
def create_event(b: Event, req: Request, u=Depends(manager)):
    save = req.url.path.endswith("/events")
    with db() as con:
        s = state(con, save)
        fresh(s, b.revision)
        if b.end <= b.start:
            reject("O fim precisa ser posterior ao início.")
        bucket = (
            "airports"
            if b.kind == KINDS[0]
            else "crew"
            if b.kind == KINDS[4]
            else "flights"
        )
        if bucket == "airports":
            b.target = catalog.port_code(s["data"]["airports"], b.target)
        if b.target not in s["data"][bucket]:
            reject("Alvo inexistente no cadastro.")
        body = b.model_dump(exclude={"revision"})
        if bucket == "flights":
            body["planned_dep"] = s["data"]["flights"][b.target]["dep"]
        legs = affected_legs(s["data"], body)
        affected = [leg["id"] for leg in legs]
        if save:
            body["initial_affected"] = affected
            body["initial_legs"] = legs
            con.execute("INSERT INTO events(body) VALUES(%s)", (Jsonb(body),))
            con.execute("UPDATE workspace SET revision=revision+1")
            audit(
                con,
                u["email"],
                b.kind,
                b.reason,
                {"alvo": b.target, "trechos": affected},
            )
        return {"affected": affected, "legs": legs, "saved": save}


@app.get("/api/events")
def event_history(u=Depends(manager)):
    with db() as con:
        return list(
            con.execute(
                "SELECT id,created,version,discarded,body FROM events ORDER BY id DESC"
            )
        )


class Withdrawal(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    revision: int


@app.post("/api/events/{eid}/withdraw")
def withdraw(eid: int, b: Withdrawal, u=Depends(manager)):
    with db() as con:
        s = state(con, True)
        fresh(s, b.revision)
        row = con.execute(
            "UPDATE events SET discarded=true WHERE id=%s AND version IS NULL AND NOT discarded RETURNING id",
            (eid,),
        ).fetchone()
        if not row:
            reject("O evento já saiu do cenário em trabalho.", 409)
        con.execute("UPDATE workspace SET revision=revision+1 WHERE id=1")
        audit(
            con, u["email"], "Disrupção retirada do cenário", b.reason, {"evento": eid}
        )
        return {"ok": True}


class Params(BaseModel):
    seconds: float = Field(default=60, gt=0, le=300)
    workers: int = Field(default=1, ge=1, le=8)
    seed: int = Field(default=117, ge=0, le=999999)
    gap: float = Field(default=0, ge=0, le=0.05)


def run_one(rid, s, base, events, all_events, params, who):
    try:
        edited = [
            k for k, f in s["data"]["flights"].items() if f != base["flights"].get(k)
        ]
        proposal, metrics, reason = solve(s["data"], events, edited, params)
        body = dict(
            params=params,
            metrics=metrics,
            error=reason,
            events=all_events,
            rules=RULES["version"],
        )
        status = "Sem solução" if proposal is None else "Em revisão"
        if proposal is not None:
            report = validate(proposal, all_events)
            body.update(
                proposal=proposal, report=report, comparison=compare(base, proposal)
            )
            if not all(r["ok"] for r in report):
                status = "Bloqueada"
    except Exception:
        log.exception("Falha na execução %s", rid)
        body = dict(
            params=params,
            error="Falha durante o cálculo. A escala publicada está disponível.",
        )
        status = "Falha"
    with db() as con:
        con.execute(
            "UPDATE runs SET status=%s,body=%s WHERE id=%s", (status, Jsonb(body), rid)
        )
        audit(
            con,
            who,
            "Cálculo concluído",
            status,
            {
                "execução": rid,
                "parâmetros": params,
                "motor": body.get("metrics", {}),
                "eventos": [e["event_id"] for e in events],
            },
        )


@app.post("/api/runs")
def new_run(b: Params, tasks: BackgroundTasks, u=Depends(manager)):
    with db() as con:
        s = state(con, True)
        base = published(con, s["version"])
        events = pending(con)
        all_events = [
            row["body"]
            for row in con.execute(
                "SELECT body FROM events WHERE NOT discarded ORDER BY id"
            )
        ]
        params = b.model_dump()
        fingerprint = hashlib.sha256(
            json.dumps(
                [s["revision"], params, RULES["version"]], sort_keys=True
            ).encode()
        ).hexdigest()
        old = con.execute(
            "SELECT id,status FROM runs WHERE fingerprint=%s AND status IN ('Em revisão','Processando','Bloqueada') ORDER BY id DESC LIMIT 1",
            (fingerprint,),
        ).fetchone()
        if old:
            return dict(id=old["id"], reused=True)
        rid = con.execute(
            "INSERT INTO runs(actor,revision,base,status,fingerprint,body) VALUES(%s,%s,%s,'Processando',%s,%s) RETURNING id",
            (
                u["email"],
                s["revision"],
                s["version"],
                fingerprint,
                Jsonb({"params": params}),
            ),
        ).fetchone()["id"]
        audit(
            con,
            u["email"],
            "Recálculo solicitado",
            "Cenário isolado da publicação.",
            {"execução": rid, "parâmetros": params},
        )
    tasks.add_task(run_one, rid, s, base, events, all_events, params, u["email"])
    return {"id": rid, "reused": False}


@app.get("/api/runs")
def runs(u=Depends(manager)):
    with db() as con:
        return list(
            con.execute(
                "SELECT id,base,created,status FROM runs ORDER BY id DESC LIMIT 100"
            )
        )


def selected(con, rid, lock=False):
    r = con.execute(
        "SELECT * FROM runs WHERE id=%s" + (" FOR UPDATE" if lock else ""), (rid,)
    ).fetchone()
    if not r:
        reject("Execução inexistente.", 404)
    return r


@app.get("/api/runs/{rid}")
def detail(rid: int, u=Depends(manager)):
    with db() as con:
        r = selected(con, rid)
        b = r.pop("body")
        b.pop("proposal", None)
        r["stale"] = r["revision"] != state(con)["revision"]
        return r | b


class Decision(BaseModel):
    action: Literal["publish", "reject", "adjust"]
    reason: str = Field(min_length=3, max_length=500)
    confirmed: bool = False
    flight: str = ""
    crew: list[str] = Field(default_factory=list, max_length=16)
    edit_number: int = 0


@app.post("/api/runs/{rid}/decision")
def decide(rid: int, b: Decision, u=Depends(manager)):
    with db() as con:
        s = state(con, True)
        r = selected(con, rid, True)
        if r["status"] not in ("Em revisão", "Bloqueada"):
            reject("Esta execução não está aberta para revisão.", 409)
        body = r["body"]
        if b.edit_number != body.get("edit_number", 0):
            reject("A proposta recebeu outro ajuste. Abra-a novamente.", 409)
        if b.action == "reject":
            outcome = "Rejeitada"
        else:
            fresh(s, r["revision"])
            candidate = body["proposal"]
            if b.action == "adjust":
                try:
                    row = catalog.parse(
                        "rosters", {"id": b.flight, "crew": b.crew}, candidate
                    )
                except ValueError as e:
                    reject(str(e))
                catalog.apply("rosters", row, candidate)
                body["edit_number"] = b.edit_number + 1
            report = validate(candidate, body["events"])
            body["report"] = report
            body["comparison"] = compare(published(con, r["base"]), candidate)
            valid = all(x["ok"] for x in report)
            if b.action == "publish":
                if not b.confirmed or not valid:
                    reject(
                        "A publicação exige confirmação explícita e aprovação de todas as regras.",
                        409,
                    )
                v = con.execute(
                    "INSERT INTO versions(actor,data) VALUES(%s,%s) RETURNING id",
                    (u["email"], Jsonb(candidate)),
                ).fetchone()["id"]
                con.execute(
                    "UPDATE workspace SET version=%s,data=%s,revision=revision+1",
                    (v, Jsonb(candidate)),
                )
                con.execute(
                    "UPDATE events SET version=%s WHERE version IS NULL AND NOT discarded",
                    (v,),
                )
                outcome = "Publicada"
            else:
                outcome = "Em revisão" if valid else "Bloqueada"
        con.execute(
            "UPDATE runs SET status=%s,body=%s,fingerprint=CASE WHEN %s THEN '' ELSE fingerprint END WHERE id=%s",
            (outcome, Jsonb(body), b.action == "adjust", rid),
        )
        audit(
            con,
            u["email"],
            {
                "publish": "Publicação confirmada",
                "reject": "Proposta rejeitada",
                "adjust": "Ajuste manual",
            }[b.action],
            b.reason,
            {
                "execução": rid,
                "resultado": outcome,
                "parâmetros": body.get("params"),
                "voo": b.flight,
                "alternativas": "Manter a escala anterior ou recalcular com outros parâmetros.",
                "eventos": [e.get("target") for e in body["events"]],
            },
        )
        return {"status": outcome}


@app.get("/api/rules")
def rules(u=Depends(manager)):
    return RULES


@app.get("/api/audit")
def trail(page: int = Query(1, ge=1), u=Depends(manager)):
    with db() as con:
        return dict(
            items=list(
                con.execute(
                    "SELECT * FROM auditlog ORDER BY id DESC LIMIT 15 OFFSET %s",
                    ((page - 1) * 15,),
                )
            ),
            total=con.execute("SELECT count(*) AS n FROM auditlog").fetchone()["n"],
        )


from .exports import export_file


@app.get("/api/export/{kind}/{fmt}")
def export(
    kind: Literal["scale", "audit", "report"],
    fmt: Literal["csv", "pdf"],
    rid: int = 0,
    version: int = 0,
    u=Depends(manager),
):
    with db() as con:
        if kind == "scale":
            ver = version or state(con)["version"]
            row = con.execute(
                "SELECT data FROM versions WHERE id=%s", (ver,)
            ).fetchone()
            if not row:
                reject("Versão inexistente.", 404)
            rows = [
                [
                    "Voo",
                    "Origem",
                    "Destino",
                    "Partida (MAO)",
                    "Chegada (MAO)",
                    "Tripulação",
                    "Situação",
                ]
            ] + [
                [
                    f["id"],
                    f["origin"],
                    f["dest"],
                    stamp(f["dep"]),
                    stamp(f["arr"]),
                    ", ".join(f["crew"]),
                    "Cancelado" if f["cancelled"] else "Programado",
                ]
                for f in sorted(row["data"]["flights"].values(), key=lambda f: f["dep"])
            ]
            title = f"Escala publicada · versão {ver}"
        elif kind == "audit":
            rows = [
                [
                    "Data (UTC)",
                    "Usuário",
                    "Evento",
                    "Versão das regras",
                    "Decisão",
                    "Detalhes",
                ]
            ] + [
                [
                    str(r["created"]),
                    r["actor"],
                    r["event"],
                    r["rules"],
                    r["decision"],
                    json.dumps(r["details"], ensure_ascii=False),
                ]
                for r in con.execute("SELECT * FROM auditlog ORDER BY id")
            ]
            title = "Trilha de auditoria"
        else:
            report = selected(con, rid)["body"].get("report")
            if not report:
                reject("Execução sem relatório disponível.")
            rows = [["Regra", "Resultado", "Verificações", "Apuração"]] + [
                [
                    r["name"],
                    "Conforme" if r["ok"] else "Violação",
                    str(r["checks"]),
                    " | ".join(r["details"]) or r["sample"],
                ]
                for r in report
            ]
            title = f"Conformidade · execução {rid}"
        return export_file(title, kind, fmt, rows)


dist = Path(__file__).resolve().parents[1] / "web" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="web")
