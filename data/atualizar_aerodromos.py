"""Prepara o diretório cadastral de aeródromos brasileiros usado pelo SkySync.

Instale a dependência de geração com python -m pip install tzfpy==2.1.2.
Execute python data/atualizar_aerodromos.py --cache /caminho/para/brutos.
Acrescente --offline para reproduzir o resultado com os mesmos arquivos e hashes.
O conjunto de movimentos comerciais é processado separadamente.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from urllib.request import Request, urlopen
from zipfile import ZipFile

import tzfpy

ROOT = "https://sistemas.anac.gov.br/dadosabertos/Aerodromos/"
PRIVADOS = "Aeródromos Privados/Lista de aeródromos privados/"
PATHS = {
    "publicos": "Aeródromos Públicos/Lista de aeródromos públicos/AerodromosPublicos.json",
    "privados": PRIVADOS + "Aerodromos Privados/AerodromosPrivados.json",
    "helipontos": PRIVADOS + "Heliponto/Helipontos.json",
    "helidecks": PRIVADOS + "Helideck/Helidecks.json",
    "excluidos": "Aeródromos Públicos/Aerodromos Excluidos/Aerodromos_Publicos_Excluidos.json",
}
URLS = {key: ROOT + quote(path) for key, path in PATHS.items()}
URLS["siros"] = "https://siros.anac.gov.br/siros/registros/aerodromo/aerodromos.csv"
URLS["aixm"] = "https://aisweb.decea.mil.br/download/?public=75e46f82-e303-40ee-9cd0cbc837a6dd8e.zip&p=Completo"
KINDS = {"publicos": "Público", "privados": "Privado", "helipontos": "Heliponto",
         "helidecks": "Helideque", "siros": "Cadastro SIROS", "excluidos": "Excluído do cadastro público",
         "aixm":"DECEA AIXM, AMDT 2611A1 de 29/10/2026"}
REGIONS = {uf: region for region, ufs in {
    "Norte": "AC AM AP PA RO RR TO", "Nordeste": "AL BA CE MA PB PE PI RN SE",
    "Centro-Oeste": "DF GO MS MT", "Sudeste": "ES MG RJ SP", "Sul": "PR RS SC",
}.items() for uf in ufs.split()}
STATES = dict(zip(
    "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split(),
    "Acre|Alagoas|Amapá|Amazonas|Bahia|Ceará|Distrito Federal|Espírito Santo|Goiás|Maranhão|"
    "Mato Grosso|Mato Grosso do Sul|Minas Gerais|Pará|Paraíba|Paraná|Pernambuco|Piauí|Rio de Janeiro|"
    "Rio Grande do Norte|Rio Grande do Sul|Rondônia|Roraima|Santa Catarina|São Paulo|Sergipe|Tocantins".split("|")))
TZ_BR = {"America/" + city for city in ["Araguaina","Bahia","Belem","Boa_Vista","Campo_Grande",
         "Cuiaba","Eirunepe","Fortaleza","Maceio","Manaus","Noronha","Porto_Velho","Recife",
         "Rio_Branco","Santarem","Sao_Paulo"]}


def normal(text):
    text = unicodedata.normalize("NFKD", str(text or ""))
    return re.sub(r"[^a-z0-9]", "", text.casefold().encode("ascii", "ignore").decode())


def clean_name(value):
    if not value or not value.strip() or value.strip() in {"...", "-", "N/I"}:
        return None
    value = value.strip()
    if value.isupper():
        value = " ".join(word if word in {"da","de","do","das","dos","e"} else word.capitalize()
                         for word in value.lower().split())
    return value


def coordinates(lat, lon):
    try:
        lat, lon = (float(str(x).replace(",", ".")) for x in (lat, lon))
    except (TypeError, ValueError):
        return None, None
    if -34.1 <= lat <= 6.0 and -74.2 <= lon <= -28.5:
        return round(lat, 6), round(lon, 6)
    return None, None


def dms(value):
    match = re.fullmatch(r"""\s*(\d+)°\s*(\d+)'\s*([\d.,]+)"\s*([NSEW])\s*""", str(value or ""))
    if match:
        degrees, minutes, seconds, card = match.groups()
        result = int(degrees) + int(minutes) / 60 + float(seconds.replace(",", ".")) / 3600
        return -result if card in "SW" else result
    return None


def snapshots(cache, offline):
    cache.mkdir(parents=True, exist_ok=True)
    manifest = cache / "fontes.json"
    if offline:
        sources = json.loads(manifest.read_text(encoding="utf-8"))
    else:
        sources = {}
        for key, url in URLS.items():
            request = Request(url, headers={"User-Agent":"SkySync/1.0 (consulta de dados abertos)"})
            with urlopen(request, timeout=90) as response:
                body = response.read()
                if not body:
                    raise ValueError(f"Resposta vazia em {key}.")
                sources[key] = {"url":url, "last_modified":response.headers.get("Last-Modified"),
                                "sha256": hashlib.sha256(body).hexdigest(),
                                "retrieved_utc":datetime.now(timezone.utc).isoformat(timespec="seconds")}
            (cache / key).write_bytes(body)
        manifest.write_text(json.dumps(sources, ensure_ascii=False, indent=2), encoding="utf-8")
    data = {}
    for key, url in URLS.items():
        body = (cache / key).read_bytes()
        source = sources[key]
        if source["url"] != url or hashlib.sha256(body).hexdigest() != source["sha256"]:
            raise ValueError(f"O hash ou a URL de {key} diverge do manifesto.")
        data[key] = cache / key if key == "aixm" else body.decode("utf-8-sig")
    return sources, data


def registry_row(source, row):
    r = {normal(k):v for k,v in row.items()}
    code = (r.get("codigooaci") or "").strip().upper()
    ciad = (r.get("ciad") or r.get("ident") or "").strip().upper() or None
    state = (r.get("uf") or "").strip()
    uf = next((abbr for abbr, name in STATES.items() if name.casefold() == state.casefold()), state)
    if uf not in REGIONS:
        uf = ciad[:2] if ciad and ciad[:2] in REGIONS else None
    lat, lon = coordinates(r.get("latgeopoint"), r.get("longeopoint"))
    if lat is None:
        lat, lon = coordinates(dms(r.get("latitude")), dms(r.get("longitude")))
    category = {"helidecks":"helideque","helipontos":"heliponto"}.get(source)
    if source in ("privados","publicos") and r.get("designacao1") and r.get("comprimento1"):
        category = "aeroporto"
    return {"icao":code, "iata":None, "name":clean_name(r.get("nome")), "city":clean_name(r.get("municipio")),
            "uf":uf, "region":REGIONS.get(uf), "lat":lat, "lon":lon, "timezone":None,
            "source":source, "ciad":ciad, "kind":KINDS[source], "status":clean_name(r.get("situacao")),
            "facility_type":category}


def aixm_fields(zipfile):
    """Lê ARP, tipo e CIAD no BL de aeroportos da edição AIXM indicada em URLS."""
    with ZipFile(zipfile) as z, z.open("BL_.xml") as stream:
        for _, node in ET.iterparse(stream, events=["end"]):
            if node.tag.endswith("}AirportHeliportTimeSlice"):
                def value(path):
                    return node.findtext(path,"").strip()
                code = value("{*}designator")
                lat_lon = value(".//{*}ARP//{*}pos").split()
                lat, lon = coordinates(*lat_lon) if len(lat_lon) == 2 else (None, None)
                if lat is None:
                    continue
                typ = value("{*}type")
                name = clean_name(value("{*}name"))
                ciad = value(".//{*}attr_ciad").upper()
                if not re.fullmatch("[A-Z]{2}[0-9]{4}", ciad):
                    ciad = None
                uf = ciad[:2] if ciad and ciad[:2] in REGIONS else value(".//{*}utc").upper()
                if uf not in REGIONS:
                    uf = None
                facility = {"AD":"aeroporto","AH":"misto","HP":"heliponto"}.get(typ)
                if typ == "HP" and normal(name).startswith("plataforma"):
                    facility = "helideque"
                yield {"icao":code, "iata":None, "name":name, "city":clean_name(value(".//{*}servedCity/{*}City/{*}name")),
                       "uf":uf,"region":REGIONS.get(uf), "lat":lat, "lon":lon, "timezone":None,
                       "source":"aixm", "ciad":ciad, "kind":"Cadastro DECEA", "status":None,
                       "facility_type":facility, "aixm_type":typ, "aixm_valid_from":value(".//{*}beginPosition")[:10]}
            elif node.tag.endswith("}hasMember"):
                node.clear()


def historical_fields(airports):
    # Indicativos observados em 2025 e publicados com uma segunda designação.
    # O CIAD do cadastro contemporâneo deve concordar antes de aplicar o vínculo.
    aliases = {
        "SBTL":("SSVL","PR0007","ICAO anterior","https://pergamum.anac.gov.br/pergamum/vinculos/PA2025-16.739.pdf"),
        "SBBT":("SNBA","SP0013","ICAO anterior","https://www.gov.br/anac/pt-br/acesso-a-informacao/participacao-social/consultas-publicas/consultas/2025/cp-02-2025/cp-02-2025-nota-tecnica.pdf"),
        "SBBZ":("SSBZ","RJ0012","ICAO anterior","https://aisweb.decea.mil.br/?i=aerodromos&codigo=SBBZ"),
        "SS81":("9PCZ","AB0145","Sigla de unidade marítima","https://www.marinha.mil.br/dpc/sites/www.marinha.mil.br.dpc/files/helidecks/certificacao/Certifica%C3%A7%C3%A3o-046-2025_-_NORBE_VI_assinado.pdf"),
    }
    for alias,(current,ciad,designation,url) in aliases.items():
        record = airports.get(current)
        if alias not in airports and record and record["ciad"] == ciad:
            airports[alias] = dict(record,icao=alias,canonical_icao=current,iata=None,code_kind=designation,verification_url=url)

    regional = "https://www.anac.gov.br/assuntos/setor-regulado/aerodromos/localizacao-geografica-arquivos/aerodromos/regiao-centro-oeste/download.table"
    # O arquivo regional da ANAC identifica as duas pistas, com dimensões e coordenadas.
    for code, city, lat, lon in (("SJTP","Tapurah",-12.723056,-56.502222),
                                 ("SNQI","Diamantino",-14.118056,-57.341111)):
        record = airports.get(code)
        if record and record["uf"] == "MT" and normal(record["city"]) == normal(city):
            record.update(lat=lat,lon=lon,facility_type="aeroporto",verification_url=regional,
                          coordinate_source="ANAC, arquivo cadastral da região Centro-Oeste")
    rondonia = airports.get("SWRO")
    if rondonia and rondonia["ciad"] == "RO0002":
        rondonia.update(facility_type="aeroporto",verification_url="https://pergamum.anac.gov.br/pergamum/vinculos/PA2019-1473.pdf")

    # Divergências históricas: o arquivo de excluídos informa o fechamento desses locais.
    # Preservar os códigos para auditoria, sem transferir a atividade ao aeroporto sucessor.
    for code, uf, ciad, order in [("SNOB","CE","CE0013","PA2023-11.957"),("SBQV","BA","BA0003","PA2019-3866")]:
        record = airports.get(code)
        if record and record["uf"] == uf and record["ciad"] in (None,ciad):
            record.update(historical_conflict=True, exclusion_order=order, ciad=ciad,
                          verification_url=URLS["excluidos"])


def make_directory(sources, bodies):
    by_code = defaultdict(list)
    excluded = defaultdict(list)
    ignored = Counter()
    for source in PATHS:
        for row in json.loads(bodies[source]):
            record = registry_row(source,row)
            if source == "excluidos":
                key = (record["uf"], normal(record["city"]), normal(record["name"]))
                excluded[key].append(record)
            elif re.fullmatch(r"[A-Z0-9]{4}", record["icao"]):
                by_code[record["icao"]].append(record)
            else:
                ignored[source] += 1

    airports, ambiguous = {}, {}
    for code, options in by_code.items():
        if len({r["ciad"] for r in options}) > 1:
            ambiguous[code] = options
        else:
            airports[code] = options[0]

    siros_rows = csv.DictReader(io.StringIO(bodies["siros"]), delimiter=";")
    for row in siros_rows:
        if row["PAÍS AERÓDROMO"].strip().upper() != "BRASIL":
            continue
        code = row["SIGLA ICAO AERÓDROMO"].strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{4}", code) or code in ambiguous:
            continue
        state = row["ESTADO AERÓDROMO"].strip().upper()
        city = clean_name(row["MUNICÍPIO AERÓDROMO"])
        name = clean_name(row["NOME AERÓDROMO"])
        lat, lon = coordinates(row["LATITUDE"], row["LONGITUDE"])
        # Algumas coordenadas no SIROS para localidades nacionais caem em outros continentes.
        if lat is not None and tzfpy.get_tz(lon,lat) not in TZ_BR:
            lat, lon = None, None
        record = airports.get(code)
        if record is None:
            matches = excluded.get((state, normal(city), normal(name)), [])
            if len(matches) == 1 and city and name:
                record = dict(matches[0], icao=code)
            else:
                record = {"icao":code, "iata":None, "name":name, "city":city, "uf":state or None,
                          "region":REGIONS.get(state), "lat":lat, "lon":lon, "timezone":None,
                          "source":"siros", "ciad":None, "kind":KINDS["siros"], "status":None, "facility_type":None}
            airports[code] = record
        if not record["city"] and record["uf"] == state:
            record["city"] = city
        iata = row["SIGLA IATA AERÓDROMO"].strip().upper()
        if re.fullmatch("[A-Z]{3}",iata) and (not record["uf"] or record["uf"] == state):
            record["iata"] = iata
        if record["lat"] is None and lat is not None and (not record["uf"] or record["uf"] == state):
            record["lat"], record["lon"] = lat, lon
            record["coordinate_source"] = "siros"

    aixm_conflicts = {}
    for field in aixm_fields(bodies["aixm"]):
        code = field["icao"]
        if code in ambiguous:
            continue
        current = airports.get(code)
        if current is None:
            airports[code] = field
            continue
        if field["ciad"] and current["ciad"] and field["ciad"] != current["ciad"]:
            aixm_conflicts[code] = [current["ciad"],field["ciad"]]
            continue
        if current["source"] == "siros":
            field["iata"] = current["iata"] if not current["uf"] or current["uf"] == field["uf"] else None
            airports[code] = field
        else:
            current["aixm_type"] = field["aixm_type"]
            current["facility_type"] = field["facility_type"] or current["facility_type"]
            if not current["ciad"]:
                current["ciad"] = field["ciad"]
            if current["lat"] is None:
                current.update(lat=field["lat"], lon=field["lon"], coordinate_source="aixm")

    historical_fields(airports)
    for record in airports.values():
        if record["lat"] is not None:
            zone = tzfpy.get_tz(record["lon"], record["lat"])
            record["timezone"] = zone if zone in TZ_BR else None
    info = {"schema_version":1, "sources":sources, "source_labels": KINDS,
            "coverage":"Cadastro da ANAC e diretório SIROS nas datas de Last-Modified, complementados pela edição "
                       "AIXM AMDT 2611A1 do DECEA, efetiva em 29/10/2026. A operação em 2025 é aferida separadamente.",
            "coordinates":"Graus decimais WGS-84. A lista cadastral tem precedência sobre o SIROS. Registros sem posição válida recebem null.",
            "iata":"Fonte SIROS, país Brasil. Campos ausentes ou marcadores de dado desconhecido recebem null.",
            "timezone":f"Polígonos de fuso por coordenada com tzfpy {version('tzfpy')}, base {tzfpy.data_version()}.",
            "facility_type":"AD (aeroporto), AH (misto) e HP (heliponto) vêm do AIXM. Helideques são identificados "
                            "no cadastro dedicado ou como plataforma HP. Nos cadastros ANAC sem AIXM utiliza-se o "
                            "tipo específico de infraestrutura ou pista com designação e comprimento publicados. "
                            "O tipo de instalação no SIROS isolado permanece indeterminado.",
            "city":"Município declarado pela ANAC ou cidade servida no AIXM quando source=aixm.",
            "rows_without_icao":dict(ignored), "ambiguous_codes":ambiguous,
            "aixm_conflicting_ciad":aixm_conflicts, "count":len(airports)}
    return {"metadata":info, "airports":dict(sorted(airports.items()))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Diretório para arquivos oficiais e manifesto SHA-256.")
    parser.add_argument("--offline", action="store_true", help="Usar apenas os arquivos locais verificados.")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "backend/airfield_directory.json")
    args = parser.parse_args()
    if args.offline and not args.cache:
        parser.error("--offline exige --cache.")
    with TemporaryDirectory() as scratch:
        directory = make_directory(*snapshots(args.cache or Path(scratch), args.offline))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(json.dumps(directory,ensure_ascii=False,separators=(",", ":"))+"\n", encoding="utf-8")
    temporary.replace(args.output)
    print(f"{len(directory['airports'])} localidades em {args.output}.")


if __name__ == "__main__":
    main()
