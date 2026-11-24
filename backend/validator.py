"""Auditoria integral de uma escala, independente das variáveis e do código do CP-SAT."""

from collections import Counter, defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from .domain import EPOCH, active, stamp
from .domain import RULES as R

NAMES = {
    "composition": "Composição mínima",
    "qualification": "Habilitação por aeronave",
    "duty": "Duração da jornada",
    "flight": "Tempo de voo por jornada",
    "landings": "Pousos por jornada",
    "rest": "Repouso entre jornadas",
    "hours": "Horas acumuladas de voo",
    "work": "Horas de trabalho",
    "off": "Folgas protegidas",
    "location": "Continuidade espacial e retorno à base",
    "monthly_off": "Folgas comprovadas no mês",
    "connection": "Conexão mínima",
    "overlap": "Sobreposição de voos",
    "availability": "Disponibilidade",
    "event": "Restrições da disrupção",
    "horizon": "Janela da demonstração",
}


def validate(data, events=()):
    rows = {
        k: dict(
            key=k,
            name=v,
            ok=True,
            checks=0,
            violations=0,
            details=[],
            sample="",
            ratio=-1,
        )
        for k, v in NAMES.items()
    }

    def check(key, ok, message, severity=0):
        r = rows[key]
        r["checks"] += 1
        if severity > r["ratio"]:
            r["sample"], r["ratio"] = message, severity
        if not ok:
            r["ok"] = False
            r["violations"] += 1
            if len(r["details"]) < 25:
                r["details"].append(message)

    def limit(key, value, cap, context, unit="min"):
        check(
            key,
            value <= cap,
            f"{context} · {value} / {cap} {unit}",
            value / max(1, cap),
        )

    seqs = defaultdict(list)
    people = data["crew"]
    for f in active(data["flights"]):
        fid, dep, arr = f["id"], f["dep"], f["arr"]
        check(
            "horizon",
            0 <= dep < arr <= 7 * 1440 and dep // 1440 == (arr - 1) // 1440,
            f"{fid} · {stamp(dep)}–{stamp(arr)} · operação diurna na janela de sete dias",
        )
        for port, instant in [(f["origin"], dep), (f["dest"], arr)]:
            local = (EPOCH + timedelta(minutes=instant)).astimezone(
                ZoneInfo(data["airports"][port]["timezone"])
            )
            mins = local.hour * 60 + local.minute
            inside = (
                R["operational"]["first_departure_minutes"]
                <= mins
                <= R["operational"]["last_arrival_minutes"]
            )
            check(
                "horizon",
                inside,
                f"{fid} · {port} · {local:%H:%M} local · faixa diurna de 06h a 18h",
                int(not inside),
            )
        ids = set(f["crew"])
        counts = Counter(people[c]["role"] for c in ids if c in people)
        for role, needed in f["required"].items():
            needed = max(needed, R["operational"]["fleet_minimum"][f["aircraft"]][role])
            check(
                "composition",
                counts[role] >= needed and len(ids) == len(f["crew"]),
                f"{fid} · {counts[role]} de {needed} na função {role}",
                needed - counts[role],
            )
        for c in ids:
            ok = c in people and f["aircraft"] in people[c]["types"]
            check(
                "qualification",
                ok,
                f"{fid} · {c} · habilitação para {f['aircraft']}",
                int(not ok),
            )
            if c in people:
                seqs[c].append(f)
        for e in events:
            typ, target, start, end = e["kind"], e["target"], e["start"], e["end"]
            if typ == "Fechamento de aeroporto":
                ok = not (
                    (f["origin"] == target and start <= dep < end)
                    or (f["dest"] == target and start <= arr < end)
                )
            elif typ == "Indisponibilidade de tripulante":
                ok = target not in ids or arr <= start or dep >= end
            elif fid != target:
                continue
            elif typ == "Cancelamento":
                ok = False
            elif typ == "Atraso":
                ok = dep >= e["planned_dep"] + e["delay"]
            else:
                ok = f["aircraft"] == e["aircraft"]
            check("event", ok, f"{fid} · {typ} · {target}", int(not ok))
    for cid, flights in seqs.items():
        info = people[cid]
        flight_total = duty_total = 0
        prev = None
        last_end = None
        location = info["base"]
        days = defaultdict(list)
        for f in sorted(flights, key=lambda x: x["dep"]):
            days[f["dep"] // 1440].append(f)
        streak = 0
        last_day = -2
        for day, seq in days.items():
            first, last = seq[0], seq[-1]
            begin = first["dep"] - R["report_minutes"]
            end = max(f["arr"] for f in seq) + R["release_minutes"]
            duration = end - begin
            flown = sum(f["arr"] - f["dep"] for f in seq)
            flight_total += flown
            duty_total += duration
            who = f"{cid} · {stamp(first['dep'])[:5]}"
            limit("duty", duration, R["max_duty_minutes"], who)
            limit("flight", flown, R["max_flight_minutes"], who)
            limit("landings", len(seq), R["max_landings"], who, "pousos")
            limit(
                "availability",
                end - day * 1440,
                info["available_until"],
                who + " · término",
            )
            streak = streak + 1 if day == last_day + 1 else 1
            last_day = day
            limit(
                "off", streak, R["max_consecutive_work_days"], who, "dias consecutivos"
            )
            if last_end is not None:
                gap = begin - last_end
                check(
                    "rest",
                    gap >= R["min_rest_minutes"],
                    f"{who} · {gap} min de repouso / mínimo {R['min_rest_minutes']}",
                    -gap,
                )
            last_end = end
            for free in info["days_off"]:
                # Folga civil protegida na base, precedida pelo repouso mínimo.
                off_start = free * 1440 + R["operational"]["day_off_start_minutes"]
                lo = off_start - R["min_rest_minutes"]
                hi = off_start + R["min_day_off_minutes"]
                valid = end <= lo or begin >= hi
                check(
                    "off",
                    valid,
                    f"{who} · folga de {stamp(free * 1440)[:5]} e repouso anterior",
                    int(not valid),
                )
            for f in seq:
                check(
                    "location",
                    location == f["origin"],
                    f"{cid} · em {location}, embarque em {f['origin']} ({f['id']})",
                    int(location != f["origin"]),
                )
                if prev:
                    gap = f["dep"] - prev["arr"]
                    check(
                        "overlap",
                        gap >= 0,
                        f"{cid} · {prev['id']} / {f['id']} · intervalo {gap} min",
                        -gap,
                    )
                    check(
                        "connection",
                        gap >= R["operational"]["min_connection_minutes"],
                        f"{cid} · conexão de {gap} min / mínimo {R['operational']['min_connection_minutes']}",
                        -gap,
                    )
                location = f["dest"]
                prev = f
        check(
            "location",
            location == info["base"],
            f"{cid} · término em {location}, base {info['base']}",
            int(location != info["base"]),
        )
        for field, cap, label in [
            ("prev_month", R["max_month_flight_minutes"], "mês"),
            (
                "prev_quarter",
                R["operational"]["max_quarter_flight_minutes"],
                "trimestre",
            ),
            ("prev_year", R["max_year_flight_minutes"], "ano"),
        ]:
            limit("hours", info[field] + flight_total, cap, f"{cid} · {label}")
        limit("work", duty_total, R["max_week_duty_minutes"], f"{cid} · semana")
        limit(
            "work",
            duty_total + info["prev_duty"],
            R["max_month_duty_minutes"],
            f"{cid} · mês",
        )
    for cid, c in people.items():
        count = c.get("prev_days_off", 0) + len(set(c["days_off"]))
        check(
            "monthly_off",
            count >= R["min_month_days_off"],
            f"{cid} · {count} folgas registradas no mês / mínimo {R['min_month_days_off']}",
            -count,
        )
    for r in rows.values():
        del r["ratio"]
        if not r["checks"]:
            r["sample"] = "Sem ocorrência aplicável nesta escala."
    return list(rows.values())
