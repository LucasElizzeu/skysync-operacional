"""Mede uma execução por configuração. Executar na raiz com python benchmark.py."""

import argparse
import json
import platform
import sys
from datetime import datetime, timezone

import ortools
from backend.coverage import reference
from backend.domain import RULES, seed
from backend.optimizer import solve
from backend.validator import validate


def measure(scale, full):
    data = seed(scale)
    events = [dict(kind="Fechamento de aeroporto", target="MAO", start=360, end=630)]
    params = dict(seconds=300, workers=1, seed=117, gap=0.05)
    solution, metrics, message = solve(
        data, events, list(data["flights"]) if full else [], params
    )
    valid = solution is not None and all(
        row["ok"] for row in validate(solution, events)
    )
    gap = (
        (metrics["objective"] - metrics["bound"]) / max(1, abs(metrics["objective"]))
        if valid
        else None
    )
    return dict(
        mode="malha completa" if full else "subgrafo impactado",
        registered_locations=len(data["airports"]),
        fixed_wing_commercial_2025=reference()["metadata"]["fixed_wing"],
        regions=len(
            {
                p["region"]
                for p in data["airports"].values()
                if p["region"] != "Não identificada"
            }
        ),
        scheduled_airports=len(
            {a for f in data["flights"].values() for a in (f["origin"], f["dest"])}
        ),
        flights=len(data["flights"]),
        crew=len(data["crew"]),
        days=7,
        valid=valid,
        reason=message,
        params=params,
        gap=gap,
        first_under_60=valid and metrics["first"] <= 60,
        quality_under_300=valid and gap <= 0.05 and metrics["total"] <= 300,
        **metrics,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="benchmark.json")
    args = parser.parse_args()
    small = measure(1, False)
    large = measure(2, False)
    full = measure(1, True)
    equal = small["valid"] and full["valid"] and small["objective"] == full["objective"]
    saving = (
        1 - small["energy_wh"] / full["energy_wh"]
        if equal and full["energy_wh"]
        else None
    )
    result = dict(
        date=datetime.now(timezone.utc).isoformat(),
        platform=platform.platform(),
        cpu=platform.processor(),
        python=sys.version.split()[0],
        ortools=ortools.__version__,
        rules=RULES["version"],
        sampling="Uma execução por configuração; RSS amostrada no início, nas soluções e no fim; energia estimada pelo tempo de CPU a 15 W.",
        runs=[small, large, full],
        same_quality=equal,
        estimated_saving=saving,
        energy_goal=saving is not None and saving >= 0.2,
    )
    with open(args.output, "w", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
