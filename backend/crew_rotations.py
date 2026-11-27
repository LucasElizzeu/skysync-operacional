"""Rotações candidatas e alocação semanal da proposta histórica."""
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from .domain import RULES

COMPOSITION = {"Comandante": 1, "Copiloto": 1, "Tripulante de Cabine": 4}
DAY = 1440


@dataclass(frozen=True, slots=True)
class Rotation:
    base: str
    company: str
    report: int
    release: int
    ids: tuple

    @property
    def duration(self):
        return self.release - self.report


@dataclass(slots=True)
class Member:
    id: str
    reserve: bool
    shifts: list = field(default_factory=list)
    minutes: int = 0
    blocked: tuple = ()
    day_offset: int = 0
    absent_legs: frozenset = frozenset()

    def available(self, rotation):
        rest = RULES["min_rest_minutes"]
        return (len(self.shifts) < 5 and self.minutes+rotation.duration <= RULES["max_week_duty_minutes"]
                and self.absent_legs.isdisjoint(rotation.ids)
                and not any(rotation.report < b and rotation.release > a for a,b in self.blocked)
                and all((a+self.day_offset)//DAY != (rotation.report+self.day_offset)//DAY and
                        (b+rest <= rotation.report or rotation.release+rest <= a) for a,b in self.shifts))


def candidates(flights, eligible, start, end):
    # O VRA da semana tem precisão de minuto, em horário de Brasília.
    epoch = datetime.combine(start, time.min)
    minute = timedelta(minutes=1)
    legs = []
    for f in flights:
        dep, arr = f["dep"], f["arr"]
        if dep and arr and start <= dep.date() <= arr.date() <= end and dep < arr and f["origin"] != f["dest"]:
            legs.append((int((dep-epoch)//minute), int((arr-epoch)//minute), f["id"], f["company"], f["origin"], f["dest"]))
    legs.sort()
    routes = defaultdict(list)
    for leg in legs:
        _, _, _, company, origin, dest = leg
        routes[company,origin].append(leg)
        routes[company,origin,dest].append(leg)
    times = {k:[leg[0] for leg in seq] for k,seq in routes.items()}
    connection = RULES["operational"]["min_connection_minutes"]
    rotations = []
    def extend(ids, latest, flying, length):
        dep, arr, cid, company, origin, dest = latest
        ids = ids + (cid,)
        if len(ids) == length:
            rotations.append(Rotation(base, company, report, arr+RULES["release_minutes"], ids))
            return
        key = (company,dest,base) if len(ids)+1 == length else (company,dest)
        if key not in routes:
            return
        seq = routes[key]
        for i in range(bisect_left(times[key], arr+connection), len(seq)):
            nxt = seq[i]
            if nxt[0] >= deadline or len(rotations) >= limit:
                break
            flown = flying+nxt[1]-nxt[0]
            if nxt[1]<=deadline and flown<=RULES["max_flight_minutes"]:
                extend(ids, nxt, flown, length)
    for leg in legs:
        dep, arr, _, company, base, _ = leg
        if (base, company) not in eligible:
            continue
        report = dep-RULES["report_minutes"]
        deadline = report+RULES["max_duty_minutes"]-RULES["release_minutes"]
        if arr<deadline and arr-dep<=RULES["max_flight_minutes"]:
            for length in range(2,RULES["max_landings"]+1):
                # Limita alternativas por partida e tamanho para as bases de maior tráfego.
                limit = len(rotations)+4
                extend((),leg,arr-dep,length)
    return rotations


def distribute(people, rotations, priority, calendar):
    pools = defaultdict(lambda: defaultdict(list))
    for p in people:
        shifts,blocks,offset,absent_legs = calendar.get(p["id"],((),(),0,()))
        pools[p["base"],p["company"]][p["role"]].append(Member(p["id"],p["status"]=="Reserva",
            list(shifts),sum(b-a for a,b in shifts),blocks,offset,frozenset(absent_legs)))
    assigned, starts = {}, {}
    for r in sorted(rotations,key=priority):
        if any(fid in assigned for fid in r.ids):
            continue
        team = []
        for role, count in COMPOSITION.items():
            choices = [p for p in pools[r.base,r.company][role] if p.available(r)]
            if len(choices)<count:
                break
            choices.sort(key=lambda p:(len(p.shifts),p.reserve,p.minutes,p.id))
            team.extend(choices[:count])
        else:
            crew = [p.id for p in team]
            for fid in r.ids:
                assigned[fid] = crew
                starts[fid] = r.ids[0]
            for p in team:
                p.shifts.append((r.report,r.release))
                p.minutes += r.duration
    return assigned,starts


def weekly_capacity(people):
    by_operator_base = defaultdict(Counter)
    for p in people:
        if p["company"]:
            by_operator_base[p["base"],p["company"]][p["role"]] += 1
    return {key: min(5 * roles[role] // seats if roles[role] >= seats else 0
                      for role, seats in COMPOSITION.items())
            for key, roles in by_operator_base.items()}


def plan(people, flights, start, end, calendar=None):
    capacity = weekly_capacity(people)
    eligible = {key for key, shifts in capacity.items() if shifts}
    if not eligible:
        return {}, {}
    rotations = candidates(flights,eligible,start,end)
    orders = (
        lambda r:(-len(r.ids),r.duration,r.report,r.ids),
        lambda r:(-len(r.ids),r.release,r.duration,r.ids),
        lambda r:(r.report//DAY,-len(r.ids),r.duration,r.report,r.ids),
        lambda r:(r.report//DAY,-len(r.ids),r.release,r.duration,r.ids),
        lambda r:(r.report,-len(r.ids),r.duration,r.ids),
    )
    def score(result):
        assigned,_ = result
        return len(assigned),len({p for crew in assigned.values() for p in crew})
    return max((distribute(people,rotations,order,calendar or {}) for order in orders),key=score)
