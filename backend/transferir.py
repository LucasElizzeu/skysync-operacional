"""Transição única entre dois PostgreSQL. Valores das conexões vêm do ambiente."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict


def rows(con, query, args=None):
    return con.execute(query, args).fetchall()


def objects(con, kind):
    return [r[0] for r in rows(con, """
        SELECT relname FROM pg_class JOIN pg_namespace ns ON ns.oid=relnamespace
        WHERE nspname='public' AND relkind=%s ORDER BY relname COLLATE "C"
    """, (kind,))]


def fingerprint(con):
    con.execute("SET LOCAL timezone='UTC'")
    con.execute("SET LOCAL datestyle='ISO, YMD'")
    result = {"tables": {}, "sequences": {}}
    for name in objects(con, "r"):
        digest = hashlib.sha256()
        count = 0
        query = sql.SQL('SELECT rowvalue FROM (SELECT to_jsonb(t)::text AS rowvalue FROM {} t) v ORDER BY rowvalue COLLATE "C"').format(sql.Identifier("public", name))
        with con.cursor(name="check_contents") as cur:
            cur.execute(query)
            for (row,) in cur:
                encoded = row.encode("utf-8")
                digest.update(len(encoded).to_bytes(8, "big"))
                digest.update(encoded)
                count += 1
        result["tables"][name] = (count, digest.hexdigest())
    for name in objects(con, "S"):
        query = sql.SQL("SELECT last_value,is_called FROM {}").format(sql.Identifier("public", name))
        result["sequences"][name] = rows(con, query)[0]
    for key, query in {
        "columns": """SELECT table_name,column_name,ordinal_position,udt_name,is_nullable,column_default
                      FROM information_schema.columns WHERE table_schema='public' AND table_name IN
                      (SELECT relname FROM pg_class WHERE relnamespace='public'::regnamespace AND relkind='r')""",
        "constraints": """SELECT cl.relname,c.conname,pg_get_constraintdef(c.oid)
                          FROM pg_constraint c JOIN pg_class cl ON c.conrelid=cl.oid
                          WHERE cl.relnamespace='public'::regnamespace""",
        "indexes": "SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public'",
        "triggers": """SELECT cl.relname,pg_get_triggerdef(t.oid),t.tgenabled FROM pg_trigger t
                       JOIN pg_class cl ON t.tgrelid=cl.oid WHERE NOT t.tgisinternal
                       AND cl.relnamespace='public'::regnamespace""",
        "functions": """SELECT pg_get_functiondef(p.oid) FROM pg_proc p
                         WHERE p.pronamespace='public'::regnamespace AND p.prokind IN ('f','p')
                         AND NOT EXISTS(SELECT 1 FROM pg_depend d WHERE d.classid='pg_proc'::regclass
                              AND d.objid=p.oid AND d.deptype='e')""",
    }.items():
        result[key] = sorted(rows(con, query))
    return result


def command(name, dsn, args, capture=False, dbname=False):
    config = conninfo_to_dict(dsn)
    env = dict(os.environ, LD_LIBRARY_PATH="/pgtools/lib", PGCONNECT_TIMEOUT="12",
               PGAPPNAME="SkySync migration")
    env.update({"PG"+key.upper().replace("_",""): value for key,value in config.items()})
    argv = ["/pgtools/"+name, *args]
    if dbname:
        argv.extend(["--dbname", config["dbname"]])
    completed = subprocess.run(argv, env=env, stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                               stderr=subprocess.PIPE, timeout=180)
    if completed.returncode:
        error = completed.stderr.decode(errors="replace")
        error = error.replace(dsn,"[conexão]").replace(config.get("password") or dsn,"[senha]")
        raise RuntimeError(name+" "+error[:1200])
    return completed.stdout


def receipt(con):
    if not rows(con,"SELECT to_regclass('skysync_cutover.receipt')")[0][0]:
        return None
    return rows(con,"SELECT token,report FROM skysync_cutover.receipt")[0]


def save_receipt(con, token, report, backup=None):
    con.execute("CREATE SCHEMA skysync_cutover")
    con.execute("CREATE TABLE skysync_cutover.receipt(token uuid PRIMARY KEY, report jsonb NOT NULL, backup bytea)")
    con.execute("INSERT INTO skysync_cutover.receipt VALUES(%s,%s,%s)",(token,json.dumps(report),backup))


def transfer(source, destination):
    source_info, dest_info = map(conninfo_to_dict,(source,destination))
    if not dest_info["host"].endswith(".neon.tech") or "-pooler." in dest_info["host"] or dest_info.get("sslmode") not in ("require","verify-full"):
        raise RuntimeError("O destino deve ser uma conexão Neon direta com TLS.")
    with psycopg.connect(source,connect_timeout=12) as old, psycopg.connect(destination,connect_timeout=12) as new:
        old.execute("SELECT pg_advisory_xact_lock(87321614)")
        committed = receipt(old)
        existing = receipt(new)
        if committed:
            if existing != committed:
                raise RuntimeError("Recibo do destino divergente.")
            print("SKYSYNC_COPIA_CONFIRMADA",json.dumps(existing[1]),flush=True)
            return
        if source_info["host"] == dest_info["host"]:
            raise RuntimeError("Origem e destino iguais sem cópia validada.")
        tables = objects(old,"r")
        known = {"accounts","sessions","versions","workspace","events","runs","auditlog","reference_info","commercial_airports"}
        if set(tables) != known:
            raise RuntimeError("Inventário da aplicação difere do esperado.")
        extras = rows(old,"""SELECT schemaname,tablename FROM pg_tables
                             WHERE tableowner=current_user AND schemaname NOT IN ('public','pg_catalog','information_schema')
                             AND schemaname NOT LIKE 'pg_%'""")
        if extras:
            raise RuntimeError("Há tabelas de usuário fora do esquema público.")
        size = rows(old,"SELECT pg_database_size(current_database())")[0][0]
        if size > 900_000_000:
            raise RuntimeError("Volume próximo à cota do destino.")
        if rows(new,"SELECT current_setting('server_version_num')::int/10000")[0][0] != 17:
            raise RuntimeError("Versão de destino inesperada.")
        if not existing and rows(new,"SELECT to_regclass('public.workspace')")[0][0]:
            # A previous restore may have completed before a receipt was written.
            # Only adopt it after verifying the complete snapshot below.
            print("Conferindo restauração existente.",flush=True)
        elif not existing and rows(new,"""SELECT 1 FROM pg_class c WHERE relnamespace='public'::regnamespace
                                          AND NOT EXISTS(SELECT 1 FROM pg_depend d WHERE d.classid='pg_class'::regclass
                                          AND d.objid=c.oid AND d.deptype='e') LIMIT 1"""):
            raise RuntimeError("O destino contém objetos inesperados.")
        old.execute("SET LOCAL lock_timeout='15s'")
        old.execute(sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(
            sql.SQL(",").join(sql.Identifier("public",t) for t in tables)))
        if rows(old,"SELECT 1 FROM runs WHERE status='Processando' LIMIT 1"):
            raise RuntimeError("Há um recálculo em andamento.")
        snapshot = fingerprint(old)
        with tempfile.TemporaryDirectory() as work:
            dump = Path(work)/"origem.dump"
            command("pg_dump",source,["--format=custom","--schema=public","--no-owner","--no-acl","--file",str(dump)],dbname=True)
            if not objects(new,"r"):
                toc = command("pg_restore",source,["--list",str(dump)],capture=True)
                # Neon already has the standard public schema.
                lines = [line for line in toc.splitlines() if not re.search(rb"\bSCHEMA - public\b|COMMENT - SCHEMA public\b",line)]
                tocfile=Path(work)/"objetos"
                tocfile.write_bytes(b"\n".join(lines)+b"\n")
                command("pg_restore",destination,["--single-transaction","--exit-on-error","--no-owner","--no-acl",
                                                  "--use-list",str(tocfile),str(dump)],dbname=True)
            compared = fingerprint(new)
            if snapshot != compared:
                mismatch = [key for key in snapshot if snapshot[key] != compared[key]]
                raise RuntimeError("A conferência divergiu em "+str(mismatch))
            backup = dump.read_bytes()
            report = {"source_bytes":size,"archive_bytes":len(backup),"archive_sha256":hashlib.sha256(backup).hexdigest(),
                      "rows":{k:v[0] for k,v in snapshot["tables"].items()},
                      "fingerprint":hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest(),
                      "sequences":len(snapshot["sequences"]),"constraints":len(snapshot["constraints"]),
                      "indexes":len(snapshot["indexes"]),"triggers":len(snapshot["triggers"])}
            if existing:
                token,report=existing
                if report["fingerprint"] != hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest():
                    raise RuntimeError("Recibo não corresponde ao conteúdo atual.")
            else:
                token=uuid.uuid4()
                save_receipt(new,token,report,backup)
                new.commit()
        save_receipt(old,token,report)
        old.execute("""CREATE FUNCTION skysync_cutover.bloqueia() RETURNS trigger LANGUAGE plpgsql AS $$
                       BEGIN RAISE EXCEPTION 'Banco de origem preservado após migração'; END; $$""")
        for name in tables:
            old.execute(sql.SQL("""CREATE TRIGGER skysync_origem_congelada BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE ON {}
                                  FOR EACH STATEMENT EXECUTE FUNCTION skysync_cutover.bloqueia()""").format(sql.Identifier("public",name)))
        old.commit()
        print("SKYSYNC_COPIA_CONFIRMADA",json.dumps(report),flush=True)


if __name__ == "__main__":
    target = os.environ["SKYSYNC_NEON_URL"]
    transfer(os.environ["DATABASE_URL"],target)
    os.environ["DATABASE_URL"] = target
    os.execv(sys.executable,[sys.executable,"-m","uvicorn","backend.app:app","--host","0.0.0.0","--port","8000","--workers","1"])
