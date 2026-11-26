"""Recria a semana histórica a partir do VRA mensal, do TXT e do catálogo ANAC."""
import argparse
import gzip
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0,str(BACKEND.parent))
from backend.anac_week import build_week, month_url

FIRST = date(2026, 9, 21)


def airport_directory(raw):
    catalog = json.loads((BACKEND / "cobertura_2025.json").read_text("utf8"))["airports"]
    airports = {}
    for line in raw.decode("utf-8-sig").splitlines():
        if not re.match(r"^[A-Z]{2};", line):
            continue
        uf, city, name, iata, category = (v.strip() for v in line.split(";"))
        if iata in airports or not re.fullmatch("[A-Z]{3}", iata):
            raise ValueError(f"Código IATA inválido ou repetido: {iata}")
        matches = [a for a in catalog if a["iata"] == iata and a["state"] == uf]
        if len(matches) > 1:
            raise ValueError(f"Correspondência ambígua: {iata}")
        match = matches[0] if matches else {}
        region, = {a["region"] for a in catalog if a["state"] == uf}
        airports[iata] = dict(iata=iata, icao=match.get("icao"), state=uf, city=city, name=name,
                              category=category, region=region, lat=match.get("lat"), lon=match.get("lon"))
    return airports


def build(airport_file, monthly_file):
    raw = airport_file.read_bytes()
    airports = list(airport_directory(raw).values())
    month = FIRST.replace(day=1)
    with monthly_file.open("rb") as stream:
        digest = hashlib.file_digest(stream,"sha256").hexdigest()
    return build_week(FIRST, airports, hashlib.sha256(raw).hexdigest(),
                      {month:(monthly_file,month_url(month),digest)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aeroportos", type=Path)
    parser.add_argument("vra_mensal", type=Path)
    parser.add_argument("--saida", type=Path, default=BACKEND / "semana_vra.json.gz")
    args = parser.parse_args()
    bundle = build(args.aeroportos, args.vra_mensal)
    encoded = json.dumps(bundle, separators=(",", ":"), ensure_ascii=False).encode()
    args.saida.write_bytes(gzip.compress(encoded, mtime=0))
    info = bundle["info"]
    print(len(info["airports"]), "aeroportos;", info["flights"], "registros;", info["counts"],
          "aeroportos com etapas realizadas:", info["active_airports"], "rotas direcionais:", len(info["routes"]))
