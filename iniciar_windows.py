"""Inicializador local para apresentação no Windows x64 com Python 3.12."""

import hashlib
import os
import platform
import secrets
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
PORT = int(os.environ.get("SKYSYNC_PORT", "8784"))
URL = f"http://127.0.0.1:{PORT}/"
PG_PACKAGE = "https://registry.npmjs.org/@embedded-postgres/windows-x64/-/windows-x64-17.12.0-beta.19.tgz"
PG_SHA256 = "7abb702ed3b9b82fe2807e48938f53638ee61f91f9f79454895c28b9205b956a"


def is_ready():
    try:
        with urllib.request.urlopen(URL, timeout=1) as res:
            return b"<title>SkySync" in res.read(4096)
    except (OSError, urllib.error.URLError):
        return False


def prepare_tools():
    py = RUNTIME / "venv" / "Scripts" / "python.exe"
    if not py.exists():
        venv.create(RUNTIME / "venv", with_pip=True)
    requirements = ROOT / "backend" / "requirements.txt"
    marker = RUNTIME / "requirements.sha256"
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()
    if not marker.exists() or marker.read_text().strip() != digest:
        subprocess.run(
            [str(py), "-m", "pip", "install", "-r", str(requirements)], check=True
        )
        marker.write_text(digest)
    package = RUNTIME / "postgres"
    pg_bin = package / "package" / "native" / "bin"
    if not (pg_bin / "postgres.exe").is_file():
        print("Preparando o PostgreSQL portátil…", flush=True)
        with tempfile.TemporaryDirectory(dir=RUNTIME) as tmp:
            archive = Path(tmp) / "postgres.tgz"
            urllib.request.urlretrieve(PG_PACKAGE, archive)
            with archive.open("rb") as source:
                actual = hashlib.file_digest(source, "sha256").hexdigest()
            if actual != PG_SHA256:
                raise RuntimeError("O pacote baixado diverge da soma SHA-256 esperada.")
            extracted = Path(tmp) / "extraido"
            with tarfile.open(archive) as tar:
                tar.extractall(extracted, filter="data")
            extracted.rename(package)
    return py, pg_bin


def run():
    if is_ready():
        webbrowser.open(URL)
        return
    if (
        platform.system() != "Windows"
        or platform.machine().lower() not in ("amd64", "x86_64")
        or sys.version_info[:2] != (3, 12)
    ):
        raise RuntimeError(
            "Este inicializador requer Windows x64 com Python 3.12. Consulte o README para a execução com Docker."
        )
    if not (ROOT / "web" / "dist" / "index.html").is_file():
        raise RuntimeError(
            "Compile a interface com npm ci e npm run build na pasta web."
        )
    RUNTIME.mkdir(exist_ok=True)
    import msvcrt

    with (RUNTIME / "instancia.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as e:
            raise RuntimeError("Uma instância já está iniciando nesta pasta.") from e
        py, binary = prepare_tools()
        data = RUNTIME / "data"
        secret = RUNTIME / "database-password"
        if not secret.exists():
            secret.write_text(secrets.token_urlsafe(28), encoding="ascii")
        if not (data / "PG_VERSION").exists():
            subprocess.run(
                [
                    str(binary / "initdb.exe"),
                    "-D",
                    str(data),
                    "-U",
                    "skysync",
                    "-A",
                    "scram-sha-256",
                    "--pwfile",
                    str(secret),
                    "--encoding=UTF8",
                    "--locale=C",
                ],
                check=True,
            )
        ctl = [str(binary / "pg_ctl.exe"), "-D", str(data)]
        already_running = (
            subprocess.run(
                ctl + ["status"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            ).returncode
            == 0
        )
        if already_running:
            pg_port = int(
                (data / "postmaster.pid").read_text(encoding="utf-8").splitlines()[3]
            )
        else:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                pg_port = s.getsockname()[1]
            subprocess.run(
                ctl
                + [
                    "-l",
                    str(RUNTIME / "postgres.log"),
                    "-o",
                    f"-h 127.0.0.1 -p {pg_port}",
                    "-w",
                    "start",
                ],
                check=True,
            )
        env = os.environ.copy()
        for key in ("SKYSYNC_NEON_URL","RENDER","SKYSYNC_PUBLIC_DEPLOYMENT","COOKIE_SECURE","SKYSYNC_AUTO_VRA"):
            env.pop(key,None)
        env.update(
            DATABASE_URL=f"postgresql://skysync:{secret.read_text().strip()}@127.0.0.1:{pg_port}/postgres",
            PYTHONDONTWRITEBYTECODE="1",
        )
        server = None
        try:
            server = subprocess.Popen(
                [
                    str(py),
                    "-m",
                    "uvicorn",
                    "backend.app:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(PORT),
                ],
                cwd=ROOT,
                env=env,
            )
            for _ in range(120):
                if server.poll() is not None:
                    raise RuntimeError(
                        "O servidor encerrou durante a inicialização. Confira a mensagem acima e a porta disponível."
                    )
                if is_ready():
                    print(
                        f"SkySync disponível em {URL} · pressione Ctrl+C aqui para encerrar.",
                        flush=True,
                    )
                    webbrowser.open(URL)
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("O servidor não respondeu dentro de um minuto.")
            server.wait()
        finally:
            if server is not None and server.poll() is None:
                server.terminate()
                server.wait(timeout=15)
            subprocess.run(ctl + ["-m", "fast", "-w", "stop"], check=False)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        print("SkySync encerrado.")
    except (OSError, RuntimeError, subprocess.CalledProcessError) as e:
        print(f"Não foi possível iniciar o SkySync. {e}", file=sys.stderr)
        sys.exit(1)
