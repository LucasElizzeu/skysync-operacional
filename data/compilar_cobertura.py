"""Une evidências oficiais por ICAO, sem somar volumes de bases sobrepostas."""

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "backend"
PUBLIC = ROOT / "web" / "public"
STATE_REGIONS = {
    **dict.fromkeys("AC AM AP PA RO RR TO".split(), "Norte"),
    **dict.fromkeys("AL BA CE MA PB PE PI RN SE".split(), "Nordeste"),
    **dict.fromkeys("DF GO MS MT".split(), "Centro-Oeste"),
    **dict.fromkeys("ES MG RJ SP".split(), "Sudeste"),
    **dict.fromkeys("PR RS SC".split(), "Sul"),
}
POINTS_OPEN = '<g id="observados-2025" fill="#a6c8d1" opacity=".87">'


def read(name):
    return json.loads((BASE / name).read_text(encoding="utf-8"))


def collection(data):
    rows = data["airports"]
    return {r["icao"]: r for r in rows} if isinstance(rows, list) else rows


def tags_for(s, r, ambiguous):
    tags = set()
    typ = (r or {}).get("categories", {})
    if (s or {}).get("regular", 0) or typ.get("regular", 0):
        tags.add("regular")
    if (s or {}).get("nonregular", 0) or any(
        typ.get(x, 0) for x in ("charter", "air_taxi", "extra")
    ):
        tags.add("nonregular")
    if (s or {}).get("cargo_kg", 0) + (s or {}).get("mail_kg", 0) > 0 or typ.get(
        "dedicated_cargo", 0
    ):
        tags.add("cargo")
    if typ.get("charter", 0):
        tags.add("charter")
    if typ.get("air_taxi", 0):
        tags.add("taxi")
    # Exclusividade refere-se às evidências classificáveis do ano, nunca ao contrato de cada voo.
    if (
        "cargo" in tags
        and not ambiguous
        and (
            not s
            or (
                s["passengers"] == 0
                and s.get("incomplete_traffic_movements", 0) == 0
                and s["cargo_kg"] + s["mail_kg"] > 0
            )
        )
        and (not r or r["only_dedicated_cargo"])
    ):
        tags.add("cargo_only")
    if r and r["only_charter"] and not ambiguous and not s:
        tags.add("charter_only")
    return sorted(tags)


def facility_for(entry):
    if entry.get("facility_type") in ("aeroporto", "heliponto", "helideque", "misto"):
        return {
            "aeroporto": "Asa fixa",
            "heliponto": "Heliponto",
            "helideque": "Helideque",
            "misto": "Misto, com asa fixa",
        }[entry["facility_type"]]
    k = entry.get("kind", "")
    if k in ("Público", "Privado", "Excluído do cadastro público"):
        return "Asa fixa"
    return k if k in ("Heliponto", "Helideque") else "Tipo a confirmar"


def merge_locations(rows, ambiguous):
    from collections import defaultdict

    groups = defaultdict(list)
    for row in rows:
        groups[row["ciad"] or row["icao"]].append(row)
    result = []
    for group in groups.values():
        ranked = sorted(
            group,
            key=lambda r: (
                r["directory_source"]
                not in ("publicos", "privados", "helipontos", "helidecks"),
                r["facility"] == "Tipo a confirmar",
                not r["iata"],
                r["icao"],
            ),
        )
        current = ranked[0].copy()
        current["aliases"] = sorted(
            r["icao"] for r in group if r["icao"] != current["icao"]
        )
        stats = [r["stat"] for r in group if r["stat"]]
        reports = [r["rima"] for r in group if r["rima"]]
        if stats:
            stat = stats[0].copy()
            for k, v in stat.items():
                if isinstance(v, (int, float)):
                    stat[k] = sum(r.get(k, 0) for r in stats)
            current["stat"] = stat
        if reports:
            categories = Counter()
            for record in reports:
                categories.update(record["categories"])
            current["rima"] = dict(
                categories=dict(categories),
                first_date=min(r["first_date"] for r in reports),
                last_date=max(r["last_date"] for r in reports),
                only_dedicated_cargo=all(r["only_dedicated_cargo"] for r in reports),
                only_charter=all(r["only_charter"] for r in reports),
                **{
                    key: sum(r[key] for r in reports)
                    for key in ("reported", "counterpart", "counterpart_domestic")
                },
            )
        uncertain = sum(ambiguous.get(r["icao"], 0) for r in group)
        current["tags"] = tags_for(current["stat"], current["rima"], uncertain)
        if not current["iata"]:
            current["iata"] = next((r["iata"] for r in ranked if r["iata"]), None)
        result.append(current)
    return sorted(result, key=lambda r: r["icao"])


def make():
    directory_data = read("airfield_directory.json")
    stat_data = read("commercial_ops.json")
    rima_data = read("charter_ops.json")
    directory = collection(directory_data)
    stat = collection(stat_data)
    rima = collection(rima_data)
    ambiguous = rima_data.get("ambiguous_n", {})
    duplicate_ids = set(directory_data["metadata"].get("ambiguous_codes", {}))
    airports = []
    pending = []
    for code in sorted(set(stat) | set(rima)):
        s, r = stat.get(code), rima.get(code)
        match = directory.get(code, {})
        if (
            (match.get("historical_conflict") or code in duplicate_ids)
            and not s
            and not (r and r["reported"])
        ):
            pending.append(
                dict(
                    code=code,
                    reason="Divergência de vigência ou de identificação física",
                    mentions=r["counterpart"] if r else 0,
                )
            )
            continue
        if code in duplicate_ids:
            match = {}
        national = bool(s or match or (r and r["reported"]))
        if not national:
            if r and (r["counterpart_domestic"] or code in duplicate_ids):
                pending.append(
                    dict(
                        code=code,
                        reason="Contraparte doméstica sem identificação brasileira unívoca no cadastro",
                        mentions=r["counterpart"],
                    )
                )
            continue
        uf = match.get("uf") or (s or {}).get("uf") or "ND"
        if uf not in STATE_REGIONS:
            uf = "ND"
        item = dict(
            icao=code,
            ciad=match.get("ciad"),
            iata=match.get("iata"),
            name=match.get("name") or (s or {}).get("name") or code,
            city=match.get("city") or (s or {}).get("city") or "Não identificado",
            state=uf,
            region=STATE_REGIONS.get(uf, "Não identificada"),
            lat=match.get("lat"),
            lon=match.get("lon"),
            timezone=match.get("timezone"),
            facility=facility_for(match),
            directory_source=match.get("source"),
            tags=tags_for(s, r, ambiguous.get(code, 0)),
            stat=s,
            rima=(
                {
                    k: r[k]
                    for k in (
                        "reported",
                        "counterpart",
                        "counterpart_domestic",
                        "categories",
                        "only_charter",
                        "only_dedicated_cargo",
                        "first_date",
                        "last_date",
                    )
                }
                if r
                else None
            ),
        )
        airports.append(item)
    identified_codes = len(airports)
    airports = merge_locations(airports, ambiguous)
    aliases_by_ciad = {}
    for code, entry in directory.items():
        if (
            entry.get("ciad")
            and code not in duplicate_ids
            and not entry.get("historical_conflict")
        ):
            aliases_by_ciad.setdefault(entry["ciad"], set()).add(code)
    for row in airports:
        row["observed_codes"] = [row["icao"], *row["aliases"]]
        canonical=directory.get(row["icao"],{}).get("canonical_icao")
        if canonical and row["ciad"] and directory.get(canonical,{}).get("ciad")==row["ciad"]:
            row["icao"]=canonical
            row["iata"]=directory[canonical].get("iata") or row["iata"]
        row["aliases"] = sorted(
            (set(row["observed_codes"]) | aliases_by_ciad.get(row["ciad"], set()))
            - {row["icao"]}
        )
        explicit = bool(
            row["stat"]
            or any(
                k != "air_taxi" and n > 0
                for k, n in (row["rima"] or {}).get("categories", {}).items()
            )
        )
        row["evidence"] = "direct" if explicit else "taxi_indication"
        row["tags"].append(row["evidence"])
    facilities = Counter(x["facility"] for x in airports)
    summary = dict(
        period="01/01/2025 a 31/12/2025",
        year=2025,
        total=len(airports),
        identified_codes=identified_codes,
        explicit_fixed=sum(
            r["evidence"] == "direct"
            and r["facility"] in ("Asa fixa", "Misto, com asa fixa")
            for r in airports
        ),
        inferred_fixed=sum(
            r["evidence"] == "taxi_indication"
            and r["facility"] in ("Asa fixa", "Misto, com asa fixa")
            for r in airports
        ),
        reporters=len(rima_data["reporter_codes"]),
        ambiguous_n_rows=rima_data["diagnostics"]["ambiguous_n_rows"],
        invalid_domestic_identifiers=len(
            rima_data.get("unresolved_domestic_identifiers", {})
        ),
        fixed_wing=facilities["Asa fixa"] + facilities["Misto, com asa fixa"],
        heli=facilities["Heliponto"] + facilities["Helideque"],
        unclassified=facilities["Tipo a confirmar"],
        unmapped=sum(x["lat"] is None or x["lon"] is None for x in airports),
        unresolved=len(pending),
        facilities=sorted(facilities),
        ufs=[
            dict(uf=uf, region=STATE_REGIONS[uf])
            for uf in sorted({x["state"] for x in airports} & STATE_REGIONS.keys())
        ],
        tag_counts=dict(Counter(t for x in airports for t in x["tags"])),
        notes=[
            "Operação de referência em 2025, segundo a competência da ANAC nas etapas e a data de movimento no RIMA. Indicativos do mesmo local são agrupados quando há CIAD comum confirmado. As contagens de etapas e de menções no RIMA são apresentadas separadamente.",
            "O cadastro físico identifica localização e tipo. Sua presença isolada não comprova operação comercial. A associação usa cadastros disponíveis em novembro de 2026; mudanças de indicativo, instalações móveis e registros sem coordenadas podem impedir a localização.",
            "A base estatística cobre as etapas informadas pelas empresas brasileiras e estrangeiras de transporte aéreo. A declaração estatística dispensa o segmento de táxi-aéreo. Voos não regulares podem ter naturezas distintas.",
            "O RIMA complementa a base com movimentos de aeroportos informantes e suas contrapartes. Fretamento exige código de serviço específico. Para táxi-aéreo, o cruzamento com o RAB do mês reduz a ambiguidade da categoria de aviação executiva. Esses dados não identificam o contrato de cada voo.",
            "Fretamentos entre aeródromos fora do universo informante podem não aparecer. Indicativos domésticos sem correspondência inequívoca e serviços de natureza incerta ficam fora da contagem confirmada. O cadastro representa a cobertura observável das fontes oficiais.",
            "O filtro de carga exclusiva considera carga ou correio registrados, ausência de passageiros nas etapas e, quando houver RIMA, serviço exclusivamente cargueiro ou postal dedicado. O filtro de fretamento exclusivo exige somente códigos específicos no RIMA e ausência de outras etapas de natureza indeterminada. Casos com aviação executiva ambígua não recebem rótulo de exclusividade.",
        ],
        sources=[
            dict(
                title="ANAC · Dados Estatísticos do Transporte Aéreo",
                url=stat_data["metadata"]["definitions_url"],
            ),
            dict(
                title="ANAC · Dados Estatísticos, arquivo de etapas",
                url=stat_data["metadata"]["source_url"],
            ),
            dict(
                title="ANAC · Abrangência da declaração estatística",
                url=stat_data["metadata"]["taxi_coverage_url"],
            ),
            dict(
                title="ANAC · Cadastro de aeródromos públicos",
                url=directory_data["metadata"]["sources"]["publicos"]["url"],
            ),
            dict(
                title="ANAC · Dados de movimentos aeroportuários de 2025",
                url=rima_data["sources"]["rima"],
            ),
            dict(
                title="DECEA · Base AIXM de aeródromos e helipontos",
                url=directory_data["metadata"]["sources"]["aixm"]["url"],
            ),
            dict(
                title="ANAC · Registro Aeronáutico Brasileiro",
                url=rima_data["sources"]["rab"],
            ),
            dict(
                title="ANAC · Metadados de movimentação aeroportuária (RIMA)",
                url="https://www.gov.br/anac/pt-br/acesso-a-informacao/dados-abertos/areas-de-atuacao/operador-aeroportuario/dados-de-movimentacao-aeroportuaria/metadados-operador-aeroportuario-dados-de-movimentacao-aeroportuaria",
            ),
        ],
    )
    return dict(metadata=summary, airports=airports, pending=pending)


def graphics(data):
    points = []
    for row in data["airports"]:
        if row["lat"] is not None and row["lon"] is not None:
            x, y = 722 + 8.2 * row["lon"], 50 - 7.8 * row["lat"]
            points.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r=".95"/>')
    layer = POINTS_OPEN + "".join(points) + "</g>"
    path = PUBLIC / "pontos-comerciais.svg"
    path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 560 330">'
        + layer
        + "</svg>",
        encoding="utf-8",
    )
    login = PUBLIC / "malha-brasileira.svg"
    svg = re.sub(
        r'<g id="observados-2025"[^>]*>.*?</g>\n?',
        "",
        login.read_text(encoding="utf-8"),
        flags=re.S,
    )
    key = '<g fill="none" stroke="#72a9b7"'
    if key not in svg:
        raise ValueError("O mapa de referência não tem a camada de rotas esperada.")
    svg = svg.replace(key, layer + "\n" + key, 1)
    svg = re.sub(
        r'<desc id="descricao">.*?</desc>',
        '<desc id="descricao">Locais com evidência de operação comercial em 2025. As rotas destacam a programação fictícia da semana, incluindo Manaus, Belém e São Luís.</desc>',
        svg,
        flags=re.S,
    )
    login.write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    data = make()
    (BASE / "cobertura_2025.json").write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    graphics(data)
    print(
        json.dumps(
            {
                k: v
                for k, v in data["metadata"].items()
                if k not in ("notes", "sources", "ufs")
            },
            ensure_ascii=False,
        )
    )
