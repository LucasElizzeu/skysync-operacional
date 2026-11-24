"""Gera o catálogo de etapas realizadas na competência anual da ANAC.

Uso: python data/atualizar_operacoes.py --year 2025
Para reproduzir uma edição arquivada, passe --csv caminho/Dados_Estatisticos.csv.
O arquivo de origem tem algumas centenas de MB. A leitura é sequencial.
"""
import argparse
from collections import Counter
import csv
from datetime import date
import hashlib
import json
from pathlib import Path
import tempfile
from urllib.parse import quote
from urllib.request import urlopen

SOURCE = quote(
    "https://sistemas.anac.gov.br/dadosabertos/Voos e operações aéreas/"
    "Dados Estatísticos do Transporte Aéreo/Dados_Estatisticos.csv",
    safe=":/",
)
DEFINITIONS = (
    "https://www.anac.gov.br/acesso-a-informacao/dados-abertos/areas-de-atuacao/"
    "voos-e-operacoes-aereas/dados-estatisticos-do-transporte-aereo/"
    "48-dados-estatisticos-do-transporte-aereo"
)
RESOLUTION = (
    "https://www.anac.gov.br/assuntos/legislacao/legislacao-1/resolucoes/"
    "resolucoes-2011/resolucao-no-191-de-16-06-2011"
)
FIELDS = (
    "departures", "arrivals", "regular", "nonregular", "domestic", "international",
    "passengers", "cargo_kg", "mail_kg", "seats", "zero_seat_movements",
    "passenger_movements_min", "cargo_mail_without_pax_movements_min", "incomplete_traffic_movements",
)
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "backend" / "commercial_ops.json"


def number(row, key):
    return int(row[key] or "0")


def aggregate(path, year):
    airports = {}
    months = Counter()
    excluded = Counter()
    source_hash = hashlib.sha256()
    year_hash = hashlib.sha256()
    commercial_stages = 0
    with path.open("rb") as raw:
        first_line = raw.readline()
        source_hash.update(first_line)
        edition = first_line.decode("utf-8-sig").strip()
        if not edition.startswith("Atualizado em:"):
            raise ValueError("Primeira linha de atualização ausente. Confira o arquivo da ANAC.")
        revision = date.fromisoformat(edition.split(":", 1)[1].strip())
        if revision.year <= year:
            raise ValueError("A edição antecede o encerramento do ano de referência.")
        # Hash da fatia de dados utilizada. Revisões em outros anos não alteram este valor.
        header = raw.readline()
        source_hash.update(header)
        year_hash.update(header)
        fields = next(csv.reader([header.decode("utf-8")], delimiter=";"))
        year_marker = f';"{year}";'.encode()
        for raw_line in raw:
            source_hash.update(raw_line)
            if year_marker not in raw_line:
                continue
            fields_in_row = next(csv.reader([raw_line.decode("utf-8")], delimiter=";"))
            if len(fields_in_row) != len(fields):
                raise ValueError("Estrutura CSV divergente na edição selecionada.")
            row = dict(zip(fields, fields_in_row))
            if row["ANO"] != str(year):
                continue
            year_hash.update(raw_line)
            group = row["GRUPO_DE_VOO"]
            if group not in ("REGULAR", "NÃO REGULAR"):
                excluded["outside_revenue_groups"] += 1
                continue
            stages = number(row, "DECOLAGENS")
            if stages < 1:
                excluded["no_reported_takeoff"] += 1
                continue
            ends = [(side, field) for side, field in
                    (("ORIGEM", "departures"), ("DESTINO", "arrivals"))
                    if row[f"AEROPORTO_DE_{side}_PAIS"] == "BRASIL"]
            if not ends:
                excluded["no_brazilian_endpoint"] += 1
                continue

            commercial_stages += stages
            months[int(row["MES"])] += stages
            passengers = number(row, "PASSAGEIROS_PAGOS") + number(row, "PASSAGEIROS_GRATIS")
            cargo = number(row, "CARGA_PAGA_KG") + number(row, "CARGA_GRATIS_KG")
            mail = number(row, "CORREIO_KG")
            seats = number(row, "ASSENTOS")
            domestic = row["NATUREZA"] == "DOMÉSTICA"
            if not domestic and row["NATUREZA"] != "INTERNACIONAL":
                raise ValueError(f"Natureza desconhecida: {row['NATUREZA']}")

            # Grupos mensais são indivisíveis. Indicadores por km das empresas
            # estrangeiras podem derivar de etapas combinadas (nota da ANAC).
            brazilian_carrier = row["EMPRESA_NACIONALIDADE"] == "BRASILEIRA"
            paid_passenger_evidence = brazilian_carrier and number(row, "RPK") > 0
            cargo_distance = sum(number(row, key) for key in
                                ("CARGA_PAGA_KM", "CARGA_GRATIS_KM", "CORREIO_KM"))
            no_seats = row["ASSENTOS"] == "0"
            traffic_fields = ("PASSAGEIROS_PAGOS", "PASSAGEIROS_GRATIS", "CARGA_PAGA_KG", "CARGA_GRATIS_KG", "CORREIO_KG")
            missing_traffic = any(row[key] == "" for key in traffic_fields)
            cargo_only_evidence = (
                brazilian_carrier and no_seats and not missing_traffic
                and passengers == 0 and cargo_distance > 0
            )

            for side, direction in ends:
                prefix = f"AEROPORTO_DE_{side}_"
                code = row[prefix + "SIGLA"].strip()
                if not code:
                    raise ValueError("Operação brasileira com identificador ausente.")
                if code not in airports:
                    airports[code] = {
                        "icao": code, "name": row[prefix + "NOME"], "uf": row[prefix + "UF"],
                        **dict.fromkeys(FIELDS, 0),
                    }
                entry = airports[code]
                entry[direction] += stages
                entry["regular" if group == "REGULAR" else "nonregular"] += stages
                entry["domestic" if domestic else "international"] += stages
                entry["passengers"] += passengers
                entry["cargo_kg"] += cargo
                entry["mail_kg"] += mail
                entry["seats"] += seats
                if no_seats:
                    entry["zero_seat_movements"] += stages
                if paid_passenger_evidence:
                    entry["passenger_movements_min"] += 1
                if cargo_only_evidence:
                    entry["cargo_mail_without_pax_movements_min"] += 1
                if missing_traffic:
                    entry["incomplete_traffic_movements"] += stages

    if sorted(months) != list(range(1, 13)):
        raise ValueError("A fonte não contém movimentos comerciais em todos os 12 meses.")
    for entry in airports.values():
        movements = entry["departures"] + entry["arrivals"]
        if movements != entry["regular"] + entry["nonregular"] or movements != entry["domestic"] + entry["international"]:
            raise ValueError("Totais de movimentos inconsistentes.")
    return {
        "metadata": {
            "schema_version": 1, "year": year, "source_revision": revision.isoformat(), "source_url": SOURCE,
            "definitions_url": DEFINITIONS, "taxi_coverage_url": RESOLUTION,
            "source_sha256": source_hash.hexdigest(), "slice_sha256": year_hash.hexdigest(),
            "airports": len(airports), "commercial_stages": commercial_stages,
            "stages_by_reference_month": dict(sorted(months.items())),
            "excluded_source_rows": dict(excluded),
            "basis": "Ano e mês de referência definidos pela ANAC a partir do início previsto do primeiro trecho. DECOLAGENS maior que zero confirma execução. Cada ponta com país BRASIL recebe a quantidade de movimentos informada para a ligação. Um trecho entre dois aeroportos brasileiros aparece uma vez em cada ponta.",
            "categories": "Grupos REGULAR e NÃO REGULAR, nas naturezas DOMÉSTICA e INTERNACIONAL declaradas pela ANAC, com operadores brasileiros ou estrangeiros. O grupo não regular pode incluir fretamento ou charter. O agregado não identifica o contrato individual.",
            "traffic": "Passageiros pagos mais gratuitos, carga paga mais gratuita e correio somados nos registros com decolagens. São volumes declarados para os pares de aeroportos. Em um aeroporto de conexão, os valores representam a associação ao trecho e podem divergir dos embarques ou desembarques locais. Campos vazios não contribuem para as somas; incomplete_traffic_movements registra quantos movimentos têm informação parcial.",
            "lower_bounds": "passenger_movements_min conta um movimento por grupo de empresa brasileira com RPK positivo. cargo_mail_without_pax_movements_min conta um por grupo brasileiro com zero assentos ofertados, nenhum passageiro registrado e carga ou correio-quilômetro positivo. Um grupo pode conter várias etapas. zero_seat_movements soma movimentos com ASSENTOS explicitamente zero e, sozinho, não comprova transporte de carga.",
            "taxi": "O art. 1º, § 3º da Resolução ANAC 191/2011 dispensa as empresas de táxi-aéreo desta declaração. Uma ausência na base não exclui operação de táxi-aéreo, fretamento ou outro movimento observado em outra fonte.",
            "identification": "ICAO, nome e UF são transcritos da edição estatística. O nome pode identificar a cidade. Designadores não identificados exigem conciliação cadastral antes da exibição.",
        },
        "airports": [airports[key] for key in sorted(airports)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="Cópia local completa de Dados_Estatisticos.csv")
    parser.add_argument("--year", type=int, default=2025)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        source = args.csv
        if source is None:
            source = Path(tmp) / "Dados_Estatisticos.csv"
            with urlopen(SOURCE, timeout=120) as response, source.open("wb") as output:
                if response.status != 200:
                    raise ValueError("O servidor retornou um arquivo incompleto.")
                for chunk in iter(lambda: response.read(1024 * 1024), b""):
                    output.write(chunk)
                length = response.headers.get("Content-Length")
                if length and output.tell() != int(length):
                    raise ValueError("Download incompleto.")
        result = aggregate(source, args.year)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=args.output.parent, delete=False) as tmp:
        json.dump(result, tmp, ensure_ascii=False, indent=2)
        tmp.write("\n")
    Path(tmp.name).replace(args.output)
    print(f"{len(result['airports'])} aeroportos; {result['metadata']['commercial_stages']} etapas.")


if __name__ == "__main__":
    main()
