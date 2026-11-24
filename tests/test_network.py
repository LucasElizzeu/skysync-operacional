import networkx as nx
import pytest
from backend.domain import compare, seed
from backend.optimizer import affected_legs, graph, solve
from backend.validator import validate

PARAMS = dict(seconds=60, workers=1, seed=117, gap=0)


def test_five_regions_and_connections():
    data = seed()
    ports = data["airports"]
    assert set(
        p["region"] for p in ports.values() if p["region"] != "Não identificada"
    ) == {
        "Norte",
        "Nordeste",
        "Centro-Oeste",
        "Sudeste",
        "Sul",
    }
    g = graph(data)
    assert isinstance(g, nx.MultiDiGraph) and nx.is_strongly_connected(
        g.edge_subgraph(g.edges(keys=True))
    )
    assert (
        len({a for edge in g.edges() for a in edge}) == 14
        and g.number_of_edges() == 259
        and len(data["crew"]) == 192
    )
    assert g.number_of_edges("MAO", "BEL") == 7
    event = dict(kind="Fechamento de aeroporto", target="MAO", start=360, end=630)
    legs = affected_legs(data, event)
    assert any(
        f["origin_state"] != f["dest_state"] and f["scope"] == "Direto" for f in legs
    )
    assert any(
        f["origin_region"] != f["dest_region"]
        and f["scope"] == "Em conexão"
        and "MAO" not in (f["origin"], f["dest"])
        for f in legs
    )
    proposed, metrics, _ = solve(data, [event], [], PARAMS)
    assert all(r["ok"] for r in validate(proposed, [event]))
    delta = compare(data, proposed)
    assert delta["moved"] > 0 and delta["after"]["uncovered"] == 0
    assert {x["id"] for x in delta["changes"]} == {x["id"] for x in legs}


@pytest.mark.parametrize(
    "event",
    [
        dict(
            kind="Indisponibilidade de tripulante", target="TR001", start=360, end=850
        ),
        dict(
            kind="Troca de aeronave",
            target="SS1000",
            start=360,
            end=630,
            aircraft="A320",
        ),
        dict(
            kind="Atraso",
            target="SS1000",
            start=360,
            end=630,
            delay=60,
            planned_dep=390,
        ),
        dict(kind="Cancelamento", target="SS1000", start=360, end=630),
    ],
)
def test_other_disruptions(event):
    data = seed()
    candidate, _, _ = solve(data, [event], [], PARAMS)
    report = validate(candidate, [event])
    if event["kind"] == "Cancelamento":
        assert candidate["flights"]["SS1000"]["cancelled"]
        assert not all(r["ok"] for r in report)  # a rotação aberta requer intervenção.
    else:
        assert all(r["ok"] for r in report)
