"""Leitura dos arquivos mensais do VRA em semanas de segunda a domingo."""
import csv
import hashlib
from collections import Counter
from datetime import date, timedelta
from urllib.parse import quote

ROOT = "https://sistemas.anac.gov.br/dadosabertos/" + quote("Voos e operações aéreas/Voo Regular Ativo (VRA)/", safe="/()")
MONTHS = "Janeiro Fevereiro Março Abril Maio Junho Julho Agosto Setembro Outubro Novembro Dezembro".split()
HEADER = ["ICAO Empresa Aérea", "Número Voo", "Código Autorização (DI)", "Código Tipo Linha",
          "ICAO Aeródromo Origem", "ICAO Aeródromo Destino", "Partida Prevista", "Partida Real",
          "Chegada Prevista", "Chegada Real", "Situação Voo", "Código Justificativa"]
WEEK = timedelta(days=7)


def month_url(month):
    directory = quote(f"{month.month:02} - {MONTHS[month.month-1]}")
    return f"{ROOT}{month.year}/{directory}/VRA_{month.year}{month.month}.csv"


def build_week(start, airports, airport_digest, files):
    end = start + WEEK - timedelta(days=1)
    if start.weekday() != 0:
        raise ValueError("A semana deve começar na segunda-feira.")
    origins = {a["icao"]:a["iata"] for a in airports if a["icao"]}
    if len(origins) != sum(bool(a["icao"]) for a in airports):
        raise ValueError("Cadastro com ICAO repetido.")
    flights, sources = [], []
    counts, routes, movements = Counter(), Counter(), Counter()
    days, companies = set(), set()
    first, last = start.isoformat(), end.isoformat()
    offset = 0
    for month in sorted({start.replace(day=1), end.replace(day=1)}):
        path, url, digest = files[month]
        with path.open(encoding="utf-8-sig", newline="") as f:
            stamp = f.readline().strip()
            if not stamp.startswith("Atualizado em: "):
                raise ValueError("Data de atualização ausente no VRA.")
            updated = date.fromisoformat(stamp.split(": ",1)[1])
            reader = csv.reader(f,delimiter=";",strict=True)
            if next(reader,None) != HEADER:
                raise ValueError("Cabeçalho do VRA diferente do esperado.")
            count = 0
            for row in reader:
                if not row:
                    continue
                count += 1
                company,number,di,kind,origin,dest,dep,actual,arr,landed,status,reason = (
                    None if v.strip().lower() in ("", "null") else v.strip() for v in row)
                day = (dep or actual or "")[:10]
                if not first <= day <= last or day[:7] != month.isoformat()[:7]:
                    continue
                if origin not in origins or dest not in origins:
                    continue
                if not company or not number or not status:
                    raise ValueError("Etapa sem empresa, número ou situação no VRA.")
                a, b = origins[origin], origins[dest]
                flights.append([offset+count,day,company,number,di,kind,a,b,dep,actual,arr,landed,status,reason])
                counts[status] += 1
                companies.add(company)
                days.add(day)
                if status == "REALIZADO":
                    routes[a,b] += 1
                    movements.update((a,b))
            offset += count
        sources.append(dict(url=url, sha256=digest, updated=updated.isoformat(), month=month.isoformat()[:7]))
    if days != {(start+timedelta(days=i)).isoformat() for i in range(7)}:
        raise ValueError("O VRA ainda não cobre os sete dias no cadastro de aeroportos.")
    digest = sources[0]["sha256"] if len(sources)==1 else hashlib.sha256(
        "\n".join(s["sha256"] for s in sources).encode()).hexdigest()
    info = dict(start=first,end=last,updated=max(s["updated"] for s in sources),
                source=sources[-1]["url"],sources=sources,source_sha256=digest,airport_sha256=airport_digest,
                timezone="America/Sao_Paulo",flights=len(flights),counts=counts,days=sorted(days),
                companies=sorted(companies),active_airports=len(movements),
                airports=[dict(a,movements=movements[a["iata"]]) for a in airports],
                routes=[dict(origin=a,dest=b,count=n) for (a,b),n in sorted(routes.items(),key=lambda v:(-v[1],v[0]))])
    return dict(info=info,flights=flights)
