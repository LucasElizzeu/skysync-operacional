import { useEffect, useState, type FormEvent } from "react";
import {
  CircleAlert,
  FileCheck2,
  GitCompareArrows,
  Play,
  Plus,
  RadioTower,
  ShieldCheck,
} from "lucide-react";
import {
  api,
  clock,
  days,
  Exports,
  Feedback,
  localDate,
  message,
  Modal,
  Pager,
  Scope,
  Status,
  Table,
  time,
  useData,
  type Rec,
} from "./shared";
const kinds = [
  "Fechamento de aeroporto",
  "Atraso",
  "Cancelamento",
  "Troca de aeronave",
  "Indisponibilidade de tripulante",
];
function Moment({
  label,
  n,
  set,
}: {
  label: string;
  n: number;
  set: (n: number) => void;
}) {
  return (
    <div className="field">
      <span>{label} · Manaus</span>
      <div className="when">
        <select
          aria-label={"Dia de " + label}
          value={Math.floor(n / 1440)}
          onChange={(e) => set(Number(e.target.value) * 1440 + (n % 1440))}
        >
          {days.map((d, i) => (
            <option key={d} value={i}>
              {d}
            </option>
          ))}
        </select>
        <input
          aria-label={"Hora de " + label}
          required
          type="time"
          value={clock(n)}
          onChange={(e) => {
            const [h, m] = e.target.value.split(":").map(Number);
            if (Number.isFinite(m))
              set(Math.floor(n / 1440) * 1440 + h * 60 + m);
          }}
        />
      </div>
    </div>
  );
}
function ImpactList({ legs }: { legs: Rec[] }) {
  return (
    <div className="impactlist">
      {legs.map((f) => (
        <div key={f.id}>
          <b>{f.id}</b>
          <span>
            {f.origin} ({f.origin_state}) → {f.dest} ({f.dest_state})
          </span>
          <small>{f.scope}</small>
        </div>
      ))}
    </div>
  );
}
function EventArchive({
  revision,
  refresh,
}: {
  revision: number;
  refresh: () => void;
}) {
  const { data, error } = useData<Rec[]>("events", revision),
    [selected, set] = useState<Rec | null>(null),
    [reason, why] = useState(""),
    [failure, err] = useState(""),
    [busy, b] = useState(false);
  async function withdraw(e: FormEvent) {
    e.preventDefault();
    b(true);
    try {
      await api("events/" + selected?.id + "/withdraw", { reason, revision });
      set(null);
      refresh();
    } catch (e) {
      err(message(e));
    } finally {
      b(false);
    }
  }
  if (!data?.length) return error ? <Feedback>{error}</Feedback> : null;
  return (
    <section className="panel">
      <h2>Histórico de disrupções</h2>
      <Table head={["Evento", "Escopo e período", "Estado"]}>
        {data.map((r) => (
          <tr key={r.id}>
            <th>
              {r.body.kind}
              <br />
              <small>{r.body.target}</small>
            </th>
            <td>
              {time(r.body.start)} – {time(r.body.end)}
              <details>
                <summary>Trechos impactados</summary>
                <ImpactList legs={r.body.initial_legs || []} />
              </details>
            </td>
            <td>
              {r.discarded ? (
                "Retirado"
              ) : r.version ? (
                "Publicado · v" + r.version
              ) : (
                <button
                  className="linkbtn"
                  onClick={() => {
                    set(r);
                    why("");
                    err("");
                  }}
                >
                  Retirar do cenário
                </button>
              )}
            </td>
          </tr>
        ))}
      </Table>
      {selected && (
        <Modal title="Retirar disrupção do cenário" close={() => set(null)}>
          <p>
            {selected.body.kind} · {selected.body.target}. As propostas abertas
            precisarão de novo cálculo.
          </p>
          <form onSubmit={withdraw}>
            <label className="field">
              Justificativa
              <textarea
                value={reason}
                onChange={(e) => why(e.target.value)}
                minLength={3}
                required
              />
            </label>
            <Feedback>{failure}</Feedback>
            <div className="actions">
              <button
                type="button"
                className="btn subtle"
                onClick={() => set(null)}
              >
                Voltar
              </button>
              <button className="primary" disabled={busy}>
                Confirmar retirada
              </button>
            </div>
          </form>
        </Modal>
      )}
    </section>
  );
}
export function Events({
  dash,
  manager,
  refresh,
  go,
}: {
  dash: Rec;
  manager: boolean;
  refresh: () => void;
  go: (s: string) => void;
}) {
  const [open, show] = useState(false),
    [kind, k] = useState(kinds[0]),
    [target, t] = useState("MAO"),
    [start, st] = useState(360),
    [end, en] = useState(630),
    [reason, why] = useState(
      "Fechamento temporário do Aeroporto de Manaus por baixa visibilidade.",
    ),
    [delay, de] = useState(60),
    [air, ac] = useState("A320"),
    [preview, p] = useState<Rec[] | null>(null),
    [error, err] = useState(""),
    [success, ok] = useState(""),
    [busy, b] = useState(false);
  useEffect(() => {
    p(null);
    err("");
  }, [kind, target, start, end, reason, delay, air, dash.revision]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    b(true);
    err("");
    try {
      const save = !!preview;
      const r = await api(save ? "events" : "events/preview", {
        kind,
        target,
        start,
        end,
        reason,
        delay,
        aircraft: air,
        revision: dash.revision,
      });
      if (save) {
        show(false);
        ok("Disrupção registrada. O cenário está pronto para recálculo.");
        refresh();
      } else p(r.legs);
    } catch (e) {
      err(message(e));
    } finally {
      b(false);
    }
  }
  return (
    <>
      <Feedback ok>{success}</Feedback>
      <div className="panel">
        <div className="section-row">
          <h2>{manager ? "Disrupções ativas" : "Alertas da operação"}</h2>
          {manager && (
            <button
              className="primary small"
              onClick={() => {
                p(null);
                show(true);
              }}
            >
              <Plus size={16} />
              Registrar disrupção
            </button>
          )}
        </div>
        {dash.alerts.length === 0 ? (
          <div className="emptybox">
            <RadioTower size={28} />
            <h3>Sem disrupções ativas</h3>
            <p>
              {manager
                ? "Para iniciar o cenário de Manaus, registre o fechamento temporário do aeroporto."
                : "Os alertas de voos afetados aparecerão aqui."}
            </p>
          </div>
        ) : (
          dash.alerts.map((v: Rec, i: number) => (
            <div className="event" key={i}>
              <CircleAlert size={21} />
              <div>
                <h3>
                  {v.kind} · {v.target}
                </h3>
                <p>
                  {time(v.start)} – {time(v.end)} · {v.affected.length} voo(s)
                  impactado(s)
                </p>
                {v.reason && <p>{v.reason}</p>}
                <details>
                  <summary>Ver trechos e conexões</summary>
                  <ImpactList legs={v.legs} />
                </details>
              </div>
            </div>
          ))
        )}
        {manager && dash.events > 0 && (
          <button className="btn subtle" onClick={() => go("replanejamento")}>
            <Play size={16} />
            Ir para replanejamento
          </button>
        )}
      </div>
      {manager && <EventArchive revision={dash.revision} refresh={refresh} />}
      {open && (
        <Modal title="Registrar disrupção" close={() => show(false)}>
          <form onSubmit={submit}>
            <label className="field">
              Tipo de evento
              <select
                value={kind}
                onChange={(e) => {
                  k(e.target.value);
                  t(
                    e.target.value === kinds[0]
                      ? "MAO"
                      : e.target.value === kinds[4]
                        ? "TR001"
                        : "SS1000",
                  );
                  why("");
                }}
              >
                {kinds.map((o) => (
                  <option key={o}>{o}</option>
                ))}
              </select>
            </label>
            <label className="field">
              {kind === kinds[0]
                ? "Aeroporto"
                : kind === kinds[4]
                  ? "Matrícula do tripulante"
                  : "Código do voo"}
              {kind === kinds[0] ? (
                <>
                  <input
                    required
                    list="portos-sugeridos"
                    maxLength={4}
                    value={target}
                    placeholder="IATA ou ICAO"
                    onChange={(e) => t(e.target.value.toUpperCase())}
                  />
                  <datalist id="portos-sugeridos">
                    {dash.airports.map((a: Rec) => (
                      <option value={a.id} key={a.id}>
                        {a.id} · {a.city}
                      </option>
                    ))}
                  </datalist>
                </>
              ) : (
                <input
                  required
                  value={target}
                  onChange={(e) => t(e.target.value.toUpperCase())}
                />
              )}
            </label>
            <div className="fields-two">
              <Moment label="Início" n={start} set={st} />
              <Moment label="Fim" n={end} set={en} />
            </div>
            {kind === kinds[1] && (
              <label className="field">
                Atraso em minutos
                <input
                  type="number"
                  min="1"
                  max="720"
                  value={delay}
                  onChange={(e) => de(Number(e.target.value))}
                />
              </label>
            )}
            {kind === kinds[3] && (
              <label className="field">
                Nova aeronave
                <select value={air} onChange={(e) => ac(e.target.value)}>
                  <option>A320</option>
                  <option>E190</option>
                </select>
              </label>
            )}
            <label className="field">
              Motivo
              <textarea
                required
                minLength={3}
                maxLength={500}
                value={reason}
                onChange={(e) => why(e.target.value)}
              />
            </label>
            {preview && (
              <div className="inset" role="status">
                <b>{preview.length} voo(s) impactado(s)</b>
                {preview.length ? (
                  <ImpactList legs={preview} />
                ) : (
                  <p>Nenhum voo no intervalo selecionado.</p>
                )}
              </div>
            )}
            <Feedback>{error}</Feedback>
            <div className="actions">
              <button
                type="button"
                className="btn subtle"
                onClick={() => show(false)}
              >
                Voltar
              </button>
              <button className="primary" disabled={busy}>
                {busy
                  ? "Processando…"
                  : preview
                    ? "Confirmar registro"
                    : "Identificar voos impactados"}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
function Report({ report, rid }: { report: Rec[]; rid: number }) {
  return (
    <section className="panel">
      <div className="section-row">
        <h2>Conformidade por regra</h2>
        <Exports kind="report" params={"?rid=" + rid} />
      </div>
      <p className="muted">
        Validação independente sobre a escala completa da demonstração.
      </p>
      <Table head={["Regra", "Resultado", "Valores apurados"]}>
        {report.map((r) => (
          <tr key={r.key}>
            <th scope="row">{r.name}</th>
            <td>
              <Status value={r.ok ? "Conforme" : "Violação"} />
            </td>
            <td>
              {r.ok ? (
                r.sample
              ) : (
                <details open>
                  <summary>{r.violations} ocorrência(s)</summary>
                  {r.details.map((d: string, i: number) => (
                    <div key={i}>{d}</div>
                  ))}
                </details>
              )}
            </td>
          </tr>
        ))}
      </Table>
    </section>
  );
}
function Comparison({ c }: { c: Rec }) {
  return (
    <section className="panel">
      <div className="section-row">
        <h2>Escala vigente e proposta</h2>
        <GitCompareArrows size={20} />
      </div>
      <div className="comparison-cards">
        {[
          [
            c.before.flights -
              c.before.uncovered +
              " → " +
              (c.after.flights - c.after.uncovered),
            "Voos cobertos",
          ],
          [c.after.uncovered, "Sem cobertura"],
          [c.moved, "Tripulantes realocados"],
          [c.days_off, "Folgas afetadas"],
          [c.reposition.length, "Reposicionamentos"],
        ].map(([v, k]) => (
          <div key={k}>
            <strong>{v}</strong>
            <small>{k}</small>
          </div>
        ))}
      </div>
      {c.reposition.length > 0 && (
        <p>Reposicionamento necessário · {c.reposition.join(", ")}</p>
      )}
      <details>
        <summary>
          Variação das horas por tripulante ({Object.keys(c.hours).length})
        </summary>
        <p>
          {Object.entries(c.hours)
            .map(([id, v]) => id + " " + (Number(v) > 0 ? "+" : "") + v + " h")
            .join(" · ") || "Sem variação de horas."}
        </p>
      </details>
      <h3>Trechos alterados · {c.changes.length}</h3>
      {c.changes.length > 0 ? (
        <Table
          head={[
            "Voo",
            "Trecho",
            "Partida vigente",
            "Partida proposta",
            "Tripulação proposta",
          ]}
        >
          {c.changes.map((x: Rec) => (
            <tr key={x.id}>
              <th>{x.id}</th>
              <td>
                {x.after?.origin} → {x.after?.dest}
              </td>
              <td>{x.before ? time(x.before.dep) : "Novo"}</td>
              <td>{x.after?.cancelled ? "Cancelado" : time(x.after.dep)}</td>
              <td>{x.after?.crew.join(", ") || "Sem cobertura"}</td>
            </tr>
          ))}
        </Table>
      ) : (
        <p className="muted">Nenhum trecho alterado.</p>
      )}
    </section>
  );
}
export function Planning({
  onlyRules,
  tick,
  refresh,
}: {
  onlyRules: boolean;
  tick: number;
  refresh: () => void;
}) {
  const list = useData<Rec[]>("runs", tick),
    rules = useData<Rec>("rules"),
    [rid, id] = useState(0),
    [r, result] = useState<Rec | null>(null),
    [ver, bump] = useState(0);
  const [error, err] = useState(""),
    [busy, b] = useState(false),
    [note, n] = useState(""),
    [action, act] = useState(""),
    [reason, why] = useState(""),
    [fid, flight] = useState("SS1000"),
    [crew, ids] = useState(""),
    [seconds, sec] = useState(60),
    [workers, w] = useState(1),
    [seed, s] = useState(117),
    [gap, g] = useState(0);
  const selected = rid || list.data?.[0]?.id || 0;
  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    result(null);
    if (selected) {
      const poll = async () => {
        try {
          const x = await api("runs/" + selected);
          if (live) {
            result(x);
            if (x.status === "Processando") timer = setTimeout(poll, 500);
          }
        } catch (e) {
          if (live) err(message(e));
        }
      };
      void poll();
    }
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [selected, ver, tick]);
  async function calculate() {
    b(true);
    err("");
    n("");
    try {
      const res = await api("runs", { seconds, workers, seed, gap: gap / 100 });
      id(res.id);
      bump((x) => x + 1);
      n(
        res.reused
          ? "Execução existente recuperada para a mesma entrada."
          : "Recálculo solicitado.",
      );
      refresh();
    } catch (e) {
      err(message(e));
    } finally {
      b(false);
    }
  }
  function prepare(a: string) {
    act(a);
    why("");
    err("");
    const f = r?.comparison?.changes[0]?.after;
    flight(f?.id || "SS1000");
    ids(f?.crew.join(", ") || "");
  }
  async function decide(e: FormEvent) {
    e.preventDefault();
    b(true);
    err("");
    try {
      const x = await api("runs/" + selected + "/decision", {
        action,
        reason,
        confirmed: action === "publish",
        flight: fid,
        crew: crew
          .split(",")
          .map((x) => x.trim().toUpperCase())
          .filter(Boolean),
        edit_number: r?.edit_number || 0,
      });
      act("");
      n("Decisão registrada · " + x.status + ".");
      bump((x) => x + 1);
      refresh();
    } catch (e) {
      err(message(e));
    } finally {
      b(false);
    }
  }
  const changeable = r && ["Em revisão", "Bloqueada"].includes(r.status);
  return (
    <>
      <Feedback>{!action && (error || list.error || rules.error)}</Feedback>
      <Feedback ok>{note}</Feedback>
      {!onlyRules && (
        <section className="panel">
          <div className="section-row">
            <div>
              <h2>Executar recálculo</h2>
              <p className="muted">
                O CP-SAT recalcula as rotações afetadas no cenário de trabalho.
              </p>
            </div>
            <button
              className="primary"
              disabled={busy || r?.status === "Processando"}
              onClick={calculate}
            >
              <Play size={16} />
              Solicitar recálculo
            </button>
          </div>
          <details>
            <summary>Parâmetros do solver</summary>
            <div className="fields-two">
              {[
                ["Tempo limite (s)", seconds, sec, 0.001, 300, 0.001],
                ["Processos", workers, w, 1, 8, 1],
                ["Semente", seed, s, 0, 999999, 1],
                ["Tolerância (%)", gap, g, 0, 5, 0.1],
              ].map(([label, v, fn, min, max, step]: any) => (
                <label className="field" key={label}>
                  {label}
                  <input
                    type="number"
                    value={v}
                    min={min}
                    max={max}
                    step={step}
                    onChange={(e) => fn(Number(e.target.value))}
                  />
                </label>
              ))}
            </div>
          </details>
        </section>
      )}
      {list.data?.length ? (
        <section className="panel">
          <label className="field">
            Execução
            <select
              value={selected}
              onChange={(e) => {
                id(Number(e.target.value));
                n("");
              }}
            >
              {list.data.map((x) => (
                <option key={x.id} value={x.id}>
                  #{x.id} · {localDate(x.created)} ·{" "}
                  {x.id === selected && r ? r.status : x.status}
                </option>
              ))}
            </select>
          </label>
          {r && (
            <div className="section-row">
              <span>Escala de origem · v{r.base}</span>
              <Status value={r.status} />
            </div>
          )}
          {r?.status === "Processando" && (
            <p role="status">O solver está procurando uma solução viável…</p>
          )}
          {r?.error && <Feedback>{r.error}</Feedback>}
          {r?.stale && changeable && (
            <Feedback>
              Os dados de origem mudaram. Solicite um novo recálculo.
            </Feedback>
          )}
        </section>
      ) : (
        <section className="panel emptybox">
          <FileCheck2 size={28} />
          <h3>Nenhuma execução disponível</h3>
          <p>Solicite um recálculo para revisar a proposta e a conformidade.</p>
        </section>
      )}
      {r?.comparison && !onlyRules && <Comparison c={r.comparison} />}
      {r?.metrics && !onlyRules && (
        <section className="panel">
          <h2>Medições da execução</h2>
          <p className="muted">
            CP-SAT · {r.metrics.solver} · {r.metrics.edges} trechos em{" "}
            {r.metrics.rotations} rotações
          </p>
          <div className="comparison-cards">
            {[
              [
                r.metrics.first == null
                  ? "—"
                  : r.metrics.first.toFixed(3) + " s",
                "Primeira solução",
              ],
              [r.metrics.total.toFixed(3) + " s", "Tempo total"],
              [r.metrics.cpu.toFixed(3) + " s", "Tempo de CPU"],
              [r.metrics.memory.toFixed(1) + " MiB", "Memória RSS amostrada"],
              [r.metrics.energy_wh.toFixed(5) + " Wh", "Energia estimada"],
            ].map(([v, k]) => (
              <div key={k}>
                <strong>{v}</strong>
                <small>{k}</small>
              </div>
            ))}
          </div>
          <small className="muted">
            Energia estimada pelo tempo de CPU × potência assumida de{" "}
            {r.metrics.power_w} W. Tempos e memória medidos no processo.
          </small>
        </section>
      )}
      {r?.report && <Report report={r.report} rid={r.id} />}
      {changeable && (
        <section className="panel">
          <h2>Decisão do Gestor</h2>
          <p className="muted">
            {r.status === "Bloqueada"
              ? "A publicação está bloqueada. Corrija as violações ou rejeite a proposta."
              : "Revise a proposta antes de publicá-la para o perfil Leitor."}
          </p>
          <div className="actionrow wrap">
            <button
              className="primary"
              disabled={r.status !== "Em revisão" || r.stale}
              onClick={() => prepare("publish")}
            >
              <ShieldCheck size={17} />
              Publicar escala
            </button>
            <button
              className="btn subtle"
              disabled={r.stale}
              onClick={() => prepare("adjust")}
            >
              Ajustar tripulação
            </button>
            <button className="btn subtle" onClick={() => prepare("reject")}>
              Rejeitar proposta
            </button>
          </div>
        </section>
      )}
      {onlyRules && rules.data && (
        <Scope title="Regras do cenário">
          <p>
            {rules.data.version} · {rules.data.scope}
          </p>
          <p className="muted">
            {rules.data.interpretation.scope_limits} A janela semanal cobre as
            folgas protegidas cadastradas. A aferição de folgas mensais exige o
            mês completo.
          </p>
          {rules.data.sources.map((x: Rec) => (
            <p key={x.url}>
              <a href={x.url} target="_blank" rel="noreferrer">
                {x.title}
              </a>
            </p>
          ))}
        </Scope>
      )}
      {action && (
        <Modal
          title={
            action === "publish"
              ? "Confirmar publicação"
              : action === "adjust"
                ? "Ajustar tripulação"
                : "Rejeitar proposta"
          }
          close={() => act("")}
        >
          <form onSubmit={decide}>
            {action === "publish" && (
              <div className="inset">
                <h3>Publicar a proposta #{selected}</h3>
                <p>
                  {r?.comparison.changes.length} trechos alterados ·{" "}
                  {r?.comparison.moved} tripulantes realocados ·{" "}
                  {r?.comparison.after.uncovered} voos descobertos.
                </p>
                <p>
                  A nova versão ficará disponível ao Leitor e a versão {r?.base}{" "}
                  ficará no histórico.
                </p>
              </div>
            )}
            {action === "adjust" && (
              <>
                <label className="field">
                  Código do voo
                  <input
                    required
                    value={fid}
                    onChange={(e) => flight(e.target.value.toUpperCase())}
                  />
                </label>
                <label className="field">
                  Matrículas da nova tripulação
                  <input
                    value={crew}
                    onChange={(e) => ids(e.target.value)}
                    placeholder="TR001, TR002, TR003, TR004"
                  />
                </label>
                <p className="muted">
                  A escala completa será revalidada após o ajuste.
                </p>
              </>
            )}
            <label className="field">
              Justificativa da decisão e descarte das alternativas
              <textarea
                required
                minLength={3}
                maxLength={500}
                value={reason}
                onChange={(e) => why(e.target.value)}
              />
            </label>
            <Feedback>{error}</Feedback>
            <div className="actions">
              <button
                type="button"
                className="btn subtle"
                onClick={() => act("")}
              >
                Voltar
              </button>
              <button className="primary" disabled={busy}>
                {action === "publish"
                  ? "Confirmar e publicar"
                  : action === "adjust"
                    ? "Salvar e revalidar"
                    : "Confirmar rejeição"}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
export function Audit({ tick }: { tick: number }) {
  const [page, p] = useState(1),
    { data, error } = useData<Rec>("audit?page=" + page, tick);
  return (
    <Scope title="Registro de decisões">
      <div className="section-row">
        <p className="muted">
          Histórico somente de acréscimo · horário de Manaus.
        </p>
        <Exports kind="audit" />
      </div>
      <Feedback>{error}</Feedback>
      {data && (
        <>
          <Table head={["Data", "Usuário", "Evento", "Decisão e parâmetros"]}>
            {data.items.map((r: Rec) => (
              <tr key={r.id}>
                <td>{localDate(r.created)}</td>
                <td>{r.actor}</td>
                <th>{r.event}</th>
                <td>
                  {r.decision}
                  <details>
                    <summary>Detalhes</summary>
                    <p>{r.rules}</p>
                    <pre>{JSON.stringify(r.details, (key, value) =>
                      r.event === "Importação de tripulantes" && key === "origem" && value === "TXT"
                        ? "Importação em lote" : value, 2)}</pre>
                  </details>
                </td>
              </tr>
            ))}
          </Table>
          <Pager page={page} set={p} size={15} total={data.total} />
        </>
      )}
    </Scope>
  );
}
