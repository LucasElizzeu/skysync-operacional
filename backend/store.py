import hashlib
import os
import secrets
from contextlib import contextmanager

from psycopg import connect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .coverage import extend_airports, install_reference
from .domain import RULES, seed
from . import personal, vra, vra_proposal
from .crew_directory import SCHEMA as crew_directory_schema


@contextmanager
def db():
    database_url = os.getenv("SKYSYNC_NEON_URL") or os.environ["DATABASE_URL"]
    with connect(database_url, row_factory=dict_row) as con:
        yield con


def password_hash(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1
    ).hex()


def public_deployment():
    return os.getenv("SKYSYNC_PUBLIC_DEPLOYMENT") == "1"


def audit(con, user, event, decision, details=None):
    con.execute(
        "INSERT INTO auditlog(actor,event,rules,decision,details) VALUES(%s,%s,%s,%s,%s)",
        (user, event, RULES["version"], decision, Jsonb(details or {})),
    )


def init():
    with db() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS accounts(email text PRIMARY KEY, role text NOT NULL, salt text NOT NULL, digest text NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token text PRIMARY KEY, email text REFERENCES accounts, expires timestamptz NOT NULL);
        CREATE TABLE IF NOT EXISTS versions(id serial PRIMARY KEY, created timestamptz DEFAULT now(), actor text NOT NULL, data jsonb NOT NULL);
        CREATE TABLE IF NOT EXISTS workspace(id int PRIMARY KEY CHECK(id=1), version int REFERENCES versions, revision int NOT NULL, data jsonb NOT NULL);
        CREATE TABLE IF NOT EXISTS events(id serial PRIMARY KEY, created timestamptz DEFAULT now(), version int REFERENCES versions, body jsonb NOT NULL);
        ALTER TABLE events ADD COLUMN IF NOT EXISTS discarded boolean NOT NULL DEFAULT false;
        CREATE TABLE IF NOT EXISTS runs(id serial PRIMARY KEY, created timestamptz DEFAULT now(), actor text NOT NULL,
          revision int NOT NULL, base int NOT NULL, status text NOT NULL, fingerprint text NOT NULL, body jsonb NOT NULL);
        CREATE INDEX IF NOT EXISTS runs_fingerprint ON runs(fingerprint);
        CREATE TABLE IF NOT EXISTS auditlog(id bigserial PRIMARY KEY, created timestamptz DEFAULT now(), actor text NOT NULL,
           event text NOT NULL, rules text NOT NULL, decision text NOT NULL, details jsonb NOT NULL);
        CREATE OR REPLACE FUNCTION protect_log() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Histórico imutável'; END; $$;
        """)
        con.execute("SELECT pg_advisory_xact_lock(1774)")
        con.execute("""CREATE TABLE IF NOT EXISTS manager_invitation (
            id integer PRIMARY KEY CHECK (id = 1), code text NOT NULL)""")
        con.execute("""INSERT INTO manager_invitation(id,code) VALUES(1,%s)
                       ON CONFLICT(id) DO NOTHING""", (secrets.token_urlsafe(24),))
        install_reference(con)
        vra.install(con)
        con.execute(crew_directory_schema)
        con.execute(personal.SCHEMA)
        con.execute(vra_proposal.SCHEMA)
        vra_proposal.synchronize(con)
        for table in ("auditlog", "versions"):
            con.execute(
                f"CREATE OR REPLACE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON {table} FOR EACH STATEMENT EXECUTE FUNCTION protect_log()"
            )
        if not con.execute("SELECT 1 FROM workspace").fetchone():
            initial = seed()
            ver = con.execute(
                "INSERT INTO versions(actor,data) VALUES('Demonstração',%s) RETURNING id",
                (Jsonb(initial),),
            ).fetchone()["id"]
            con.execute(
                "INSERT INTO workspace VALUES(1,%s,1,%s)", (ver, Jsonb(initial))
            )
            audit(
                con,
                "Demonstração",
                "Publicação inicial",
                "Escala de referência para sete dias.",
            )
        else:
            current = state(con, True)
            ports = current["data"]["airports"]
            n = len(ports)
            extend_airports(ports)
            if len(ports) > n:
                con.execute(
                    "UPDATE workspace SET data=%s,revision=revision+1 WHERE id=1",
                    (Jsonb(current["data"]),),
                )
                audit(
                    con,
                    "Demonstração",
                    "Catálogo ANAC 2025",
                    "Novos aeroportos disponíveis no cenário de trabalho.",
                    {"incluídos": len(ports) - n},
                )
        for role in ("Gestor",):
            email = role.lower() + "@skysync.demo"
            if public_deployment():
                password = os.getenv(f"SKYSYNC_{role.upper()}_PASSWORD")
                if not password or len(password) < 12 or password == "SkySync@2026":
                    raise RuntimeError(f"Configure a senha de {role} nas variáveis do serviço.")
            else:
                password = "SkySync@2026"
            account = con.execute(
                "SELECT salt,digest FROM accounts WHERE email=%s", (email,)
            ).fetchone()
            if account and (not public_deployment() or secrets.compare_digest(
                account["digest"], password_hash(password, account["salt"])
            )):
                continue
            salt = secrets.token_hex(16)
            con.execute(
                """INSERT INTO accounts VALUES(%s,%s,%s,%s)
                ON CONFLICT(email) DO UPDATE SET salt=EXCLUDED.salt,digest=EXCLUDED.digest""",
                (email, role, salt, password_hash(password, salt)),
            )
            con.execute("DELETE FROM sessions WHERE email=%s", (email,))
        con.execute(
            "UPDATE runs SET status='Falha', body=body || %s WHERE status='Processando'",
            (Jsonb({"error": "Execução interrompida. Solicite um novo cálculo."}),),
        )


def state(con, lock=False):
    return con.execute(
        "SELECT * FROM workspace WHERE id=1" + (" FOR UPDATE" if lock else "")
    ).fetchone()


def published(con, version):
    return con.execute("SELECT data FROM versions WHERE id=%s", (version,)).fetchone()[
        "data"
    ]


def pending(con):
    return [
        r["body"] | {"event_id": r["id"]}
        for r in con.execute(
            "SELECT id,body FROM events WHERE version IS NULL AND NOT discarded ORDER BY id"
        )
    ]


def visible_flight(f):
    return {k: v for k, v in f.items() if k not in ("crew", "rotation")}
