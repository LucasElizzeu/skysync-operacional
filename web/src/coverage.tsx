import { useEffect, useState } from "react";
import { CalendarRange, Search } from "lucide-react";
import { Feedback, Modal, Pager, Table, useData, type Rec } from "./shared";

function bounds(
  points: [string, number, number, boolean][],
  filtering: boolean,
) {
  if (!filtering || points.length === 0) return "0 0 560 330";
  const xs = points.map((p) => 722 + 8.2 * p[1]),
    ys = points.map((p) => 50 - 7.8 * p[2]);
  const lo = Math.min(...xs),
    hi = Math.max(...xs),
    top = Math.min(...ys),
    bottom = Math.max(...ys);
  const w = Math.max(52, hi - lo + 24),
    h = Math.max(36, bottom - top + 24);
  return [(lo + hi - w) / 2, (top + bottom - h) / 2, w, h].join(" ");
}
const services: Record<string, string> = {
  direct: "Serviço comercial explícito",
  taxi_indication: "Apenas indício de táxi-aéreo (N/TPX)",
  regular: "Regular",
  nonregular: "Não regular",
  cargo: "Carga ou correio",
  cargo_only: "Só carga observada",
  charter: "Fretamento identificado",
  charter_only: "Só fretamento classificado",
  taxi: "Indício de táxi-aéreo",
  scheduled: "Na escala fictícia",
  unscheduled: "Fora da escala fictícia",
};
const regions = ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"];
const num = (n: number) => n.toLocaleString("pt-BR");
function Facts({ r }: { r: Rec }) {
  const a = r.stat,
    s = r.rima;
  return (
    <>
      <p>
        {r.city} · {r.state} · {r.region}
      </p>
      <dl className="facts">
        {[
          ["ICAO / IATA", r.icao + " / " + (r.iata || "Não informado")],
          [
            "CIAD e outros indicativos",
            [r.ciad, ...(r.aliases || [])].filter(Boolean).join(" · ") ||
              "Sem informação adicional",
          ],
          ["Tipo de instalação", r.facility],
          ["Na semana fictícia", r.scheduled ? "Sim" : "Não"],
          [
            "Coordenadas",
            r.lat != null && r.lon != null
              ? r.lat.toFixed(4) + ", " + r.lon.toFixed(4)
              : "Sem coordenadas confirmadas",
          ],
          [
            "Serviços observados",
            r.tags
              .map((t: string) => services[t])
              .filter(Boolean)
              .join(" · ") || "Operação comercial identificada",
          ],
        ].map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {a && (
        <section className="inset">
          <h3>Dados Estatísticos da ANAC · 2025</h3>
          <p>
            {num(a.departures)} partidas e {num(a.arrivals)} chegadas.{" "}
            {num(a.passengers)} passageiros, {num(a.cargo_kg)} kg de carga e{" "}
            {num(a.mail_kg)} kg de correio.
          </p>
          <p>
            {num(a.regular)} movimentos regulares e {num(a.nonregular)} não
            regulares.
          </p>
        </section>
      )}
      {s && (
        <section className="inset">
          <h3>Movimentação aeroportuária · RIMA 2025</h3>
          <p>
            {num(s.reported)} menções no local informante e {num(s.counterpart)}{" "}
            na outra ponta de movimentos registrados.
          </p>
          <p>
            {Object.entries(s.categories)
              .filter(
                ([k, v]) =>
                  Number(v) > 0 &&
                  [
                    "charter",
                    "air_taxi",
                    "dedicated_cargo",
                    "regular",
                    "extra",
                  ].includes(k),
              )
              .map(
                ([k, v]) =>
                  ({
                    charter: "Fretamento",
                    air_taxi: "Táxi-aéreo",
                    dedicated_cargo: "Cargueiro ou postal dedicado",
                    regular: "Regular",
                    extra: "Extra",
                  })[k] +
                  ": " +
                  num(Number(v)),
              )
              .join(" · ")}
          </p>
        </section>
      )}
    </>
  );
}
export function Commercial({ meta, tick }: { meta: Rec; tick: number }) {
  const [q, search] = useState(""),
    [region, setRegion] = useState(""),
    [uf, setUf] = useState(""),
    [service, setService] = useState(""),
    [facility, setFacility] = useState(""),
    [page, p] = useState(1),
    [selected, pick] = useState<Rec | null>(null);
  const filters = new URLSearchParams({
    q,
    region,
    uf,
    service,
    facility,
  }).toString();
  const table = useData<Rec>("coverage?" + filters + "&page=" + page, tick),
    map = useData<Rec>("coverage?" + filters + "&map_only=true", tick);
  useEffect(() => p(1), [filters]);
  return (
    <>
      <div className="panel">
        <div className="section-row">
          <h2>Operação comercial observada</h2>
          <span className="date-chip">
            <CalendarRange size={15} />
            Jan–dez 2025
          </span>
        </div>
        <p className="muted">
          O cadastro reúne evidências de etapas realizadas e movimentos
          registrados pela ANAC. A programação do TCC é fictícia. A contagem de
          asa fixa inclui {num(meta.explicit_fixed)} locais com tipo comercial
          explícito e {num(meta.inferred_fixed)} com indício de táxi-aéreo
          (N/TPX).
        </p>
        <div className="comparison-cards">
          {[
            [meta.fixed_wing, "Aeroportos e aeródromos de asa fixa"],
            [meta.heli, "Helipontos e helideques"],
            [meta.unclassified, "Tipo de instalação a confirmar"],
            [meta.total, "Locais com evidência ou indício"],
          ].map(([n, k]) => (
            <div key={k}>
              <strong>{num(n)}</strong>
              <small>{k}</small>
            </div>
          ))}
        </div>
        <details>
          <summary>Fontes, período e lacunas da cobertura</summary>
          <p>
            {num(meta.unresolved)} indicativos com formato de código ficaram
            pendentes de confirmação. Outros {meta.invalid_domestic_identifiers}{" "}
            valores domésticos inválidos ou genéricos foram preservados no
            extrato do RIMA. O RIMA reúne {meta.reporters} aeroportos
            informantes.
          </p>
          <div className="coverage-notes">
            {meta.notes.map((n: string) => (
              <p key={n}>{n}</p>
            ))}
            {meta.sources.map((s: Rec) => (
              <p key={s.url}>
                <a href={s.url} target="_blank" rel="noreferrer">
                  {s.title}
                </a>
              </p>
            ))}
          </div>
        </details>
      </div>
      <section className="panel">
        <h2>Consultar aeroportos</h2>
        <div className="filters">
          <label>
            Busca
            <span className="input-icon">
              <Search size={16} />
              <input
                value={q}
                onChange={(e) => search(e.target.value)}
                placeholder="Nome, cidade, ICAO ou IATA"
              />
            </span>
          </label>
          <label>
            Região
            <select
              value={region}
              onChange={(e) => {
                setRegion(e.target.value);
                setUf("");
              }}
            >
              <option value="">Todas as regiões</option>
              {regions.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <label>
            UF
            <select value={uf} onChange={(e) => setUf(e.target.value)}>
              <option value="">Todas as UFs</option>
              {meta.ufs
                .filter((x: Rec) => !region || x.region === region)
                .map((x: Rec) => (
                  <option key={x.uf}>{x.uf}</option>
                ))}
            </select>
          </label>
          <label>
            Serviço ou programação
            <select
              value={service}
              onChange={(e) => setService(e.target.value)}
            >
              <option value="">Todos</option>
              {Object.entries(services).map(([v, t]) => (
                <option key={v} value={v}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <label>
            Instalação
            <select
              value={facility}
              onChange={(e) => setFacility(e.target.value)}
            >
              <option value="">Todos os tipos</option>
              {meta.facilities.map((x: string) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
        </div>
        <Feedback>{table.error || map.error}</Feedback>
        {map.data && (
          <div className="net-panel">
            <div className="net-title">
              <h3>{num(map.data.total)} locais nos filtros</h3>
              <p>
                Pontos · operação comercial em 2025. Anéis · voos da semana
                fictícia.
              </p>
            </div>
            <svg
              className="coverage-map"
              viewBox={bounds(map.data.points, Boolean(region || uf || q))}
              role="img"
              aria-label={
                "Mapa dos aeroportos filtrados. " +
                map.data.points.length +
                " locais com coordenadas; consulte os nomes na tabela."
              }
            >
              <image href="/brasil-contorno.svg" width="560" height="330" />
              {map.data.points.map(
                ([code, lon, lat, scheduled]: [
                  string,
                  number,
                  number,
                  boolean,
                ]) => (
                  <circle
                    key={code}
                    cx={722 + 8.2 * lon}
                    cy={50 - 7.8 * lat}
                    r={scheduled ? 3 : 1.45}
                    fill={scheduled ? "#153448" : "#9fc7d0"}
                    stroke={scheduled ? "#9dffe0" : "#17384a"}
                    strokeWidth={scheduled ? 1.35 : 0.3}
                  >
                    <title>
                      {code}
                      {scheduled ? " · programado na demonstração" : ""}
                    </title>
                  </circle>
                ),
              )}
            </svg>
            {map.data.unmapped > 0 && (
              <p className="map-missing">
                {map.data.unmapped} locais aparecem somente na tabela por falta
                de coordenadas confirmadas.
              </p>
            )}
          </div>
        )}
        {table.data ? (
          <>
            <Table
              head={[
                "Aeródromo",
                "Localização",
                "Serviços observados",
                "Semana fictícia",
                "Ação",
              ]}
            >
              {table.data.items.map((r: Rec) => (
                <tr key={r.icao}>
                  <th scope="row">
                    {r.iata ? r.iata + " / " : ""}
                    {r.icao}
                    <br />
                    <small>{r.name}</small>
                  </th>
                  <td>
                    {r.city} · {r.state}
                    <br />
                    <small>{r.region}</small>
                  </td>
                  <td>
                    {r.tags
                      .map((c: string) => services[c])
                      .filter(Boolean)
                      .join(" · ") || "Comercial"}
                  </td>
                  <td>{r.scheduled ? "Programado" : "Sem voos"}</td>
                  <td>
                    <button
                      className="linkbtn"
                      onClick={() => pick(r)}
                      aria-label={"Ver evidências de " + r.icao}
                    >
                      Evidências
                    </button>
                  </td>
                </tr>
              ))}
            </Table>
            {!table.data.total && (
              <p className="empty">Nenhum aeroporto corresponde aos filtros.</p>
            )}
            <Pager total={table.data.total} page={page} set={p} />
          </>
        ) : (
          <p role="status">Consultando o cadastro…</p>
        )}
      </section>
      {selected && (
        <Modal
          title={selected.name + " · " + selected.icao}
          close={() => pick(null)}
        >
          <Facts r={selected} />
        </Modal>
      )}
    </>
  );
}
