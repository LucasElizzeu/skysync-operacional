"""Usa esquema exclusivo e temporário no PostgreSQL indicado por TEST_DATABASE_URL."""

import os
import uuid

import psycopg
import pytest
from backend.app import app
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo


@pytest.fixture()
def clients(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Defina TEST_DATABASE_URL para os testes de integração PostgreSQL.")
    schema = "skysync_test_" + uuid.uuid4().hex
    with psycopg.connect(url, autocommit=True) as con:
        con.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    monkeypatch.setenv(
        "DATABASE_URL", make_conninfo(url, options="-c search_path=" + schema)
    )
    try:
        with TestClient(app) as manager:
            # Existing accounts are migrated without guessing a matrícula.
            from backend.store import db, init
            with db() as con:
                con.execute("""INSERT INTO accounts(email,role,salt,digest)
                    SELECT 'tripulante@skysync.demo','Leitor',salt,digest FROM accounts WHERE role='Gestor'""")
            init()
            reader = TestClient(app)
            for c, role in [(manager, "Gestor"), (reader, "Tripulante")]:
                assert (
                    c.post(
                        "/api/login",
                        json=dict(
                            role=role,
                            email=role.lower() + "@skysync.demo",
                            password="SkySync@2026",
                        ),
                    ).status_code
                    == 200
                )
            yield manager, reader
            reader.close()
    finally:
        with psycopg.connect(url, autocommit=True) as con:
            con.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


def test_simulador_cpsat_jornada_real(clients):
    from backend.store import db
    from psycopg.types.json import Jsonb

    manager, reader = clients
    path = "/api/simulador"
    assert reader.get(path).status_code == 403
    assert manager.get(path).json()["days"] == []
    crew = [str(i) for i in range(100,106)]
    roles = ["Comandante","Copiloto"]+["Tripulante de Cabine"]*4
    day = "2026-09-21"
    def insert_person(con, cid, role, company):
        con.execute("""INSERT INTO crew_directory(id,first_name,last_name,role,base,status,company)
            VALUES (%s,'Pessoa',%s,%s,'MAO','Disponível',%s)""",(cid,cid,role,company))

    with db() as con:
        for cid, role in zip(crew,roles):
            insert_person(con,cid,role,"AZU")
        insert_person(con,"106","Comandante","TAM")
        insert_person(con,"107","Comandante","AZU")
        con.execute("INSERT INTO member_days VALUES ('107',%s,%s)",
                    (day,Jsonb({"source":"Gestor","kind":"Folga"})))
        con.execute("INSERT INTO vra_proposal_summary(id,summary) VALUES (1,%s)",
                    (Jsonb({"start":day,"end":"2026-09-27"}),))
        for fid,origin,dest,dep,arr in [(1,"MAO","BEL","08:00","09:00"),(2,"BEL","MAO","09:35","10:35")]:
            con.execute("""INSERT INTO vra_proposal_legs(id,day,company,number,origin,dest,dep,arr,crew,rotation_id)
                VALUES (%s,%s,'AZU',%s,%s,%s,%s,%s,%s,1)""",
                (fid,day,str(fid),origin,dest,day+" "+dep,day+" "+arr,crew))

    options = manager.get(path).json()
    assert options["days"] == [day] and set(options["people"]) == set(crew)
    base = dict(version=options["version"],flight_id=1)
    def scenario(kind, **fields):
        response = manager.post(path,json={**base,"kind":kind,**fields})
        assert response.status_code == 200, response.text
        assert response.json()["solver"] == "OPTIMAL"
        return response.json()["legs"]

    assert reader.post(path,json={**base,"kind":"Atraso"}).status_code == 403
    delayed = scenario("Atraso",delay=60)
    assert [l["before"]["dep"][11:16] for l in delayed] == ["08:00","09:35"]
    assert [l["after"]["dep"][11:16] for l in delayed] == ["09:00","10:30"]
    assert all(l["after"]["crew"] == crew for l in delayed)
    cancelled = scenario("Cancelamento")
    assert cancelled[0]["after"] is None and cancelled[0]["status"] == "Cancelado"
    assert cancelled[1]["status"] == "Sem equipe"
    kind = "Indisponibilidade de tripulante"
    assert all(l["status"] == "Sem equipe" for l in scenario(kind,member_id="100"))
    def replacement(use_test_reserve, expected):
        for leg in scenario(kind,member_id="100",test_reserve=use_test_reserve):
            assert set(leg["after"]["crew"]) == set(crew[1:]) | {expected}
    replacement(True,"reserva-teste")
    assert manager.post(path,json={**base,"kind":kind,"member_id":"106"}).status_code == 422
    assert manager.post(path,json={**base,"kind":"Atraso","version":"2025-01-01T00:00:00Z"}).status_code == 409
    with db() as con:
        assert con.execute("SELECT entry->>'kind' AS kind FROM member_days").fetchall() == [{"kind":"Folga"}]
        reserve = {"kind":"Reserva","source":"Gestor","report":day+"T06:00:00-03:00","end":day+"T12:30:00-03:00"}
        con.execute("UPDATE member_days SET entry=%s WHERE member_id='107'",(Jsonb(reserve),))
    replacement(False,"107")
    replacement(True,"107")
    with db() as con:
        assert con.execute("SELECT crew FROM vra_proposal_legs ORDER BY id").fetchall() == [{"crew":crew}]*2
        assert con.execute("SELECT entry FROM member_days").fetchall() == [{"entry":reserve}]
        assert not con.execute("SELECT 1 FROM member_changes").fetchone()
    assert manager.get(path).json() == options


def test_cadastro_disrupcao_e_publicacao_automaticos(clients):
    from backend.store import db
    from psycopg.types.json import Jsonb
    manager, member = clients
    flights, events = "/api/operacao/voos","/api/operacao/disrupcoes"
    assert member.get(flights).status_code == 403
    with db() as con:
        con.execute("INSERT INTO vra_proposal_summary(id,summary) VALUES (1,%s)",(Jsonb(dict(
            start="2026-09-21",end="2026-09-27",cancelled=0,source_sha256="teste")),))
        con.execute("""INSERT INTO vra_proposal_legs(id,day,company,number,origin,dest,dep,arr,crew) VALUES
            (1,'2026-09-21','AZU','101','MAO','BEL','2026-09-21 08:00','2026-09-21 09:00','{}'),
            (2,'2026-09-21','AZU','102','BEL','MAO','2026-09-21 09:40','2026-09-21 10:40','{}')""")
    options = manager.get(flights).json()
    assert len(options["flights"])==2 and not options["flights"][0]["crew"]
    roles = ["Comandante","Copiloto"]+["Tripulante de Cabine"]*4+["Comandante"]
    lines = ["ID | Nome | Sobrenome | Cargo | Base | Status | Companhia"]
    lines.extend(f"{i} | Pessoa | Silva | {role} | MAO | Disponível | AZU" for i,role in enumerate(roles,100))
    assert manager.post("/api/crew-directory/import",json={"content":"\n".join(lines),"confirm":True}).status_code==200
    def request(kind,**fields):
        opts = manager.get(flights).json()
        return dict(version=opts["version"],flight_id=1,kind=kind,request_id=str(uuid.uuid4()),**fields)
    absent = request("Indisponibilidade de tripulante",member_id="100")
    assert member.post(events,json=absent).status_code==403
    assert manager.post(events,json=absent|{"test_reserve":True}).status_code==422
    res = manager.post(events,json=absent)
    assert res.status_code==200,res.text
    result = res.json()
    assert result["published_days"]==2 and result["legs"][0]["after"]["crew"]==["101","102","103","104","105","106"]
    assert manager.post(events,json=absent).json()==result
    assert manager.post(events,json=absent|{"member_id":"101"}).status_code==409
    assert manager.post(events,json=absent|{"request_id":str(uuid.uuid4())}).status_code==409
    assert manager.post("/api/crew-directory",json=dict(first_name="Nova",last_name="Pessoa",
        role="Tripulante de Cabine",base="GRU",company="TAM",status="Reserva")).status_code==201
    opts=manager.get(flights).json()
    assert "100" not in opts["flights"][0]["crew"]
    delayed=manager.post(events,json=request("Atraso",delay=60)).json()
    assert delayed["published_days"]==6 and delayed["legs"][1]["after"]["dep"][11:16]=="10:30"
    cancelled=manager.post(events,json=request("Cancelamento"))
    assert cancelled.status_code==200,cancelled.text
    assert [l["status"] for l in cancelled.json()["legs"]]==["Cancelado","Sem equipe"]
    assert [f["id"] for f in manager.get(flights).json()["flights"]]==[2]
    with db() as con:
        assert not con.execute("SELECT 1 FROM member_days").fetchone()
        assert con.execute("SELECT count(*) AS n FROM vra_disruptions").fetchone()["n"]==3
        assert con.execute("SELECT count(*) AS n FROM member_changes").fetchone()["n"]==20


def test_historico_vra_e_cadastro_do_txt(clients):
    manager, reader = clients
    from backend.store import db
    from backend import vra

    info = reader.get("/api/vra/info").json()
    assert info["flights"] == 16291
    assert info["counts"] == {"REALIZADO": 15615, "CANCELADO": 676}
    assert info["start"] == "2026-09-21" and info["end"] == "2026-09-27" and len(info["days"]) == 7
    assert len(info["airports"]) == 97 and len({a["state"] for a in info["airports"]}) == 27
    assert info["active_airports"] == 89 and sum(r["count"] for r in info["routes"]) == 15615
    assert sum(a["movements"] for a in info["airports"]) == 2 * 15615
    assert next(a for a in info["airports"] if a["iata"] == "LAZ")["icao"] is None
    assert reader.get("/api/dashboard").status_code == 403
    assert manager.get("/api/dashboard").json()["vra"]["flights"] == 16291
    q = {"day": "2026-09-21", "airport": "FLN", "company": "GLO", "number": "1141", "status": "REALIZADO"}
    sample = manager.get("/api/vra/voos", params=q).json()
    actual = next(f for f in sample["items"] if f["id"] == 372)
    assert actual["dest"] == "GRU" and actual["actual_dep"] == "2026-09-21 11:43:00"
    assert manager.get("/api/vra/voos", params={"status": "CANCELADO"}).json()["total"] == 676
    assert manager.get("/api/vra/voos", params={"airport": "LAZ"}).json()["total"] == 0
    one = manager.get("/api/vra/voos").json()
    two = manager.get("/api/vra/voos?page=2").json()
    assert one["total"] == two["total"] == 16291 and len(one["items"]) == 20
    assert {r["id"] for r in one["items"]}.isdisjoint(r["id"] for r in two["items"])
    with db() as con:
        vra.install(con)
        assert con.execute("SELECT count(*) n FROM vra_flights").fetchone()["n"] == 16291
    assert manager.get("/api/list/flights").json()["total"] == 259
    reader.post("/api/logout")
    assert reader.get("/api/vra/voos").status_code == 401


def test_importacao_automatica_semanas_e_historico(clients, tmp_path):
    import csv
    import hashlib
    from datetime import date, timedelta
    from backend import vra_sync
    from backend.anac_week import HEADER, month_url
    from backend.store import db
    reader, _ = clients
    start = date(2026,9,28)
    today = date(2026,10,12)
    def release(month, days):
        path = tmp_path / f"{month}.csv"
        with path.open("w",encoding="utf8",newline="") as f:
            f.write("Atualizado em: 2026-11-01\n")
            writer = csv.writer(f,delimiter=";")
            writer.writerow(HEADER)
            for day in days:
                writer.writerow(["TST","051","0","N","SBEG","SBBR",f"{day} 08:00:00",f"{day} 08:02:00",
                                 f"{day} 11:00:00",f"{day} 11:05:00","REALIZADO",""])
        return path,month_url(month),hashlib.sha256(path.read_bytes()).hexdigest()
    sep, octo = date(2026,9,1),date(2026,10,1)
    files = {sep:release(sep,[start+timedelta(days=i) for i in range(3)])}
    def fetch(month,directory):
        # Um segundo processo não pode começar outra importação durante esta.
        vra_sync.sync_once(today,lambda *args:pytest.fail("Importadores concorrentes"))
        item = files.get(month)
        if item:
            from shutil import copyfile
            target = directory/item[0].name
            copyfile(item[0],target)
            return target,*item[1:]
    def check_again():
        with db() as con:
            con.execute("UPDATE vra_sync SET due=now()")
        vra_sync.sync_once(today,fetch)
    check_again()
    info = reader.get("/api/vra/info").json()
    assert info["weeks"] == ["2026-09-21"] and info["sync"]["status"]=="aguardando_anac"
    files[octo] = release(octo,[octo])
    check_again()
    assert reader.get("/api/vra/sync-status").json()["status"]=="falha"
    assert reader.get("/api/vra/info").json()["weeks"]==["2026-09-21"]
    files[octo] = release(octo,[octo+timedelta(days=i) for i in range(11)])
    check_again()
    info = reader.get("/api/vra/info").json()
    assert info["weeks"] == ["2026-10-05","2026-09-28","2026-09-21"]
    assert info["sync"]["status"]=="em_dia" and info["start"]==info["weeks"][0]
    crossed = reader.get("/api/vra/info?week=2026-09-28").json()
    assert len(crossed["sources"])==2 and crossed["flights"]==7 and len(crossed["days"])==7
    assert reader.get("/api/dashboard?week=2026-09-28").json()["vra"]["start"]==crossed["start"]
    hits = reader.get("/api/vra/voos?week=2026-09-28&airport=MAO&day=2026-10-01&company=TST").json()
    assert hits["total"]==1 and hits["items"][0]["number"]=="051" and "records" not in hits["items"][0]
    assert reader.get("/api/vra/voos").json()["total"]==7
    assert reader.get("/api/vra/voos?week=2026-09-21").json()["total"]==16291
    assert reader.get("/api/vra/info?week=2026-10-12").status_code==404
    assert reader.get("/api/vra/voos?week=2026-10-12").status_code==404
    check_again()
    with db() as con:
        assert con.execute("SELECT count(*) AS n FROM vra_week_days").fetchone()["n"]==14
        assert con.execute("SELECT count(*) AS n FROM vra_proposal_legs").fetchone()["n"]==0


def test_pre_cadastro_txt_transacional_e_privado(clients):
    manager, reader = clients
    path = "/api/crew-directory"
    header = "ID | Nome | Sobrenome | Cargo | Base | Status"
    one = "0001 | Maria | Araújo | Comandante | MAO | Disponível"
    two = "0002 | Luís | Ribeiro | Tripulante de Cabine | GRU | Reserva"
    content = "\n".join(["\ufeffBase de teste", header, "----+----", one, two, "", "RESUMO POR CARGO", "TOTAL: 2"])

    def load(text, confirm=True):
        return manager.post(path + "/import", json={"content": text, "confirm": confirm})

    assert reader.get(path).status_code == 403
    assert reader.post(path + "/import", json={"content": content, "confirm": True}).status_code == 403
    before = manager.get("/api/dashboard").json()["revision"]
    assert load(content, False).json() == {"total": 2, "new": 2, "existing": 0,
                                          "status": {"Disponível": 1, "Reserva": 1}}
    assert manager.get(path).json()["total"] == 0
    for invalid in (two.replace("GRU", "XXX"), one, two.replace("Reserva", "Sem status"), "registro inválido"):
        assert load("\n".join((header, one, invalid))).status_code == 422
        assert manager.get(path).json()["total"] == 0
    assert load(content).json()["new"] == 2
    assert load(content).json()["existing"] == 2
    assert load(header + "\n" + two.replace("0002", "0003") + "\n" + one.replace("Maria", "Joana")).status_code == 422
    assert manager.get(path).json()["total"] == 2
    result = manager.get(path, params={"q": "Araújo"}).json()["items"][0]
    assert result["id"] == "0001" and result["base"] == "MAO"
    assert manager.get("/api/dashboard").json()["revision"] == before


def test_cadastro_manual_recalculo_e_permissoes(clients, monkeypatch):
    from backend.store import db
    manager, reader = clients
    path = "/api/crew-directory"
    entry = dict(first_name="Iara",last_name="Pereira",base="mao",
                 role="Comandante",status="Disponível",company="AZU")
    recalc = "/api/vra-proposal/recalculate"
    for route, payload in [
        (path,entry), (path+"/import",dict(content="teste",confirm=True)), (recalc,{}),
        ("/api/catalog/crew",dict(revision=1,record={})),
        ("/api/import",dict(kind="crew",fmt="json",content="[]",confirm=True,revision=1)),
        ("/api/runs",{}), ("/api/runs/1/decision",dict(action="publish",reason="Conferida",confirmed=True)),
    ]:
        assert reader.post(route,json=payload).status_code == 403
    assert manager.post(path,json=entry|{"role":"Inválido"}).status_code == 422
    assert manager.post(path,json=entry|{"base":"XXX"}).status_code == 422
    assert manager.post(path,json=entry|{"id":"00019"}).status_code == 422
    request = entry|{"registration_key":str(uuid.uuid4())}
    created = manager.post(path,json=request)
    assert created.status_code == 201
    cid = created.json()["id"]
    assert len(cid) == 8 and cid.isascii() and cid.isdigit() and cid[0] != "0"
    assert manager.post(path,json=request).json()["id"] == cid
    assert manager.post(path,json=request|{"last_name":"Outra"}).status_code == 409
    row = manager.get(path,params={"q":cid}).json()["items"][0]
    assert row == entry|{"id":cid,"base":"MAO"}
    first = manager.post(recalc).json()
    assert first["participants"] == 1 and first["assigned"] == first["max_rotations"] == 0
    # The first candidate is already in the directory. The insert must retry.
    first_draw = int(cid) - 10_000_000
    other_draw = (first_draw + 1) % 90_000_000
    draws = iter([first_draw, other_draw])
    with monkeypatch.context() as patch:
        patch.setattr("backend.crew_directory.secrets.randbelow", lambda limit: next(draws))
        assert manager.post(path,json=entry).json()["id"] == str(10_000_000 + other_draw)
    second = manager.post(recalc).json()
    assert second["participants"] == 2 and second == manager.post(recalc).json()
    assert reader.get("/api/vra-proposal?scope=uncovered&airport=MAO").status_code == 403
    assert manager.get("/api/vra-proposal?scope=uncovered&airport=MAO").json()["total"] > 0
    with db() as con:
        assert con.execute("SELECT count(*) n FROM accounts").fetchone()["n"] == 2
        assert con.execute("SELECT count(*) n FROM vra_proposal_archive").fetchone()["n"] == 1


def test_migracao_de_proposta_preserva_primeira_distribuicao(clients):
    from backend.store import db
    from psycopg.types.json import Jsonb
    from backend.vra_proposal import prepare
    previous = dict(start="2026-09-21",end="2026-09-27",cancelled=0,source_sha256="teste",assigned=1)
    with db() as con:
        con.execute("INSERT INTO crew_directory VALUES ('0001','Ana','Silva','Comandante','MAO','Reserva')")
        con.execute("INSERT INTO vra_proposal_summary(id,summary) VALUES (1,%s)", (Jsonb(previous),))
        con.execute("""INSERT INTO vra_proposal_legs VALUES
                    (1,'2026-09-21','AAA','01','MAO','BEL',NULL,NULL,ARRAY['0001'])""")
        updated = prepare(con)
        assert updated == prepare(con) and updated["assigned"] == 0 and updated["performed"] == 1
        archive = con.execute("SELECT summary,assignments FROM vra_proposal_archive").fetchall()
        assert archive == [dict(summary=previous,assignments={"1":[["0001"],None]})]
        assert con.execute("SELECT number,origin,dest FROM vra_proposal_legs").fetchone() == {
            "number":"01","origin":"MAO","dest":"BEL"}


def test_privacidade_da_escala_proposta(clients):
    from backend.store import db
    manager, reader = clients
    path = "/api/vra-proposal"
    assert manager.get(path).json()["summary"] is None
    assert reader.get(path).status_code == 403
    with db() as con:
        con.execute("""INSERT INTO crew_directory VALUES ('0001','Ana','Silva','Comandante','MAO','Reserva')""")
        con.execute("""INSERT INTO vra_proposal_summary(id,summary) VALUES (1,'{"used":1}')""")
        con.execute("""INSERT INTO vra_proposal_legs VALUES
                    (1,'2026-09-21','AAA','01','MAO','BEL',NULL,NULL,ARRAY['0001']),
                    (2,'2026-09-21','AAA','02','BEL','MAO',NULL,NULL,ARRAY[]::text[])""")
    assert reader.get(path,params={"member":"0001"}).status_code == 403
    assert reader.get(path,params={"scope":"uncovered"}).status_code == 403
    assert reader.get("/api/minha-escala").json() == {"person":None}
    assert manager.get(path,params={"scope":"uncovered"}).json()["items"][0]["id"] == 2
    result = manager.get(path,params={"member":"0001","airport":"mao"}).json()
    assert result["total"] == 1 and result["items"][0]["crew"][0]["role"] == "Comandante"


def closure(m):
    rev = m.get("/api/dashboard").json()["revision"]
    body = dict(
        kind="Fechamento de aeroporto",
        target="MAO",
        start=360,
        end=630,
        reason="Neblina em Manaus.",
        revision=rev,
    )
    p = m.post("/api/events/preview", json=body)
    assert p.status_code == 200 and len(p.json()["affected"]) > 0
    assert any(
        x["scope"] == "Em conexão" and x["origin"] == "BEL" and x["dest"] == "SLZ"
        for x in p.json()["legs"]
    )
    assert m.post("/api/events", json=body).status_code == 200
    run = m.post("/api/runs", json={}).json()["id"]
    return run, m.get(f"/api/runs/{run}").json()


def test_self_registration_and_manager_invite(clients):
    from backend.store import db, init
    m, r = clients
    invite = m.get("/api/manager-invitation")
    assert invite.status_code == 200 and invite.headers["Cache-Control"] == "no-store"
    code = invite.json()["code"]
    assert len(code) >= 32 and r.get("/api/manager-invitation").status_code == 403
    with TestClient(app) as visitor:
        assert visitor.get("/api/manager-invitation").status_code == 401
        assert code not in visitor.get("/api/vra/info").text
        reader = dict(email="  Aluna@Example.org ", password="Senha-Pessoal-2026!", role="Tripulante")
        promotion = dict(reader, role="Gestor")
        for extra in ({}, {"manager_id": "inválido"}):
            assert visitor.post("/api/register", json=promotion | extra).status_code == 403
        assert visitor.get("/api/me").status_code == 401
        assert visitor.post("/api/register", json=reader | {"email": "invalido"}).status_code == 422
        invalid = visitor.post("/api/register", json=reader | {"password": "curta", "manager_id": code})
        assert invalid.status_code == 422 and code not in invalid.text and "curta" not in invalid.text
        assert visitor.post("/api/register",json=reader).status_code==403
        cid = add_member(m)
        reader["invitation"]=m.post(f"/api/crew-directory/{cid}/invitation",json={"email":"aluna@example.org"}).json()["code"]
        created = visitor.post("/api/register", json=reader)
        assert created.status_code == 201 and "httponly" in created.headers["set-cookie"].lower()
        assert created.json()["role"] == "Tripulante" and created.json()["email"] == "aluna@example.org"
        renewed = visitor.post("/api/session/extend")
        assert renewed.status_code == 200 and renewed.json()["expires_at"] > created.json()["expires_at"]
        assert visitor.get("/api/dashboard").status_code == 403
        assert visitor.get("/api/minha-escala").json()["person"]["id"]==cid
        assert visitor.get("/api/manager-invitation").status_code == 403
        assert visitor.post("/api/register", json=promotion | {"manager_id": code}).status_code == 409
        assert visitor.get("/api/me").json()["role"] == "Tripulante"
        visitor.post("/api/logout")
        assert visitor.post("/api/session/extend").status_code == 401
        assert visitor.post("/api/login", json=reader).status_code == 200
        visitor.post("/api/logout")
        invited = dict(promotion, email="Equipe@Example.org", manager_id=code)
        created = visitor.post("/api/register", json=invited)
        assert created.status_code == 201 and created.json()["role"] == "Gestor"
        assert visitor.get("/api/manager-invitation").json()["code"] == code
        init()
        assert m.get("/api/manager-invitation").json()["code"] == code
        assert visitor.get("/api/audit").status_code == 200
        visitor.post("/api/logout")
        assert visitor.post("/api/login", json=promotion | {"email":invited["email"]}).status_code == 200
        with db() as con:
            assert con.execute("SELECT count(*) n FROM accounts").fetchone()["n"] == 4
            assert con.execute("SELECT count(*) n FROM auditlog WHERE event='Conta criada'").fetchone()["n"] == 2
            assert code not in str(con.execute("SELECT * FROM auditlog").fetchall())


def test_permissions_and_publication(clients):
    m, r = clients
    assert (
        r.post(
            "/api/login",
            json=dict(
                email="tripulante@skysync.demo", password="SkySync@2026", role="Gestor"
            ),
        ).status_code
        == 403
    )
    for url in [
        "runs",
        "list/crew",
        "list/flights?draft=true",
        "audit",
        "rules",
        "export/audit/csv",
    ]:
        assert r.get("/api/" + url).status_code == 403
    assert r.post("/api/runs", json={}).status_code == 403
    assert r.get("/api/list/flights?q=SS1000").status_code == 403
    assert r.get("/api/versions").status_code == 403
    run, p = closure(m)
    assert p["status"] == "Em revisão" and all(x["ok"] for x in p["report"])
    assert m.post("/api/runs", json={}).json() == {"id": run, "reused": True}
    original = m.get("/api/versions").json()[0]["id"]
    route = f"/api/runs/{run}/decision"
    flight = p["comparison"]["changes"][0]["after"]
    prior = flight["crew"]
    data = dict(
        action="adjust",
        reason="Revisão de composição.",
        flight=flight["id"],
        crew=[],
        edit_number=0,
    )
    assert m.post(route, json=data).json()["status"] == "Bloqueada"
    decision = dict(
        action="publish",
        confirmed=True,
        reason="Alternativas revisadas.",
        edit_number=1,
    )
    assert m.post(route, json=decision).status_code == 409
    assert m.get("/api/versions").json()[0]["id"] == original
    assert (
        m.post(route, json=data | dict(crew=prior, edit_number=1)).json()["status"]
        == "Em revisão"
    )
    assert (
        m.post(route, json=decision | dict(edit_number=2, confirmed=False)).status_code
        == 409
    )
    assert (
        m.post(route, json=decision | dict(edit_number=2)).json()["status"]
        == "Publicada"
    )
    assert m.post(route, json=decision | dict(edit_number=2)).status_code == 409
    versions = m.get("/api/versions").json()
    assert len(versions) == 2
    assert (
        m.get("/api/list/flights?q=" + flight["id"]).json()["items"][0]["dep"]
        == flight["dep"]
    )
    for kind in ["scale", "audit", "report"]:
        for fmt in ["pdf", "csv"]:
            result = m.get(f"/api/export/{kind}/{fmt}?rid={run}")
            assert result.status_code == 200
            assert result.content.startswith(
                b"%PDF" if fmt == "pdf" else bytes.fromhex("efbbbf")
            )


def test_import_timeout_and_stale_review(clients):
    m, r = clients
    run, p = closure(m)
    assert p["status"] == "Em revisão"
    rev = m.get("/api/dashboard").json()["revision"]
    b = dict(
        kind="rosters",
        fmt="json",
        content='[{"id":"SS1000","crew":["inexistente"]}]',
        revision=rev,
    )
    assert m.post("/api/import", json=b).json()["errors"]
    assert m.post("/api/import", json=b | {"confirm": True}).status_code == 422
    assert m.get("/api/dashboard").json()["revision"] == rev
    b["content"] = '[{"id":"SS1000","crew":["TR001","TR002","TR003","TR004"]}]'
    assert m.post("/api/import", json=b | {"confirm": True}).status_code == 200
    assert (
        m.post(
            f"/api/runs/{run}/decision",
            json=dict(action="publish", confirmed=True, reason="Revisada"),
        ).status_code
        == 409
    )
    timed = m.post("/api/runs", json={"seconds": 0.00001}).json()["id"]
    timed = m.get(f"/api/runs/{timed}").json()
    assert timed["status"] == "Sem solução" and timed["error"]
    assert len(m.get("/api/versions").json()) == 1


def test_rollback_if_audit_fails(clients, monkeypatch):
    import importlib

    module = importlib.import_module("backend.app")
    m, r = clients
    rid, proposal = closure(m)
    assert proposal["status"] == "Em revisão"
    before = m.get("/api/versions").json()
    original = module.audit

    def fail_on_publish(con, actor, event, *args, **kwargs):
        if event == "Publicação confirmada":
            raise RuntimeError("Falha controlada no teste de atomicidade.")
        return original(con, actor, event, *args, **kwargs)

    monkeypatch.setattr(module, "audit", fail_on_publish)
    with pytest.raises(RuntimeError):
        m.post(
            f"/api/runs/{rid}/decision",
            json=dict(
                action="publish", confirmed=True, reason="Conferência da transação."
            ),
        )
    assert m.get("/api/versions").json() == before
    assert m.get("/api/dashboard").json()["events"] == 1
    assert m.get(f"/api/runs/{rid}").json()["status"] == "Em revisão"


def test_commercial_filters_and_viewer(clients):
    c, _ = clients
    summary = c.get("/api/coverage-info").json()
    assert summary["total"] > summary["fixed_wing"] > 14
    all_rows = c.get("/api/coverage").json()
    assert all_rows["total"] == summary["total"] and len(all_rows["items"]) == 12
    simulated = c.get(
        "/api/coverage", params={"service": "scheduled", "size": 100}
    ).json()
    assert simulated["total"] == 14
    for service in ("charter", "cargo", "taxi", "nonregular", "cargo_only"):
        data = c.get("/api/coverage", params={"service": service}).json()
        assert data["total"] == summary["tag_counts"][service]
        assert all(service in row["tags"] for row in data["items"])
    nordeste = c.get(
        "/api/coverage",
        params={"region": "Nordeste", "uf": "MA", "facility": "Asa fixa"},
    ).json()
    assert nordeste["total"] > 0
    assert all(
        r["state"] == "MA" and r["facility"] == "Asa fixa" for r in nordeste["items"]
    )
    map_data = c.get("/api/coverage", params={"map_only": True}).json()
    assert (
        map_data["total"]
        == len(map_data["points"]) + map_data["unmapped"]
        == summary["total"]
    )
    assert (
        c.get("/api/coverage", params={"q": "SBEG"}).json()["items"][0]["iata"] == "MAO"
    )


def add_member(m):
    created = m.post("/api/crew-directory",json=dict(first_name="Ana",last_name="Teste",
        base="MAO",status="Disponível",role="Comandante",company="GLO"))
    assert created.status_code==201
    return created.json()["id"]


def test_personal_publication_and_activation(clients):
    m, old = clients
    first = add_member(m)
    second = add_member(m)
    def invitation(cid,email):
        return m.post(f"/api/crew-directory/{cid}/invitation",json={"email":email}).json()["code"]
    a="tripulante@skysync.demo"
    expired=invitation(first,a)
    code=invitation(first,a)
    assert old.post("/api/minha-escala/ativar",json={"invitation":expired}).status_code==403
    assert old.post("/api/minha-escala/ativar",json={"invitation":code}).status_code==200
    assert old.post("/api/minha-escala/ativar",json={"invitation":code}).status_code==403
    with TestClient(app) as other:
        email="segundo@example.org"
        args=dict(role="Tripulante",email=email,password="Senha-local-teste",invitation=invitation(second,email))
        assert other.post("/api/register",json=args|{"email":"outro@example.org"}).status_code==403
        assert other.post("/api/register",json=args).status_code==201
        reserve=dict(day="2027-02-01",kind="Reserva",start="06:20",end="12:00",previous=None)
        path=f"/api/crew-directory/{first}/period"
        assert m.post(path,json=reserve).json()["changed"]
        prior=m.get(path+"?day=2027-02-01").json()["entry"]
        assert m.post(path,json=reserve|{"start":"07:00","previous":prior}).json()["changed"]
        assert m.post(path,json=reserve|{"previous":prior}).status_code==409
        mine=old.get("/api/minha-escala").json()
        assert mine["changes"][0]["previous"]["report"][11:16]=="06:20"
        assert mine["changes"][0]["current"]["report"][11:16]=="07:00"
        assert other.get("/api/minha-escala").json()["days"]==[]
        change=mine["changes"][0]["id"]
        assert other.post(f"/api/minha-escala/mudancas/{change}/ler").status_code==404
        assert old.post(f"/api/minha-escala/mudancas/{change}/ler").status_code==200
        assert old.get("/api/minha-escala").json()["changes"][0]["seen"]
        assert not other.get("/api/minha-escala").json()["changes"]


def test_published_rotation_crossing_midnight(clients):
    from backend.store import db
    from psycopg.types.json import Jsonb
    m, member = clients
    cid = add_member(m)
    code=m.post(f"/api/crew-directory/{cid}/invitation",json={"email":"tripulante@skysync.demo"}).json()["code"]
    assert member.post("/api/minha-escala/ativar",json={"invitation":code}).status_code==200
    summary=dict(start="2026-09-21",end="2026-09-27",crew_sha256="d"*64)
    with db() as con:
        con.execute("DELETE FROM vra_proposal_legs")
        con.execute("UPDATE vra_proposal_summary SET summary=%s WHERE id=1",(Jsonb(summary),))
        con.execute("""INSERT INTO vra_proposal_legs VALUES
           (1,'2026-09-22','GLO','1','MAO','BEL','2026-09-22 23:30','2026-09-23 00:40',%s,1),
           (2,'2026-09-23','GLO','2','BEL','MAO','2026-09-23 01:30','2026-09-23 02:40',%s,1)""",([cid],[cid]))
    body={"crew_sha256":"d"*64}
    assert member.get("/api/minha-escala").json()["days"]==[]
    with db() as con:
        con.execute("UPDATE vra_proposal_legs SET company='TAM' WHERE id=2")
    assert m.post("/api/vra-proposal/publish",json=body).status_code==409
    assert member.get("/api/minha-escala").json()["changes"]==[]
    with db() as con:
        con.execute("UPDATE vra_proposal_legs SET company='GLO' WHERE id=2")
    assert m.post("/api/vra-proposal/publish",json=body).json()=={"changed":1}
    assert m.post("/api/vra-proposal/publish",json=body).json()=={"changed":0}
    days=member.get("/api/minha-escala").json()["days"]
    assert len(days)==1 and days[0]["day"]=="2026-09-22"
    entry=days[0]["entry"]
    assert [leg["flight"] for leg in entry["legs"]]==["GLO1","GLO2"]
    assert entry["report"].endswith("22:00:00-04:00")
    assert m.post(f"/api/crew-directory/{cid}/period",json=dict(day=days[0]["day"],kind="Jornada",start="21:50",previous=entry)).json()["changed"]
    assert m.post("/api/vra-proposal/publish",json=body).json()=={"changed":0}
    assert member.get("/api/minha-escala").json()["changes"][0]["current"]["report"].endswith("21:50:00-04:00")


def test_confirmed_future_flight_and_removal(clients):
    m, member = clients
    cid = add_member(m)
    code=m.post(f"/api/crew-directory/{cid}/invitation",json={"email":"tripulante@skysync.demo"}).json()["code"]
    member.post("/api/minha-escala/ativar",json={"invitation":code})
    path=f"/api/crew-directory/{cid}/period"
    body=dict(day="2027-03-06",kind="Jornada",start="06:00",legs=[dict(
        flight="GLO1234",origin="MAO",dest="BEL",dep="2027-03-06T07:00",arr="2027-03-06T10:00")])
    wrong=dict(flight="TAM321",origin="BEL",dest="MAO",dep="2027-03-06T11:00",arr="2027-03-06T12:30")
    assert m.post(path,json=body|{"legs":[*body["legs"],wrong]}).status_code==422
    assert member.get("/api/minha-escala").json()["days"]==[]
    assert m.post(path,json=body).json()["changed"]
    entry=member.get("/api/minha-escala").json()["days"][0]["entry"]
    assert entry["legs"][0]["dep"].endswith("-04:00") and entry["legs"][0]["arr"].endswith("-03:00")
    assert m.post(path,json=dict(day=body["day"],kind="Retirar",previous=entry)).json()["changed"]
    mine=member.get("/api/minha-escala").json()
    assert mine["days"]==[] and mine["changes"][0]["previous"]==entry and mine["changes"][0]["current"] is None


def test_vinculo_de_cadastro_legado_e_retirada_auditavel(clients):
    from backend.store import db
    from psycopg.types.json import Jsonb
    manager,member=clients
    path="/api/crew-directory"
    header="ID | Nome | Sobrenome | Cargo | Base | Status"
    # Base cadastrada sem partidas no recorte: mantém o fluxo de vínculo explícito.
    person="700 | Ana | Lima | Comandante | LAZ | Disponível"
    def upload(txt):
        return manager.post(path+"/import",json={"content":txt,"confirm":True})
    assert upload(header+"\n"+person).json()["new"]==1
    info=manager.get(path).json()
    assert info["items"][0]["company"] is None and "TAM" in info["companies"]
    link=path+"/700/company"
    assert member.post(link,json={"company":"AZU"}).status_code==403
    assert manager.post(link,json={"company":"XXX"}).status_code==422
    day=path+"/700/period"
    body=dict(day="2027-03-06",kind="Jornada",start="06:00",legs=[dict(
        flight="GLO1234",origin="MAO",dest="BEL",dep="2027-03-06T07:00",arr="2027-03-06T10:00")])
    assert manager.post(day,json=body).status_code==409
    with db() as con:
        for code,date in (("GLO","2027-03-06"),("AZU","2027-03-07")):
            entry=dict(kind="Jornada",legs=[dict(flight=code+"123")],source="VRA")
            con.execute("INSERT INTO member_days VALUES ('700',%s,%s)",(date,Jsonb(entry)))
    assert manager.post(link,json={"company":"AZU"}).json()==dict(company="AZU",withdrawn=1)
    assert manager.post(link,json={"company":"AZU"}).json()["withdrawn"]==0
    assert manager.post(link,json={"company":"GLO"}).status_code==409
    assert upload(header+"\n"+person).json()["existing"]==1
    with db() as con:
        assert con.execute("SELECT entry FROM member_days").fetchone()["entry"]["legs"][0]["flight"]=="AZU123"
        change=con.execute("SELECT previous,current FROM member_changes").fetchone()
        assert change["previous"]["legs"][0]["flight"]=="GLO123" and change["current"] is None
    assert upload(header+" | Companhia\n"+person.replace("700","701")+" | TAM").json()["new"]==1
    assert upload(header+" | Companhia\n"+person.replace("700","702")+" | XXX").status_code==422
