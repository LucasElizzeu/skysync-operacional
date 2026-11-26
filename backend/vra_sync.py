"""Importação automática, com progresso e exclusão mútua persistidos no Neon."""
import asyncio
import hashlib
import logging
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from . import vra
from .anac_week import WEEK, build_week, month_url
from .store import db

log = logging.getLogger("skysync.vra")


def download_month(month, directory):
    url = month_url(month)
    path = directory / f"{month}.csv"
    try:
        response = urlopen(Request(url, headers={"User-Agent":"SkySync/1.0 (historico VRA)"}),timeout=40)
    except HTTPError as e:
        if e.code == 404:
            return None
        raise
    digest = hashlib.sha256()
    received = 0
    with response, path.open("wb") as out:
        for chunk in iter(lambda: response.read(128*1024),b""):
            received += len(chunk)
            if received > 128*1024*1024:
                raise ValueError("Arquivo VRA excede o limite de leitura.")
            out.write(chunk)
            digest.update(chunk)
        announced = response.headers.get("Content-Length")
        if not received or (announced and received != int(announced)):
            raise ValueError("Download mensal incompleto.")
    return path,url,digest.hexdigest()


def sync_once(today=None, fetch=download_month):
    today = today or datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    lease = secrets.token_hex(16)
    with db() as con:
        claimed = con.execute("""UPDATE vra_sync SET lease=%s,due=now()+interval '15 minutes'
                                 WHERE id=1 AND due<=now() RETURNING id""",(lease,)).fetchone()
        if not claimed:
            return
        latest = con.execute("SELECT max(start_date) AS start FROM vra_weeks").fetchone()["start"]
        reference = con.execute("SELECT info FROM vra_period WHERE id=1").fetchone()["info"]
    week = latest + WEEK
    status = "em_dia"
    try:
        with TemporaryDirectory(prefix="skysync-vra-") as tmp:
            cache = {}
            while week + WEEK <= today:
                end = week + WEEK - timedelta(days=1)
                months = {week.replace(day=1),end.replace(day=1)}
                # Confere primeiro o mês mais novo quando a semana atravessa a virada.
                for month in sorted(months,reverse=True):
                    if month not in cache:
                        cache[month] = fetch(month,Path(tmp))
                    if cache[month] is None:
                        break
                if any(not cache.get(month) for month in months):
                    status = "aguardando_anac"
                    break
                bundle = build_week(week,reference["airports"],reference["airport_sha256"],cache)
                with db() as con:
                    owned = con.execute("""UPDATE vra_sync SET due=now()+interval '15 minutes'
                                           WHERE id=1 AND lease=%s RETURNING id""",(lease,)).fetchone()
                    if not owned:
                        return
                    vra.add_week(con,bundle)
                for month in list(cache):
                    if month < end.replace(day=1):
                        cache.pop(month)[0].unlink()
                week += WEEK
    except Exception:
        status = "falha"
        log.exception("Falha ao importar a semana VRA iniciada em %s",week)
    with db() as con:
        con.execute("""UPDATE vra_sync SET checked=now(),status=%s,next_week=%s,lease=NULL,
                       due=now()+%s WHERE id=1 AND lease=%s""",
                    (status,week,timedelta(hours=2 if status=="falha" else 20),lease))


async def run():
    while True:
        try:
            await asyncio.to_thread(sync_once)
        except Exception:
            log.exception("Falha na conexão do importador VRA")
        await asyncio.sleep(3600)
