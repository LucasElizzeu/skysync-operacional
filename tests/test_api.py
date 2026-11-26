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
            reader = TestClient(app)
            for c, role in [(manager, "Gestor"), (reader, "Leitor")]:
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
    assert reader.get("/api/dashboard").json()["vra"]["flights"] == 16291
    q = {"day": "2026-09-21", "airport": "FLN", "company": "GLO", "number": "1141", "status": "REALIZADO"}
    sample = reader.get("/api/vra/voos", params=q).json()
    actual = next(f for f in sample["items"] if f["id"] == 372)
    assert actual["dest"] == "GRU" and actual["actual_dep"] == "2026-09-21 11:43:00"
    assert reader.get("/api/vra/voos", params={"status": "CANCELADO"}).json()["total"] == 676
    assert reader.get("/api/vra/voos", params={"airport": "LAZ"}).json()["total"] == 0
    one = reader.get("/api/vra/voos").json()
    two = reader.get("/api/vra/voos?page=2").json()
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
    _, reader = clients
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


def test_cadastro_manual_recalculo_e_permissoes(clients):
    from backend.store import db
    manager, reader = clients
    path = "/api/crew-directory"
    entry = dict(id="00019",first_name="Iara",last_name="Pereira",base="mao",
                 role="Comandante",status="Disponível")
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
    assert manager.post(path,json=entry).status_code == 201
    assert manager.post(path,json=entry|{"last_name":"Outra"}).status_code == 409
    row = manager.get(path,params={"q":"00019"}).json()["items"][0]
    assert row == entry|{"base":"MAO"}
    first = manager.post(recalc).json()
    assert first["participants"] == 1 and first["assigned"] == first["max_rotations"] == 0
    assert manager.post(path,json=entry|{"id":"00020"}).status_code == 201
    second = manager.post(recalc).json()
    assert second["participants"] == 2 and second == manager.post(recalc).json()
    assert reader.get("/api/vra-proposal?scope=uncovered&airport=MAO").json()["total"] > 0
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
    assert reader.get(path).json()["summary"] is None
    with db() as con:
        con.execute("""INSERT INTO crew_directory VALUES ('0001','Ana','Silva','Comandante','MAO','Reserva')""")
        con.execute("""INSERT INTO vra_proposal_summary(id,summary) VALUES (1,'{"used":1}')""")
        con.execute("""INSERT INTO vra_proposal_legs VALUES
                    (1,'2026-09-21','AAA','01','MAO','BEL',NULL,NULL,ARRAY['0001']),
                    (2,'2026-09-21','AAA','02','BEL','MAO',NULL,NULL,ARRAY[]::text[])""")
    assert reader.get(path,params={"member":"0001"}).status_code == 403
    covered = reader.get(path).json()
    assert covered["total"] == 1 and covered["items"][0]["seats"] == 1
    assert "crew" not in covered["items"][0] and "0001" not in str(covered)
    assert reader.get(path,params={"scope":"uncovered"}).json()["items"][0]["id"] == 2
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
        reader = dict(email="  Aluna@Example.org ", password="Senha-Pessoal-2026!", role="Leitor")
        promotion = dict(reader, role="Gestor")
        for extra in ({}, {"manager_id": "inválido"}):
            assert visitor.post("/api/register", json=promotion | extra).status_code == 403
        assert visitor.get("/api/me").status_code == 401
        assert visitor.post("/api/register", json=reader | {"email": "invalido"}).status_code == 422
        invalid = visitor.post("/api/register", json=reader | {"password": "curta", "manager_id": code})
        assert invalid.status_code == 422 and code not in invalid.text and "curta" not in invalid.text
        created = visitor.post("/api/register", json=reader)
        assert created.status_code == 201 and "httponly" in created.headers["set-cookie"].lower()
        assert created.json()["role"] == "Leitor" and created.json()["email"] == "aluna@example.org"
        renewed = visitor.post("/api/session/extend")
        assert renewed.status_code == 200 and renewed.json()["expires_at"] > created.json()["expires_at"]
        assert visitor.get("/api/dashboard").status_code == 200
        assert visitor.get("/api/manager-invitation").status_code == 403
        assert visitor.post("/api/register", json=promotion | {"manager_id": code}).status_code == 409
        assert visitor.get("/api/me").json()["role"] == "Leitor"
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
                email="leitor@skysync.demo", password="SkySync@2026", role="Gestor"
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
    assert r.get("/api/list/flights?q=SS1000").json()["total"] == 1
    safe = r.get("/api/list/flights").json()["items"][0]
    assert "crew" not in safe and "rotation" not in safe
    run, p = closure(m)
    assert p["status"] == "Em revisão" and all(x["ok"] for x in p["report"])
    assert m.post("/api/runs", json={}).json() == {"id": run, "reused": True}
    original = r.get("/api/versions").json()[0]["id"]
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
    assert r.get("/api/versions").json()[0]["id"] == original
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
    versions = r.get("/api/versions").json()
    assert len(versions) == 2
    assert (
        r.get("/api/list/flights?q=" + flight["id"]).json()["items"][0]["dep"]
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
    assert len(r.get("/api/versions").json()) == 1


def test_rollback_if_audit_fails(clients, monkeypatch):
    import importlib

    module = importlib.import_module("backend.app")
    m, r = clients
    rid, proposal = closure(m)
    assert proposal["status"] == "Em revisão"
    before = r.get("/api/versions").json()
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
    assert r.get("/api/versions").json() == before
    assert m.get("/api/dashboard").json()["events"] == 1
    assert m.get(f"/api/runs/{rid}").json()["status"] == "Em revisão"


def test_commercial_filters_and_viewer(clients):
    _, c = clients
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
