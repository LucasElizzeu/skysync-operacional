"""Reotimização de rotações fechadas sobre o subgrafo atingido."""

import copy
import time
from collections import defaultdict
from itertools import combinations

import networkx as nx
import psutil
from ortools.sat.python import cp_model

from .domain import RULES as R
from .domain import active, duties

WEIGHTS = dict(uncovered=1000000, change=100, extra=1)


def graph(data):
    g = nx.MultiDiGraph()
    g.add_nodes_from(data["airports"])
    for f in active(data["flights"]):
        g.add_edge(
            f["origin"],
            f["dest"],
            key=f["id"],
            flight=f["id"],
            window=(f["dep"], f["arr"]),
            rotation=f["rotation"],
        )
    return g


def impact(data, e):
    g = graph(data)
    edges = g.edges(keys=True, data=True)
    if e["kind"] == "Fechamento de aeroporto":
        return sorted(
            k
            for a, b, k, x in edges
            if (a == e["target"] and e["start"] <= x["window"][0] < e["end"])
            or (b == e["target"] and e["start"] <= x["window"][1] < e["end"])
        )
    if e["kind"] == "Indisponibilidade de tripulante":
        return sorted(
            k
            for _, _, k, x in edges
            if e["target"] in data["flights"][k]["crew"]
            and x["window"][0] < e["end"]
            and x["window"][1] > e["start"]
        )
    return [e["target"]] if e["target"] in data["flights"] else []


def transform(data, events, edited):
    changes = copy.deepcopy(data)
    flights = changes["flights"]
    affected = set(edited)
    for e in events:
        affected.update(impact(changes, e))
        if e["kind"] in ("Cancelamento", "Troca de aeronave", "Atraso"):
            f = flights[e["target"]]
            if e["kind"] == "Cancelamento":
                f["cancelled"] = True
                f["crew"] = []
            elif e["kind"] == "Troca de aeronave":
                f["aircraft"] = e["aircraft"]
                minimum = R["operational"]["fleet_minimum"][f["aircraft"]]
                f["required"] = {
                    role: max(n, f["required"].get(role, 0))
                    for role, n in minimum.items()
                }
            else:
                diff = max(0, e["planned_dep"] + e["delay"] - f["dep"])
                f["dep"] += diff
                f["arr"] += diff
    rotations = {flights[i]["rotation"] for i in affected if i in flights}
    g = graph(changes)
    subgraph = g.edge_subgraph(
        [
            (a, b, k)
            for a, b, k, x in g.edges(keys=True, data=True)
            if x["rotation"] in rotations
        ]
    )
    groups = defaultdict(list)
    for _, _, key in subgraph.edges(keys=True):
        groups[flights[key]["rotation"]].append(flights[key])
    for seq in groups.values():
        seq.sort(key=lambda f: data["flights"][f["id"]]["dep"])
        previous = None
        for f in seq:
            duration = f["arr"] - f["dep"]
            dep = max(
                f["dep"],
                previous + R["operational"]["min_connection_minutes"]
                if previous is not None
                else f["dep"],
            )
            for _ in range(len(events) + 1):
                before = dep
                for e in events:
                    if e["kind"] != "Fechamento de aeroporto":
                        continue
                    if f["origin"] == e["target"] and e["start"] <= dep < e["end"]:
                        dep = e["end"]
                    if (
                        f["dest"] == e["target"]
                        and e["start"] <= dep + duration < e["end"]
                    ):
                        dep = e["end"] - duration
                if before == dep:
                    break
            f["dep"], f["arr"] = dep, dep + duration
            previous = f["arr"]
    return changes, groups


def affected_legs(data, event):
    direct = set(impact(data, event))
    if not direct:
        return []
    updated, groups = transform(data, [event], [])
    affected = []
    for fid, f in data["flights"].items():
        if (
            fid in direct
            or updated["flights"][fid] != f
            or (
                event["kind"] == "Indisponibilidade de tripulante"
                and f["rotation"] in groups
            )
        ):
            a, b = data["airports"][f["origin"]], data["airports"][f["dest"]]
            affected.append(
                dict(
                    id=fid,
                    origin=a["id"],
                    dest=b["id"],
                    origin_state=a["state"],
                    dest_state=b["state"],
                    origin_region=a["region"],
                    dest_region=b["region"],
                    scope="Direto" if fid in direct else "Em conexão",
                )
            )
    return sorted(affected, key=lambda row: row["id"])


def catalog_available(person, seq, start, end, day):
    if (any(f["aircraft"] not in person["types"] for f in seq)
            or end - day * 1440 > person["available_until"]):
        return False
    free_at = R["operational"]["day_off_start_minutes"]
    return not any(start < (d+1)*1440 + free_at and end > d*1440 + free_at - R["min_rest_minutes"]
                   for d in person["days_off"])


def solve(data, events, edited, params, *, available=None):
    started = time.perf_counter()
    cpu = time.process_time()
    process = psutil.Process()
    rss = [process.memory_info().rss]
    candidate, groups = transform(data, events, edited)
    people = candidate["crew"]
    model = cp_model.CpModel()
    fixed = [f for f in active(candidate["flights"]) if f["rotation"] not in groups]
    choices = defaultdict(list)
    penalties = []
    for group, seq in groups.items():
        start = seq[0]["dep"] - R["report_minutes"]
        end = seq[-1]["arr"] + R["release_minutes"]
        day = seq[0]["dep"] // 1440
        span = end - start
        fly = sum(f["arr"] - f["dep"] for f in seq)
        missed = model.new_bool_var("sem_" + group)
        penalties.append(WEIGHTS["uncovered"] * len(seq) * missed)
        closed = all(a["dest"] == b["origin"] for a, b in zip(seq, seq[1:]))
        if (
            not closed
            or span > R["max_duty_minutes"]
            or fly > R["max_flight_minutes"]
            or len(seq) > R["max_landings"]
        ):
            model.add(missed == 1)
        required = {
            r: max(f["required"].get(r, 0) for f in seq)
            for r in set().union(*(f["required"] for f in seq))
        }
        for role, count in required.items():
            eligible = []
            for cid, c in people.items():
                if (
                    c["role"] != role
                    or c["base"] != seq[0]["origin"]
                    or c["base"] != seq[-1]["dest"]
                ):
                    continue
                if available is not None:
                    eligible_now = available(cid, start, end)
                else:
                    eligible_now = catalog_available(c, seq, start, end, day)
                if not eligible_now:
                    continue
                if any(
                    e["kind"] == "Indisponibilidade de tripulante"
                    and e["target"] == cid
                    and any(f["dep"] < e["end"] and f["arr"] > e["start"] for f in seq)
                    for e in events
                ):
                    continue
                roster = duties(fixed, cid)
                if day in roster or any(
                    start < fs[-1]["arr"] + R["release_minutes"] + R["min_rest_minutes"]
                    and end + R["min_rest_minutes"] > fs[0]["dep"] - R["report_minutes"]
                    for fs in roster.values()
                ):
                    continue
                x = model.new_bool_var(f"{group}_{cid}")
                eligible.append(x)
                choices[cid].append((group, x, day, start, end, fly))
                change = sum(cid not in data["flights"][f["id"]]["crew"] for f in seq)
                penalties.append((WEIGHTS["change"] * change + c.get("assignment_penalty", 0)) * x)
            model.add(sum(eligible) == count * (1 - missed))
    for cid, options in choices.items():
        c = people[cid]
        fixed_duties = duties(fixed, cid)
        fixed_flight = sum(
            f["arr"] - f["dep"] for seq in fixed_duties.values() for f in seq
        )
        fixed_work = sum(
            seq[-1]["arr"] - seq[0]["dep"] + R["report_minutes"] + R["release_minutes"]
            for seq in fixed_duties.values()
        )
        new_flight = sum(x * fly for _, x, _, _, _, fly in options)
        new_work = sum(x * (end - start) for _, x, _, start, end, _ in options)
        for field, cap in [
            ("prev_month", R["max_month_flight_minutes"]),
            ("prev_quarter", R["operational"]["max_quarter_flight_minutes"]),
            ("prev_year", R["max_year_flight_minutes"]),
        ]:
            if field in c:
                model.add(c[field] + fixed_flight + new_flight <= cap)
        model.add(
            fixed_work + new_work
            <= min(
                R["max_week_duty_minutes"], R["max_month_duty_minutes"] - c.get("prev_duty", 0)
            )
        )
        for a, b in combinations(options, 2):
            if a[2] == b[2] or (
                a[3] < b[4] + R["min_rest_minutes"]
                and a[4] + R["min_rest_minutes"] > b[3]
            ):
                model.add(a[1] + b[1] <= 1)
        model.add(
            sum(o[1] for o in options) + len(fixed_duties)
            <= R["max_consecutive_work_days"]
        )
        baseline = sum(
            f["arr"] - f["dep"] for f in active(data["flights"]) if cid in f["crew"]
        )
        extra = model.new_int_var(0, 7 * 1440, "extra_" + cid)
        model.add(extra >= fixed_flight + new_flight - baseline)
        penalties.append(WEIGHTS["extra"] * extra)
    model.minimize(sum(penalties))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = params["seconds"]
    solver.parameters.num_search_workers = params["workers"]
    solver.parameters.random_seed = params["seed"]
    solver.parameters.relative_gap_limit = params["gap"]

    class First(cp_model.CpSolverSolutionCallback):
        first = None

        def on_solution_callback(self):
            if self.first is None:
                self.first = time.perf_counter() - started
            rss.append(process.memory_info().rss)

    cb = First()
    status = solver.solve(model, cb)
    ok = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    elapsed = time.perf_counter() - started
    cpu_seconds = time.process_time() - cpu
    metrics = dict(
        first=cb.first,
        total=elapsed,
        cpu=cpu_seconds,
        memory=max(*rss, process.memory_info().rss) / 1048576,
        energy_wh=cpu_seconds * 15 / 3600,
        power_w=15,
        solver=solver.status_name(status),
        objective=solver.objective_value if ok else None,
        bound=solver.best_objective_bound if ok else None,
        rotations=len(groups),
        edges=sum(map(len, groups.values())),
        cache=False,
    )
    if (
        not ok
        or status == cp_model.FEASIBLE
        and solver.wall_time >= params["seconds"] * 0.98
    ):
        return (
            None,
            metrics,
            "Tempo limite atingido."
            if status != cp_model.INFEASIBLE
            else "As restrições de jornada e disponibilidade impedem uma combinação viável.",
        )
    for group, seq in groups.items():
        ids = sorted(
            cid
            for cid, opts in choices.items()
            if any(g == group and solver.value(x) for g, x, *_ in opts)
        )
        for f in seq:
            f["crew"] = ids[:]
    return candidate, metrics, ""
