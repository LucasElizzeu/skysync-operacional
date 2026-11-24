import { useEffect, useState, type FormEvent } from "react";
import { FileUp, Pencil, Plus, Search } from "lucide-react";
import {
  api,
  clock,
  days,
  Exports,
  Feedback,
  message,
  Modal,
  Pager,
  roles,
  Status,
  Table,
  time,
  useData,
  type Rec,
} from "./shared";

export const labels: Record<string, string> = {
  id: "Identificador",
  origin: "Origem",
  dest: "Destino",
  dep: "Partida",
  arr: "Chegada",
  aircraft: "Aeronave",
  required: "Composição mínima",
  crew: "Matrículas",
  rotation: "Rotação",
  cancelled: "Cancelado",
  icao: "ICAO",
  iata: "IATA (quando disponível)",
  state: "UF",
  region: "Região",
  lat: "Latitude",
  lon: "Longitude",
  city: "Cidade",
  name: "Nome do aeroporto",
  timezone: "Fuso IANA",
  base: "Base",
  role: "Função",
  types: "Habilitações",
  prev_month: "Voo anterior no mês (min)",
  prev_quarter: "Voo anterior no trimestre (min)",
  prev_year: "Voo anterior no ano (min)",
  prev_duty: "Jornada anterior no mês (min)",
  prev_days_off: "Folgas já usufruídas no mês",
  days_off: "Dias de folga (0–6)",
  available_until: "Disponível até (min do dia)",
};
const templates: Record<string, Rec> = {
  airports: {
    id: "",
    icao: "",
    iata: "",
    city: "",
    name: "",
    timezone: "America/Manaus",
    state: "AM",
    region: "Norte",
    lat: -3.04,
    lon: -60.05,
    base: true,
  },
  flights: {
    id: "",
    origin: "MAO",
    dest: "STM",
    dep: 390,
    arr: 455,
    aircraft: "E190",
    required: { Comandante: 1, Copiloto: 1, Comissário: 2 },
    crew: [],
    rotation: "",
    cancelled: false,
  },
  crew: {
    id: "",
    role: "Comandante",
    base: "MAO",
    types: ["E190"],
    prev_month: 0,
    prev_quarter: 0,
    prev_year: 0,
    prev_duty: 0,
    prev_days_off: 0,
    days_off: [],
    available_until: 1440,
  },
  rosters: { id: "SS1000", crew: ["TR001", "TR002", "TR003", "TR004"] },
};
const titles: Record<string, string> = {
  flights: "Voos",
  airports: "Aeroportos",
  crew: "Tripulantes",
  rosters: "Escalas",
};
const formatValue = (v: any) =>
  typeof v === "boolean"
    ? v
      ? "Sim"
      : "Não"
    : Array.isArray(v)
      ? v.join(", ") || "Nenhum"
      : typeof v === "object"
        ? Object.entries(v)
            .map(([k, n]) => n + " " + k)
            .join(" · ")
        : String(v);
function Fields({
  row,
  kind,
  existing,
  change,
}: {
  row: Rec;
  kind: string;
  existing: boolean;
  change: (k: string, v: any) => void;
}) {
  return (
    <div className="fields-two">
      {Object.entries(templates[kind]).map(([k, def]) => {
        const v = row[k];
        const opts =
          k === "role"
            ? roles
            : k === "region"
              ? ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"]
              : k === "aircraft"
                ? ["E190", "A320"]
                : null;
        return (
          <label className="field" key={k}>
            {k === "id" && kind === "airports"
              ? "Código do cadastro"
              : labels[k]}
            {opts ? (
              <select value={v} onChange={(e) => change(k, e.target.value)}>
                {opts.map((o) => (
                  <option key={o}>{o}</option>
                ))}
              </select>
            ) : typeof def === "boolean" ? (
              <select
                value={String(v)}
                onChange={(e) => change(k, e.target.value === "true")}
              >
                <option value="true">Sim</option>
                <option value="false">Não</option>
              </select>
            ) : k === "required" ? (
              <span className="composition">
                {roles.map((r) => (
                  <label key={r}>
                    {r}
                    <input
                      aria-label={"Quantidade · " + r}
                      type="number"
                      min="1"
                      max="8"
                      value={v[r] ?? 0}
                      onChange={(e) =>
                        change(k, { ...v, [r]: Number(e.target.value) })
                      }
                    />
                  </label>
                ))}
              </span>
            ) : k === "dep" || k === "arr" ? (
              <span className="when">
                <select
                  aria-label={"Dia de " + labels[k]}
                  value={Math.floor(v / 1440)}
                  onChange={(e) =>
                    change(k, Number(e.target.value) * 1440 + (v % 1440))
                  }
                >
                  {days.map((d, i) => (
                    <option key={d} value={i}>
                      {d}
                    </option>
                  ))}
                </select>
                <input
                  aria-label={"Horário de " + labels[k]}
                  type="time"
                  required
                  value={clock(v)}
                  onChange={(e) => {
                    const [h, m] = e.target.value.split(":").map(Number);
                    if (Number.isFinite(m))
                      change(k, Math.floor(v / 1440) * 1440 + h * 60 + m);
                  }}
                />
              </span>
            ) : (
              <input
                required={!Array.isArray(def) && k !== "iata"}
                disabled={k === "id" && existing}
                step={k === "lat" || k === "lon" ? "any" : undefined}
                type={typeof def === "number" ? "number" : "text"}
                value={Array.isArray(v) ? v.join(", ") : (v ?? "")}
                onChange={(e) =>
                  change(
                    k,
                    typeof def === "number"
                      ? Number(e.target.value)
                      : e.target.value,
                  )
                }
                placeholder={
                  Array.isArray(def)
                    ? "Separe os valores por vírgula"
                    : undefined
                }
              />
            )}
          </label>
        );
      })}
    </div>
  );
}
function Editor({
  kind,
  initial,
  revision,
  close,
  done,
}: {
  kind: string;
  initial: Rec | null;
  revision: number;
  close: () => void;
  done: () => void;
}) {
  const [row, set] = useState<Rec>(structuredClone(initial || templates[kind])),
    [error, err] = useState(""),
    [busy, b] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    b(true);
    err("");
    try {
      const obj: Rec = {};
      for (const [k, def] of Object.entries(templates[kind])) {
        obj[k] =
          k === "iata" && !row[k]
            ? null
            : Array.isArray(def) && typeof row[k] === "string"
              ? row[k]
                  .split(",")
                  .map((v: string) => v.trim())
                  .filter(Boolean)
                  .map((v: string) => (k === "days_off" ? Number(v) : v))
              : row[k];
      }
      await api("catalog/" + kind, { revision, record: obj });
      done();
    } catch (e) {
      err(message(e));
    } finally {
      b(false);
    }
  }
  return (
    <Modal
      title={
        (initial ? "Editar cadastro" : "Novo cadastro") + " · " + titles[kind]
      }
      close={close}
    >
      <p className="muted">
        A alteração ficará no cenário de trabalho até a revisão e publicação.
      </p>
      <form onSubmit={submit}>
        <Fields
          kind={kind}
          existing={!!initial}
          row={row}
          change={(k, v) => set({ ...row, [k]: v })}
        />
        <Feedback>{error}</Feedback>
        <div className="actions">
          <button type="button" className="btn subtle" onClick={close}>
            Voltar
          </button>
          <button className="primary" disabled={busy}>
            Salvar no cenário
          </button>
        </div>
      </form>
    </Modal>
  );
}
export function Importer({
  revision,
  close,
  done,
}: {
  revision: number;
  close: () => void;
  done: () => void;
}) {
  const [kind, setKind] = useState("flights"),
    [fmt, format] = useState("json"),
    [content, set] = useState(""),
    [preview, show] = useState<Rec | null>(null),
    [error, err] = useState(""),
    [busy, b] = useState(false);
  async function run(confirm: boolean) {
    b(true);
    err("");
    try {
      const result = await api("import", {
        kind,
        fmt,
        content,
        confirm,
        revision,
      });
      if (confirm) done();
      else show(result);
    } catch (e) {
      err(message(e));
    } finally {
      b(false);
    }
  }
  function reset() {
    show(null);
    err("");
  }
  function sample() {
    const row = { ...templates[kind] };
    row.id =
      kind === "airports"
        ? "MAO"
        : kind === "crew"
          ? "TR193"
          : kind === "rosters"
            ? "SS1000"
            : "SS1259";
    if (kind === "airports")
      Object.assign(row, {
        icao: "SBEG",
        iata: "MAO",
        city: "Manaus",
        name: "Eduardo Gomes",
        lat: -3.041111,
        lon: -60.050556,
      });
    if (kind === "flights") row.rotation = "R-EXEMPLO";
    const value = (v: any) =>
      typeof v === "object" ? JSON.stringify(v) : String(v);
    const body =
      fmt === "json"
        ? JSON.stringify([row], null, 2)
        : Object.keys(row).join(",") +
          "\n" +
          Object.values(row)
            .map((v) => '"' + value(v).replaceAll('"', '""') + '"')
            .join(",");
    set(body);
    reset();
  }
  return (
    <Modal title="Importar dados" close={close}>
      <div className="fields-two">
        <label className="field">
          Cadastro
          <select
            value={kind}
            onChange={(e) => {
              setKind(e.target.value);
              reset();
            }}
          >
            {Object.entries(titles).map(([v, k]) => (
              <option value={v} key={v}>
                {k}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Formato
          <select
            value={fmt}
            onChange={(e) => {
              format(e.target.value);
              reset();
            }}
          >
            <option value="json">JSON</option>
            <option value="csv">CSV</option>
          </select>
        </label>
      </div>
      <label className="field">
        Arquivo
        <input
          type="file"
          accept=".json,.csv"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            if (f) {
              if (f.size > 2000000) {
                err("Arquivo maior que 2 MB.");
                return;
              }
              set(await f.text());
              format(f.name.toLowerCase().endsWith(".csv") ? "csv" : "json");
              reset();
            }
          }}
        />
      </label>
      <label className="field">
        Conteúdo
        <textarea
          value={content}
          rows={5}
          onChange={(e) => {
            set(e.target.value);
            reset();
          }}
        />
      </label>
      <button className="linkbtn" onClick={sample}>
        Usar exemplo de {titles[kind].toLowerCase()}
      </button>
      {preview && (
        <section className="inset">
          <h3>Prévia da importação</h3>
          <p>
            {preview.count} registro(s) válido(s) · {preview.errors.length}{" "}
            rejeição(ões).
          </p>
          {preview.preview.map((r: Rec) => (
            <p key={r.id}>
              <b>{r.id}</b> ·{" "}
              {r.city || r.role || r.origin || r.crew.join(", ")}
            </p>
          ))}
          {preview.errors.map((r: Rec) => (
            <p key={r.line}>
              Linha {r.line} · {r.message}
            </p>
          ))}
        </section>
      )}
      <Feedback>{error}</Feedback>
      <div className="actions">
        <button className="btn subtle" onClick={close}>
          Voltar
        </button>
        {preview && preview.errors.length === 0 ? (
          <button className="primary" disabled={busy} onClick={() => run(true)}>
            Confirmar importação
          </button>
        ) : (
          <button
            className="primary"
            disabled={busy || !content}
            onClick={() => run(false)}
          >
            Validar e visualizar
          </button>
        )}
      </div>
    </Modal>
  );
}
export function FlightDetails({ f, close }: { f: Rec; close: () => void }) {
  return (
    <Modal title={"Voo " + f.id} close={close}>
      <div className="route-title">
        {f.origin}
        <span>→</span>
        {f.dest}
      </div>
      <dl className="facts">
        {[
          ["Partida", time(f.dep)],
          ["Chegada", time(f.arr)],
          ["Aeronave", f.aircraft],
          ["Composição mínima", formatValue(f.required)],
          [
            "Situação",
            f.cancelled ? "Cancelado" : f.affected ? "Afetado" : "Programado",
          ],
          ...(f.crew
            ? [["Tripulação", f.crew.join(", ") || "Sem cobertura"]]
            : []),
        ].map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
    </Modal>
  );
}
export function Records({
  kind = "flights",
  manager = false,
  draft = false,
  tick,
  refresh,
  version = 0,
  baseAirport = "",
  revision,
}: {
  kind?: string;
  manager?: boolean;
  draft?: boolean;
  tick: number;
  refresh: () => void;
  version?: number;
  baseAirport?: string;
  revision: number;
}) {
  const [page, setPage] = useState(1),
    [q, search] = useState(""),
    [port, airport] = useState(baseAirport),
    [region, setRegion] = useState(""),
    [day, date] = useState(-1),
    [sit, situation] = useState(""),
    [selected, pick] = useState<Rec | null>(null),
    [edit, editor] = useState<Rec | null | false>(false),
    [imp, importer] = useState(false),
    [success, ok] = useState("");
  const { data, error } = useData<Rec>(
    "list/" +
      kind +
      "?" +
      new URLSearchParams({
        q,
        airport: port,
        region,
        day: String(day),
        situation: sit,
        page: String(page),
        draft: String(draft),
        version: String(version),
      }),
    tick,
  );
  useEffect(() => {
    setPage(1);
  }, [q, port, region, day, sit, version, kind]);
  const done = () => {
    editor(false);
    importer(false);
    ok("Dados salvos no cenário de trabalho.");
    refresh();
  };
  return (
    <div className="panel">
      <div className="section-row">
        <div>
          <h2>{titles[kind]}</h2>
          {draft && <small className="muted">Cenário de trabalho</small>}
        </div>
        {manager && draft && (
          <div className="actionrow">
            <button className="btn subtle small" onClick={() => importer(true)}>
              <FileUp size={16} />
              Importar
            </button>
            <button className="primary small" onClick={() => editor(null)}>
              <Plus size={16} />
              Novo cadastro
            </button>
          </div>
        )}
      </div>
      <div className="filters">
        <label>
          Busca
          <span className="input-icon">
            <Search size={16} />
            <input
              value={q}
              onChange={(e) => search(e.target.value)}
              placeholder={
                kind === "flights" ? "Voo ou aeroporto" : "Buscar cadastro"
              }
            />
          </span>
        </label>
        {kind !== "crew" && (
          <label>
            Região
            <select value={region} onChange={(e) => setRegion(e.target.value)}>
              <option value="">Brasil inteiro</option>
              {["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"].map(
                (r) => (
                  <option key={r}>{r}</option>
                ),
              )}
            </select>
          </label>
        )}
        {kind === "flights" && (
          <>
            <label>
              Aeroporto
              <input
                value={port}
                placeholder="IATA ou ICAO"
                maxLength={4}
                onChange={(e) => airport(e.target.value.toUpperCase())}
              />
            </label>
            <label>
              Período
              <select
                value={day}
                onChange={(e) => date(Number(e.target.value))}
              >
                <option value={-1}>Semana completa</option>
                {days.map((d, i) => (
                  <option value={i} key={d}>
                    {d}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Situação
              <select value={sit} onChange={(e) => situation(e.target.value)}>
                <option value="">Todas</option>
                {["Programado", "Afetado", "Cancelado"].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </label>
          </>
        )}
      </div>
      <Feedback ok>{success}</Feedback>
      <Feedback>{error}</Feedback>
      {!data && !error && <p role="status">Consultando…</p>}
      {data && (
        <>
          <Table
            head={
              kind === "flights"
                ? [
                    "Voo",
                    "Trecho",
                    "Partida · MAO",
                    "Aeronave",
                    "Situação",
                    "Ações",
                  ]
                : kind === "airports"
                  ? [
                      "IATA / ICAO",
                      "Cidade",
                      "Aeroporto",
                      "Fuso",
                      "Base",
                      "Ações",
                    ]
                  : [
                      "Matrícula",
                      "Função",
                      "Base",
                      "Habilitações",
                      "Voo no mês¹",
                      "Ações",
                    ]
            }
          >
            {data.items.map((f: Rec) => (
              <tr key={f.id}>
                {kind === "flights" ? (
                  <>
                    <th scope="row">{f.id}</th>
                    <td>
                      {f.origin} → {f.dest}
                    </td>
                    <td>{time(f.dep)}</td>
                    <td>{f.aircraft}</td>
                    <td>
                      <Status
                        value={
                          f.cancelled
                            ? "Cancelado"
                            : f.affected
                              ? "Afetado"
                              : "Programado"
                        }
                      />
                    </td>
                  </>
                ) : kind === "airports" ? (
                  <>
                    <th>
                      {f.iata || (f.id.length === 3 ? f.id : "—")} / {f.icao}
                    </th>
                    <td>
                      {f.city} · {f.state}
                      <br />
                      <small>{f.region}</small>
                    </td>
                    <td>{f.name}</td>
                    <td>{f.timezone}</td>
                    <td>{f.base ? "Sim" : "Não"}</td>
                  </>
                ) : (
                  <>
                    <th>{f.id}</th>
                    <td>{f.role}</td>
                    <td>{f.base}</td>
                    <td>{f.types.join(", ")}</td>
                    <td>{f.prev_month / 60} h</td>
                  </>
                )}
                <td>
                  <div className="actionrow">
                    <button
                      className="linkbtn"
                      onClick={() => pick(f)}
                      aria-label={"Detalhes de " + f.id}
                    >
                      Detalhes
                    </button>
                    {draft && manager && (
                      <button
                        className="square"
                        aria-label={"Editar " + f.id}
                        onClick={() => editor(f)}
                      >
                        <Pencil size={14} />
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </Table>
          {!data.items.length && (
            <p className="empty">Nenhum registro corresponde aos filtros.</p>
          )}
          <Pager page={page} total={data.total} set={setPage} />
          {kind === "crew" && (
            <small className="muted">
              ¹ Acumulado antes da semana da demonstração.
            </small>
          )}
        </>
      )}
      {edit !== false && (
        <Editor
          kind={kind}
          initial={edit}
          revision={data?.revision ?? revision}
          done={done}
          close={() => editor(false)}
        />
      )}
      {imp && (
        <Importer
          revision={data?.revision ?? revision}
          done={done}
          close={() => importer(false)}
        />
      )}
      {selected &&
        (kind === "flights" ? (
          <FlightDetails f={selected} close={() => pick(null)} />
        ) : (
          <Modal
            title={selected.id + " · " + titles[kind]}
            close={() => pick(null)}
          >
            <dl className="facts">
              {Object.entries(selected).map(([k, v]) => (
                <div key={k}>
                  <dt>{labels[k] ?? k}</dt>
                  <dd>{formatValue(v)}</dd>
                </div>
              ))}
            </dl>
          </Modal>
        ))}
    </div>
  );
}
export function Published({
  manager,
  tick,
  refresh,
  revision,
}: {
  manager: boolean;
  tick: number;
  refresh: () => void;
  revision: number;
}) {
  const { data, error } = useData<Rec[]>("versions", tick),
    [ver, select] = useState(0),
    [cid, id] = useState("TR001"),
    [chosen, choose] = useState("TR001");
  const [periodDay, periodDate] = useState(0);
  const periods = useData<Rec[]>("periods?version=" + ver, tick);
  const hist = useData<Rec[]>(
    manager
      ? "duties/" + encodeURIComponent(chosen) + "?version=" + ver
      : "versions",
    tick,
  );
  return (
    <>
      <div className="panel">
        <div className="section-row">
          <label className="field">
            Histórico de publicações
            <select
              value={ver}
              onChange={(e) => select(Number(e.target.value))}
            >
              <option value={0}>Escala vigente · versão {data?.[0]?.id}</option>
              {data?.map((v) => (
                <option value={v.id} key={v.id}>
                  Versão {v.id} ·{" "}
                  {new Date(v.created).toLocaleDateString("pt-BR", {
                    timeZone: "America/Manaus",
                  })}
                </option>
              ))}
            </select>
          </label>
          {manager && <Exports kind="scale" params={"?version=" + ver} />}
        </div>
        <Feedback>{error}</Feedback>
      </div>
      <Records
        version={ver}
        manager={manager}
        tick={tick}
        refresh={refresh}
        revision={revision}
      />
      <section className="panel">
        <h2>Serviço, repouso e folga</h2>
        <p className="muted">
          Períodos publicados por horário e quantidade de tripulantes.
        </p>
        <label className="field">
          Início do período
          <select
            value={periodDay}
            onChange={(e) => periodDate(Number(e.target.value))}
          >
            {days.map((d, i) => (
              <option value={i} key={d}>
                {d}
              </option>
            ))}
          </select>
        </label>
        <Feedback>{periods.error}</Feedback>
        {periods.data && (
          <Table head={["Período", "Início", "Fim", "Tripulantes"]}>
            {periods.data
              .filter((x) => Math.floor(x.start / 1440) === periodDay)
              .map((x, i) => (
                <tr key={i}>
                  <th>{x.kind}</th>
                  <td>{time(x.start)}</td>
                  <td>{time(x.end)}</td>
                  <td>{x.count}</td>
                </tr>
              ))}
          </Table>
        )}
      </section>
      {manager && (
        <section className="panel">
          <h2>Períodos da tripulação</h2>
          <form
            className="filters"
            onSubmit={(e) => {
              e.preventDefault();
              if (cid.trim()) choose(cid.trim().toUpperCase());
            }}
          >
            <label>
              Matrícula
              <input value={cid} onChange={(e) => id(e.target.value)} />
            </label>
            <button className="btn subtle">Consultar</button>
          </form>
          <Feedback>{hist.error}</Feedback>
          {hist.data && (
            <Table head={["Período", "Início", "Fim", "Voos"]}>
              {hist.data.map((r, i) => (
                <tr key={i}>
                  <th>{r.kind}</th>
                  <td>{time(r.start)}</td>
                  <td>{time(r.end)}</td>
                  <td>{r.legs.join(", ") || "—"}</td>
                </tr>
              ))}
            </Table>
          )}
        </section>
      )}
    </>
  );
}
