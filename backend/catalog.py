import csv
import io
import json
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .domain import ROLES, RULES


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(min_length=2, max_length=20, pattern=r"^[A-Z0-9-]+$")


class Airport(Record):
    id: str = Field(pattern=r"^[A-Z0-9]{3,4}$")
    icao: str = Field(pattern=r"^[A-Z0-9]{4}$")
    iata: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    city: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=100)
    timezone: str
    state: str = Field(pattern=r"^[A-Z]{2}$")
    region: Literal["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"]
    lat: float = Field(ge=-34, le=6)
    lon: float = Field(ge=-75, le=-32)
    base: bool


class Flight(Record):
    origin: str
    dest: str
    dep: int = Field(ge=0, lt=10080)
    arr: int = Field(gt=0, le=10080)
    aircraft: Literal["E190", "A320"]
    required: dict[str, int]
    crew: list[str] = Field(default_factory=list, max_length=16)
    rotation: str = Field(min_length=1, max_length=40)
    cancelled: bool = False


class Crew(Record):
    role: Literal["Comandante", "Copiloto", "Comissário"]
    types: list[Literal["E190", "A320"]] = Field(min_length=1)
    base: str
    prev_month: int = Field(ge=0)
    prev_quarter: int = Field(ge=0)
    prev_year: int = Field(ge=0)
    prev_duty: int = Field(ge=0)
    prev_days_off: int = Field(default=0, ge=0, le=22)
    days_off: list[int]
    available_until: int = Field(gt=0, le=1440)


class Roster(Record):
    crew: list[str] = Field(max_length=16)


def port_code(ports, value):
    value = value.strip().upper()
    if value in ports:
        return value
    matches = [a["id"] for a in ports.values() if value in (a["icao"], a.get("iata"))]
    return matches[0] if len(matches) == 1 else value


def parse(kind, record, data):
    cls = {"airports": Airport, "flights": Flight, "crew": Crew, "rosters": Roster}[
        kind
    ]
    obj = dict(record)
    for key in ("required", "types", "crew", "days_off"):
        if key in obj and isinstance(obj[key], str):
            obj[key] = json.loads(obj[key])
    try:
        row = cls.model_validate(obj).model_dump()
    except ValidationError as err:
        issue = err.errors()[0]
        raise ValueError(
            f"Campo inválido: {'.'.join(map(str, issue['loc']))}. Confira o formato e os limites."
        ) from err
    if kind == "airports":
        try:
            ZoneInfo(row["timezone"])
        except (ValueError, ZoneInfoNotFoundError) as e:
            raise ValueError("Fuso IANA inválido.") from e
        if any(
            p["icao"] == row["icao"] and p["id"] != row["id"]
            for p in data["airports"].values()
        ):
            raise ValueError("ICAO já cadastrado.")
    if kind == "flights":
        for key in ("origin", "dest"):
            row[key] = port_code(data["airports"], row[key])
        if row["origin"] == row["dest"] or any(
            row[k] not in data["airports"] for k in ("origin", "dest")
        ):
            raise ValueError("Informe origem e destino distintos e cadastrados.")
        if any(
            not data["airports"][row[k]].get("timezone") for k in ("origin", "dest")
        ):
            raise ValueError("Complete o fuso dos aeroportos antes de programar o voo.")
        if row["dep"] >= row["arr"] or row["dep"] // 1440 != (row["arr"] - 1) // 1440:
            raise ValueError("Chegada deve suceder a partida no mesmo dia da operação.")
        if set(row["required"]) != set(ROLES) or any(
            n < 1 or n > 8 for n in row["required"].values()
        ):
            raise ValueError("Informe de 1 a 8 pessoas por função.")
        if any(
            row["required"][role] < n
            for role, n in RULES["operational"]["fleet_minimum"][
                row["aircraft"]
            ].items()
        ):
            raise ValueError(
                "A composição informada é inferior ao mínimo da frota fictícia para esta aeronave."
            )
    if kind == "crew":
        row["base"] = port_code(data["airports"], row["base"])
        if (
            row["base"] not in data["airports"]
            or not data["airports"][row["base"]]["base"]
        ):
            raise ValueError("Selecione uma base operacional cadastrada.")
        if (
            any(n < 0 or n > 6 for n in row["days_off"])
            or not row["prev_month"] <= row["prev_quarter"] <= row["prev_year"]
        ):
            raise ValueError("Revise os dias de folga (0–6) e os acumulados de voo.")
    if kind == "rosters" and row["id"] not in data["flights"]:
        raise ValueError("Voo não cadastrado.")
    if kind in ("flights", "rosters") and (
        len(row["crew"]) != len(set(row["crew"]))
        or set(row["crew"]) - data["crew"].keys()
    ):
        raise ValueError("Matrícula repetida ou inexistente.")
    return row


def import_rows(kind, fmt, content, data):
    try:
        raw = (
            list(csv.DictReader(io.StringIO(content.lstrip("\ufeff"))))
            if fmt == "csv"
            else json.loads(content)
        )
        if not isinstance(raw, list) or not 1 <= len(raw) <= 2000:
            raise ValueError()
    except (ValueError, csv.Error):
        raise ValueError(
            "Envie uma lista JSON ou um CSV com cabeçalho, de 1 a 2.000 linhas."
        )
    good, errors, seen = [], [], set()
    for i, r in enumerate(raw, 1):
        try:
            if not isinstance(r, dict):
                raise ValueError("Registro deve ser um objeto.")
            obj = parse(kind, r, data)
            if obj["id"] in seen:
                raise ValueError("Identificador repetido neste arquivo.")
            seen.add(obj["id"])
            good.append(obj)
            apply(kind, obj, data)
        except (TypeError, ValueError) as e:
            errors.append(dict(line=i, message=str(e)))
    return good, errors


def apply(kind, row, data):
    if kind == "rosters":
        data["flights"][row["id"]]["crew"] = row["crew"]
    else:
        data[kind][row["id"]] = row
