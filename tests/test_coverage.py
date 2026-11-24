from backend.coverage import reference, scheduled_ports
from backend.domain import seed


def test_census_and_week_are_distinct():
    bundle = reference()
    meta = bundle["metadata"]
    rows = bundle["airports"]
    codes = {r["icao"] for r in rows}
    assert len(codes) == len(rows) == meta["total"]
    assert meta["explicit_fixed"] + meta["inferred_fixed"] == meta["fixed_wing"]
    assert meta["fixed_wing"] + meta["heli"] + meta["unclassified"] == meta["total"]
    assert len(meta["ufs"]) == 27 and meta["year"] == 2025
    assert all(row["stat"] or row["rima"] for row in rows)
    assert all(
        row["stat"] is None or row["stat"]["departures"] + row["stat"]["arrivals"] > 0
        for row in rows
    )
    assert any("charter" in row["tags"] and row["stat"] is None for row in rows)
    assert any("cargo_only" in row["tags"] for row in rows)
    assert any("taxi" in row["tags"] for row in rows)
    d = seed()
    used = scheduled_ports(d)
    assert len(used) == 14 and used < codes
    assert codes.issubset({a["icao"] for a in d["airports"].values()})
    assert sum(r["lat"] is None or r["lon"] is None for r in rows) == meta["unmapped"]
