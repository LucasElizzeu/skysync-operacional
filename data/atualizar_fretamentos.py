"""Reconstrói o complemento RIMA de 2025. Requer Python 3.11+ e acesso à ANAC."""

import argparse
import csv
import hashlib
import json
import re
import shutil
import tempfile
import time
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
YEAR = 2025
RIMA_INDEX = "https://sistemas.anac.gov.br/" + quote(
    "dadosabertos/Operador Aeroportuário/Dados de Movimentação Aeroportuárias/"
)
RAB_INDEX = "https://sistemas.anac.gov.br/dadosabertos/Aeronaves/RAB/Historico_RAB/"
META = (
    "https://www.gov.br/anac/pt-br/acesso-a-informacao/dados-abertos/areas-de-atuacao/"
    "operador-aeroportuario/dados-de-movimentacao-aeroportuaria/"
    "metadados-operador-aeroportuario-dados-de-movimentacao-aeroportuaria"
)
TPX_TABLE = (
    "https://www2.anac.gov.br/arquivos/aeronaves/aeronavesRegistradasCategoria.pdf"
)
SLOT_GUIDE = (
    "https://www.gov.br/anac/pt-br/assuntos/regulados/empresas-aereas/slot/"
    "arquivos/guia_de_solicitacao_de_slots.pdf"
)
# Duplas/múltiplas que a tabela oficial identifica nominalmente como contendo TPX.
TPX = set(
    """TPX D01 D02 D03 D04 D05 D06 D07 D08 D09 D10 M03 M04 M05 M09 M10 M11
             M12 M13 M14 M16 M17 M18 M20 M21 M23 M24 M25 M26 M27 M28""".split()
)
DOMESTIC_PREFIXES = ("SB", "SD", "SI", "SJ", "SN", "SS", "SW")
REGULAR = set("JSFMQ")
EXTRA = set("GBAR")
CHARTER = set("COHL")
CARGO = set("FMAH")
PASSENGER = set("JSQGBRCOL")
COMMERCIAL = REGULAR | EXTRA | CHARTER | {"N"}
AIRFIELD_CODE = re.compile(r"[A-Z0-9]{4}\Z")
DATE = re.compile(r"2025-(0[1-9]|1[0-2])-([0-2][0-9]|3[01])\Z")


def urls(month):
    return {
        "RIMA": f"{RIMA_INDEX}{YEAR}/Movimentacoes_Aeroportuarias_{YEAR}{month:02}.csv",
        "RAB": f"{RAB_INDEX}{YEAR}-{month:02}.csv",
    }


def download(job):
    path, url = job
    if path.exists():
        return
    for attempt in range(3):
        try:
            pending = path.with_suffix(".part")
            with (
                urllib.request.urlopen(url, timeout=120) as response,
                pending.open("wb") as out,
            ):
                shutil.copyfileobj(response, out)
                expected = response.headers.get("Content-Length")
                if expected is not None and out.tell() != int(expected):
                    raise OSError(f"Transferência incompleta de {path.name}")
            pending.replace(path)
            return
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def new_airport():
    return {
        "reported": 0,
        "counterpart": 0,
        "counterpart_domestic": 0,
        "first_date": "",
        "last_date": "",
        "categories": Counter(),
        "service_codes": Counter(),
        "sample": {},
    }


def classify(code):
    groups = []
    for key, codes in (
        ("regular", REGULAR),
        ("extra", EXTRA),
        ("charter", CHARTER),
        ("dedicated_cargo", CARGO),
        ("passenger_service", PASSENGER),
    ):
        if code in codes:
            groups.append(key)
    if code == "N":
        groups.append("air_taxi")
    return groups


def source_reader(handle):
    first = handle.readline().strip()
    if not first.startswith("Atualizado em:"):
        handle.seek(0)
    return csv.DictReader(handle, delimiter=";")


def read_tpx(path):
    # Só marcas e códigos de categoria entram no cruzamento. A saída é agregada.
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = source_reader(f)
        if not {"MARCA", "CD_CATEGORIA", "CD_INTERDICAO"}.issubset(rows.fieldnames):
            raise ValueError(f"Colunas RAB incompatíveis em {path}")
        return {
            r["MARCA"].strip().upper().replace("-", "")
            for r in rows
            if r["CD_CATEGORIA"].strip() in TPX and r["CD_INTERDICAO"].strip() == "N"
        }


def track(arr, code, position, date, mode, ref, nature):
    record = arr[code]
    record[position] += 1
    if position == "counterpart" and nature == "D":
        record["counterpart_domestic"] += 1
    record["service_codes"][mode] += 1
    record["categories"].update(SERVICE_GROUPS[mode])
    if not record["first_date"] or date < record["first_date"]:
        record["first_date"] = date
    if date > record["last_date"]:
        record["last_date"] = date
    record["sample"].setdefault(mode, [ref, date, position])


SERVICE_GROUPS = {code: classify(code) for code in COMMERCIAL}


def aggregate(cache, national_codes, iata_to_icao):
    records = defaultdict(new_airport)
    unconfirmed = Counter()
    unmatched_ids = Counter()
    diagnostics = Counter()
    files = []
    reporters = set()
    for month in range(1, 13):
        paths = {k: cache / f"{k}_{month:02}.csv" for k in ("RAB", "RIMA")}
        plate_set = read_tpx(paths["RAB"])
        for key, path in paths.items():
            with path.open("rb") as source:
                head = source.readline().decode("utf-8-sig").strip()
                source.seek(0)
                digest = hashlib.file_digest(source, "sha256").hexdigest()
            files.append(
                {
                    "source": key,
                    "month": month,
                    "url": urls(month)[key],
                    "sha256": digest,
                    "bytes": path.stat().st_size,
                    "source_date": head.partition(":")[2].strip()
                    if head.startswith("Atualizado em:")
                    else None,
                }
            )
        with paths["RIMA"].open(encoding="utf-8-sig", newline="") as f:
            rows = source_reader(f)
            if not {"NR_AEROPORTO_REFERENCIA", "NR_SERVICE_TYPE", "DT_CALCO"}.issubset(
                rows.fieldnames
            ):
                raise ValueError(f"Colunas RIMA incompatíveis em {paths['RIMA']}")
            for r in rows:
                diagnostics["rima_rows"] += 1
                ref = r["NR_AEROPORTO_REFERENCIA"].strip().upper()
                if not AIRFIELD_CODE.fullmatch(ref) or ref in {"ZZZZ", "XXXX", "NULL"}:
                    diagnostics["invalid_reporter"] += 1
                    continue
                reporters.add(ref)
                if r["ANO"] != str(YEAR) or r["NR_MOVIMENTO_TIPO"].strip() not in {
                    "P",
                    "D",
                }:
                    continue
                # Calço/descalço define a competência no RIMA. Usar toque se não houver calço.
                calco = r["DT_CALCO"].strip()
                date = r["DT_TOQUE"].strip() if calco.lower() in {"", "null"} else calco
                if not DATE.fullmatch(date):
                    diagnostics["no_actual_date_in_year"] += 1
                    continue
                mode = r["NR_SERVICE_TYPE"].strip().upper()
                if mode not in COMMERCIAL:
                    diagnostics["excluded_service"] += 1
                    continue
                nature = r["NR_NATUREZA"].strip().upper()
                other = r["NR_VOO_OUTRO_AEROPORTO"].strip().upper()
                if nature == "D" and other in iata_to_icao:
                    other = iata_to_icao[other]
                    diagnostics["domestic_iata_normalizations"] += 1
                endpoints = [(ref, "reported")]
                if (
                    other != ref
                    and AIRFIELD_CODE.fullmatch(other)
                    and other not in {"ZZZZ", "XXXX", "NULL"}
                ):
                    # D é a indicação do declarante. Prefixos em I precisam de confirmação cadastral no catálogo.
                    if (
                        other in national_codes
                        or nature == "D"
                        or other.startswith(DOMESTIC_PREFIXES)
                    ):
                        endpoints.append((other, "counterpart"))
                plate = r["NR_AERONAVE_MARCAS"].strip().upper().replace("-", "")
                if mode == "N" and plate not in plate_set:
                    diagnostics["ambiguous_n_rows"] += 1
                    unconfirmed.update(code for code, _ in endpoints)
                    continue
                diagnostics["qualified_rows"] += 1
                if nature == "D" and not AIRFIELD_CODE.fullmatch(other):
                    unmatched_ids[other or "(vazio)"] += 1
                if nature == "D" and other in {"ZZZZ", "XXXX", "NULL"}:
                    unmatched_ids[other] += 1
                for code, position in endpoints:
                    track(records, code, position, date, mode, ref, nature)

    for icao, record in records.items():
        for key in ("categories", "service_codes", "sample"):
            record[key] = dict(sorted(record[key].items()))
        record["ambiguous_n"] = unconfirmed[icao]
        record["only_dedicated_cargo"] = not record["ambiguous_n"] and set(
            record["service_codes"]
        ).issubset(CARGO)
        record["only_charter"] = not record["ambiguous_n"] and set(
            record["service_codes"]
        ).issubset(CHARTER)
    return {
        "year": YEAR,
        "period": ["2025-01-01", "2025-12-31"],
        "sources": {
            "rima": RIMA_INDEX + "2025/",
            "metadata": META,
            "rab": RAB_INDEX,
            "rab_categories": TPX_TABLE,
            "service_guide": SLOT_GUIDE,
        },
        "method": [
            "Movimentos P/D realizados com calço/descalço ou, na ausência deste, toque efetivo no ano.",
            "Serviços regulares J/S/F/M/Q, extras G/B/A/R, fretados C/O/H/L e N com matrícula em situação normal (CD_INTERDICAO=N) e categoria TPX ou dupla/múltipla explicitamente TPX na fotografia mensal do RAB.",
            "O aeroporto informante é brasileiro. Uma contraparte é candidata se consta no cadastro nacional ou nas etapas brasileiras, ou se o declarante indica natureza doméstica ou o indicativo tem prefixo brasileiro. O catálogo final exige identificação geográfica independente das contrapartes.",
            "Um IATA de três letras, no campo de contraparte doméstica, é convertido quando possui correspondência única no diretório brasileiro. Indicativos inválidos não geram locais novos.",
            "reported e counterpart contam menções em registros do RIMA; uma etapa pode aparecer em dois informes. Os totais não se somam às etapas básicas. As modalidades se sobrepõem.",
            "only_dedicated_cargo e only_charter exigem que todos os serviços comerciais selecionados nesta fonte pertençam à modalidade e que o aeroporto não tenha registros N ambíguos.",
            "sample associa o código do serviço a [ICAO do informante, data efetiva, papel do aeroporto] para rastrear a evidência.",
        ],
        "limitations": [
            "Os relatórios procedem dos aeroportos concedidos pela União e dos aeroportos de movimentação relevante da Infraero. Voos entre dois locais fora da cobertura podem faltar.",
            "N reúne aviação executiva e táxi-aéreo. O cruzamento com categoria de matrícula no RAB do mês reforça a evidência de táxi-aéreo; não revela o contrato do voo. Casos N sem essa correspondência ficam em ambiguous_n, fora do total comercial.",
            "Matrículas estrangeiras, alterações de categoria dentro do mês e categorias múltiplas sem equivalência verificada podem reduzir a identificação do táxi-aéreo.",
            "Sem data efetiva, código de aeroporto utilizável ou tipo comercial identificável, o registro não identifica uma nova localidade comercial. A base pode sofrer correções pelos declarantes.",
        ],
        "files": files,
        "diagnostics": dict(diagnostics),
        "reporter_codes": sorted(reporters),
        "airports": dict(sorted(records.items())),
        "ambiguous_n": dict(sorted(unconfirmed.items())),
        "unresolved_domestic_identifiers": dict(sorted(unmatched_ids.items())),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, help="Pasta para reutilizar os CSV oficiais"
    )
    parser.add_argument(
        "--output", type=Path, default=ROOT / "backend" / "charter_ops.json"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        cache = args.cache or Path(tmp)
        cache.mkdir(parents=True, exist_ok=True)
        jobs = [
            (cache / f"{key}_{month:02}.csv", url)
            for month in range(1, 13)
            for key, url in urls(month).items()
        ]
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(download, jobs))
        backend = ROOT / "backend"
        directory = json.loads(
            (backend / "airfield_directory.json").read_text(encoding="utf-8")
        )
        stages = json.loads(
            (backend / "commercial_ops.json").read_text(encoding="utf-8")
        )
        national_codes = set(directory["airports"]) | {
            row["icao"] for row in stages["airports"]
        }
        iata = defaultdict(set)
        for icao, field in directory["airports"].items():
            code = field.get("iata") or ""
            if re.fullmatch(r"[A-Z]{3}", code):
                iata[code].add(icao)
        unique_iata = {
            code: next(iter(matches))
            for code, matches in iata.items()
            if len(matches) == 1
        }
        result = aggregate(cache, national_codes, unique_iata)
        pending = args.output.with_suffix(".tmp")
        pending.write_text(
            json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        pending.replace(args.output)
        print(result["diagnostics"])
        print(
            "Indicativos candidatos antes da identificação geográfica:",
            len(result["airports"]),
        )


if __name__ == "__main__":
    main()
