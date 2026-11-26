import { useState } from "react";
import {
  CheckCheck,
  ChevronRight,
  CalendarDays,
  MapPin,
  Plane,
  Waypoints,
  CircleX,
} from "lucide-react";
import { Feedback, Pager, Table, useData, type Rec } from "./shared";

export function period(start?: string) {
  if (!start) return "…";
  const end = new Date(start + "T00:00:00Z");
  end.setUTCDate(end.getUTCDate() + 6);
  return dateBR(start) + " a " + dateBR(end.toISOString());
}
export const fmt = (n: number) => n.toLocaleString("pt-BR");
const regions = ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"];
const hubs = ["MAO", "BEL", "BSB", "REC", "GRU", "POA"];
const fold = (s: string) =>
  s
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toUpperCase();
const dateBR = (s: string) => s.slice(0, 10).split("-").reverse().join("/");
const moment = (s: string | null) =>
  s ? dateBR(s).slice(0, 5) + " " + s.slice(11, 16) : "—";

export function WeekMap({
  info,
  airport = "",
}: {
  info: Rec;
  airport?: string;
}) {
  const pts = new Map<string, number[]>();
  info.airports.forEach((a: Rec) => {
    if (Number.isFinite(a.lon) && Number.isFinite(a.lat))
      pts.set(a.iata, [722 + 8.2 * a.lon, 50 - 7.8 * a.lat]);
  });
  const seen = new Set<string>();
  const routes = (
    airport
      ? info.routes.filter(
          (r: Rec) => r.origin === airport || r.dest === airport,
        )
      : [
          ...hubs.map((h) => info.routes.find((r: Rec) => r.origin === h)),
          ...info.routes.slice(0, 40),
        ]
  ).filter((r: Rec | undefined) => {
    if (!r) return false;
    const key = [r.origin, r.dest].sort().join("-");
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  return (
    <svg
      className="route-map history-map"
      viewBox="0 0 560 330"
      role="img"
      aria-label={
        airport
          ? "Rotas realizadas de ou para " + airport
          : "Aeroportos do cadastro e seleção de ligações realizadas nas cinco regiões"
      }
    >
      <image href="/brasil-contorno.svg" width="560" height="330" />
      {routes.map((r: Rec) => {
        const a = pts.get(r.origin),
          b = pts.get(r.dest);
        if (!a || !b) return null;
        const cx = (a[0] + b[0]) / 2 + (b[1] - a[1]) * 0.12,
          cy = (a[1] + b[1]) / 2 - (b[0] - a[0]) * 0.12;
        return (
          <path
            key={r.origin + r.dest}
            d={`M${a[0]},${a[1]} Q${cx},${cy} ${b[0]},${b[1]}`}
            stroke="#75dac8"
            strokeOpacity=".72"
            fill="none"
            strokeWidth="1.1"
          />
        );
      })}
      {info.airports.map((a: Rec) => {
        const point = pts.get(a.iata);
        if (!point) return null;
        const [x, y] = point,
          named = airport ? a.iata === airport : hubs.includes(a.iata);
        return (
          <g key={a.iata}>
            <title>
              {a.iata} · {a.city} · {a.movements} chegadas e partidas realizadas
            </title>
            <circle
              cx={x}
              cy={y}
              r={named ? 3.9 : 2.1}
              fill={a.movements ? "#a8f6de" : "#172f40"}
              stroke={a.movements ? "#173e48" : "#c4d2d8"}
              strokeWidth="1"
            />
            {named && (
              <text
                x={x + 6}
                y={y - 6}
                paintOrder="stroke"
                stroke="#163142"
                strokeWidth="3"
                fill="#fff"
                fontWeight="bold"
                fontSize="12"
              >
                {a.iata}
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

function Source({ info }: { info: Rec }) {
  return (
    <p className="vra-source">
      Etapas com origem e destino no cadastro. A semana segue a partida prevista
      ou, quando ausente, a partida realizada. Horários de Brasília.{" "}
      {(info.sources ?? [{url:info.source,updated:info.updated}]).map((s:Rec) =>
        <span key={s.url}><a href={s.url}>Arquivo da ANAC{s.month ? " · " + s.month : ""} · {dateBR(s.updated)}</a>{" "}</span>)}
      {info.sync?.checked && <><br />Última consulta à ANAC em {new Date(info.sync.checked).toLocaleDateString("pt-BR",{timeZone:"America/Manaus"})}.
        {info.sync.status === "aguardando_anac" && " Aguardando os dados da semana de " + period(info.sync.next_week) + "."}
        {info.sync.status === "falha" && " A atualização será tentada novamente."}</>}
    </p>
  );
}

export function Overview({ d, go }: { d: Rec; go: (p: string) => void }) {
  const info = d.vra;
  const stats = [
    [Plane, fmt(info.counts.REALIZADO ?? 0), "Etapas realizadas"],
    [CircleX, fmt(info.counts.CANCELADO ?? 0), "Etapas canceladas"],
    [MapPin, fmt(info.active_airports), "Aeroportos com voos realizados"],
    [Waypoints, fmt(info.routes.length), "Trechos direcionais realizados"],
  ] as const;
  return (
    <>
      <div className="kpi-grid">
        {stats.map(([Icon, v, label]) => (
          <div className="kpi" key={label}>
            <span className="kpi-icon">
              <Icon size={19} />
            </span>
            <strong>{v}</strong>
            <span>{label}</span>
          </div>
        ))}
      </div>
      <div className="overview-grid">
        <section className="net-panel">
          <div className="net-title">
            <span className="map-overline">
              <Waypoints size={16} /> ANAC · VOO REGULAR ATIVO
            </span>
            <h2>Malha aérea brasileira</h2>
            <small>
              {info.airports.length} aeroportos no cadastro · {period(info.start)}
            </small>
          </div>
          <WeekMap info={info} />
          <div className="region-list">
            {regions.map((r) => (
              <span key={r}>
                {r}{" "}
                <b>{info.airports.filter((a: Rec) => a.region === r).length}</b>
              </span>
            ))}
          </div>
          <div className="map-key">
            Linhas · seleção de ligações realizadas na semana
          </div>
          <button className="map-link" onClick={() => go("malha")}>
            Explorar as ligações <ChevronRight size={16} />
          </button>
        </section>
        <section className="panel current">
          <div className="role-icon">
            <CalendarDays size={22} />
          </div>
          <div>
            <div className="overline">CENÁRIO DO TCC</div>
            <h2>Escala de tripulação</h2>
            <p>23 a 29 de novembro de 2026</p>
          </div>
          <div className="version">
            <CheckCheck size={17} /> Versão {d.version} publicada
          </div>
          <p>{d.events} disrupções ativas no exercício</p>
          <button className="btn subtle" onClick={() => go("escalas")}>
            Consultar escala
          </button>
        </section>
      </div>
      <section className="panel">
        <div className="section-row">
          <h2>Histórico de voos</h2>
          <button className="linkbtn" onClick={() => go("voos")}>
            Consultar voos
          </button>
        </div>
        <Source info={info} />
      </section>
      {(d.alerts.length > 0 || d.duty_alerts?.length > 0) && (
        <section className="panel">
          <div className="section-row">
            <h2>Alertas do cenário do TCC</h2>
            <button className="linkbtn" onClick={() => go("disrupcoes")}>
              Consultar disrupções
            </button>
          </div>
          {d.alerts.map((e: Rec) => (
            <div className="event" key={e.event_id}>
              <b>
                {e.kind} · {e.target}
              </b>
              <span>{e.affected.length} voos do exercício impactados</span>
            </div>
          ))}
          {d.duty_alerts?.map((a: string, i: number) => (
            <div className="event" key={i}>
              {a}
            </div>
          ))}
        </section>
      )}
    </>
  );
}

function AirportOptions({ info }: { info: Rec }) {
  return (
    <>
      <option value="">Todos</option>
      {[...info.airports]
        .sort((a, b) => a.iata.localeCompare(b.iata))
        .map((a) => (
          <option key={a.iata} value={a.iata}>
            {a.iata} · {a.city} ({a.state})
          </option>
        ))}
    </>
  );
}

export function Network({ info }: { info: Rec }) {
  const [airport, choose] = useState(""),
    [page, set] = useState(1);
  const routes = info.routes.filter(
    (r: Rec) => !airport || r.origin === airport || r.dest === airport,
  );
  return (
    <>
      <div className="net-panel">
        <div className="net-title">
          <h2>Ligações realizadas</h2>
          <small>
            {airport
              ? "Todas as ligações do aeroporto selecionado"
              : "Seleção das ligações mais movimentadas e conexões das cinco regiões"}
          </small>
        </div>
        <WeekMap info={info} airport={airport} />
      </div>
      <section className="panel">
        <h2>Trechos por sentido</h2>
        <div className="filters">
          <label>
            Aeroporto
            <select
              value={airport}
              onChange={(e) => {
                choose(e.target.value);
                set(1);
              }}
            >
              <AirportOptions info={info} />
            </select>
          </label>
        </div>
        <Table head={["Origem", "Destino", "Etapas realizadas"]}>
          {routes.slice((page - 1) * 20, page * 20).map((r: Rec) => (
            <tr key={r.origin + r.dest}>
              <th scope="row">{r.origin}</th>
              <td>{r.dest}</td>
              <td>{fmt(r.count)}</td>
            </tr>
          ))}
        </Table>
        {!routes.length && (
          <p>Nenhum trecho realizado no recorte para este aeroporto.</p>
        )}
        <Pager page={page} total={routes.length} size={20} set={set} />
        <Source info={info} />
      </section>
    </>
  );
}

export function Airports({ info }: { info: Rec }) {
  const [q, search] = useState(""),
    [region, choose] = useState(""),
    [page, set] = useState(1);
  const rows = info.airports.filter(
    (a: Rec) =>
      (!region || a.region === region) &&
      fold([a.iata, a.icao, a.state, a.city, a.name].join(" ")).includes(
        fold(q.trim()),
      ),
  );
  return (
    <section className="panel">
      <h2>Cadastro de aeroportos</h2>
      <p>
        Lista de referência de 13/10/2026 · {info.airports.length} aeroportos em
        27 UFs. Os movimentos somam as partidas e as chegadas realizadas entre
        aeroportos do cadastro na semana.
      </p>
      <div className="filters">
        <label>
          Nome, cidade, UF ou código
          <input
            value={q}
            onChange={(e) => {
              search(e.target.value);
              set(1);
            }}
          />
        </label>
        <label>
          Região
          <select
            value={region}
            onChange={(e) => {
              choose(e.target.value);
              set(1);
            }}
          >
            <option value="">Todas</option>
            {regions.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
        </label>
      </div>
      <Table
        head={[
          "IATA / ICAO",
          "Aeroporto",
          "Município / UF",
          "Região",
          "Movimentos",
        ]}
      >
        {rows.slice((page - 1) * 15, page * 15).map((a: Rec) => (
          <tr key={a.iata}>
            <th scope="row">
              {a.iata} / {a.icao || "Em revisão"}
            </th>
            <td>{a.name}</td>
            <td>
              {a.city} / {a.state}
            </td>
            <td>{a.region}</td>
            <td>{a.icao ? fmt(a.movements) : "A confirmar"}</td>
          </tr>
        ))}
      </Table>
      {!rows.length && <p>Nenhum aeroporto encontrado.</p>}
      <Pager page={page} total={rows.length} size={15} set={set} />
    </section>
  );
}

export function Flights({ info }: { info: Rec }) {
  const [filters, change] = useState({
      day: "",
      airport: "",
      company: "",
      number: "",
      status: "",
    }),
    [page, set] = useState(1);
  const update = (key: keyof typeof filters, v: string) => {
    change({ ...filters, [key]: v });
    set(1);
  };
  const query = new URLSearchParams({ page: String(page), week: info.start });
  for (const [key, value] of Object.entries(filters)) {
    if (value) query.set(key, value);
  }
  const { data, error } = useData<Rec>("vra/voos?" + query);
  return (
    <section className="panel">
      <h2>Etapas de voo · ANAC</h2>
      <p className="sr-only" role="status" aria-atomic="true">
        {data ? `${fmt(data.total)} etapas encontradas. Página ${page}.` : ""}
      </p>
      <Source info={info} />
      <div className="filters">
        <label>
          Dia
          <select
            value={filters.day}
            onChange={(e) => update("day", e.target.value)}
          >
            <option value="">Todos</option>
            {info.days.map((s: string) => (
              <option key={s} value={s}>
                {dateBR(s)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Aeroporto
          <select
            value={filters.airport}
            onChange={(e) => update("airport", e.target.value)}
          >
            <AirportOptions info={info} />
          </select>
        </label>
        <label>
          Empresa (ICAO)
          <select
            value={filters.company}
            onChange={(e) => update("company", e.target.value)}
          >
            <option value="">Todas</option>
            {info.companies.map((s: string) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label>
          Número do voo
          <input
            value={filters.number}
            onChange={(e) => update("number", e.target.value)}
          />
        </label>
        <label>
          Situação
          <select
            value={filters.status}
            onChange={(e) => update("status", e.target.value)}
          >
            <option value="">Todas</option>
            {Object.keys(info.counts)
              .sort()
              .map((s) => (
                <option key={s}>{s}</option>
              ))}
          </select>
        </label>
      </div>
      <Feedback>{error}</Feedback>
      {data ? (
        <>
          <Table
            head={[
              "Voo",
              "Trecho",
              "Partida prevista",
              "Partida real",
              "Chegada prevista",
              "Chegada real",
              "Situação",
            ]}
          >
            {data.items.map((f: Rec) => (
              <tr key={f.id}>
                <th scope="row">
                  {f.company} {f.number}
                </th>
                <td>
                  {f.origin} → {f.dest}
                </td>
                <td>{moment(f.planned_dep)}</td>
                <td>{moment(f.actual_dep)}</td>
                <td>{moment(f.planned_arr)}</td>
                <td>{moment(f.actual_arr)}</td>
                <td>{f.status}</td>
              </tr>
            ))}
          </Table>
          {!data.items.length && <p>Nenhuma etapa corresponde aos filtros.</p>}
          <Pager page={page} total={data.total} size={20} set={set} />
        </>
      ) : (
        !error && <p role="status">Consultando voos…</p>
      )}
    </section>
  );
}
