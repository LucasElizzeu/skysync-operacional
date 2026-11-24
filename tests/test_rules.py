import copy

import pytest
from backend.domain import seed
from backend.validator import validate


@pytest.fixture(scope="module")
def base():
    data = seed()
    assert all(r["ok"] for r in validate(data))
    return data


@pytest.mark.parametrize(
    "key,change",
    [
        ("composition", lambda d: d["flights"]["SS1000"]["crew"].clear()),
        ("qualification", lambda d: d["crew"]["TR001"].update(types=["A320"])),
        ("availability", lambda d: d["crew"]["TR001"].update(available_until=400)),
        ("duty", lambda d: d["flights"]["SS1001"].update(arr=1200)),
        ("flight", lambda d: d["flights"]["SS1001"].update(arr=1200)),
        (
            "landings",
            lambda d: d["flights"].update(
                {str(k): dict(d["flights"]["SS1000"], id=str(k)) for k in range(3)}
            ),
        ),
        ("work", lambda d: d["crew"]["TR001"].update(prev_duty=10500)),
        ("hours", lambda d: d["crew"]["TR001"].update(prev_month=4800)),
        ("off", lambda d: d["crew"]["TR001"].update(days_off=[0])),
        ("monthly_off", lambda d: d["crew"]["TR001"].update(prev_days_off=2)),
        ("location", lambda d: d["flights"]["SS1000"].update(origin="BEL")),
        ("overlap", lambda d: d["flights"]["SS1001"].update(dep=410)),
        ("connection", lambda d: d["flights"]["SS1001"].update(dep=460)),
        (
            "rest",
            lambda d: d["flights"].update(
                extra=dict(d["flights"]["SS1000"], id="extra", dep=1440, arr=1500),
                SS1001=dict(d["flights"]["SS1001"], arr=800),
            ),
        ),
        ("horizon", lambda d: d["flights"]["SS1001"].update(arr=10081)),
        ("event", lambda d: None),
    ],
)
def test_hard_rule(base, key, change):
    data = copy.deepcopy(base)
    change(data)
    report = validate(
        data,
        [dict(kind="Fechamento de aeroporto", target="MAO", start=360, end=690)]
        if key == "event"
        else [],
    )
    row = next(r for r in report if r["key"] == key)
    assert not row["ok"] and row["details"]
