import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  AlarmClock,
  CalendarDays,
  CheckCheck,
  ChevronRight,
  CircleAlert,
  ClipboardList,
  Database,
  GitBranch,
  LayoutDashboard,
  LogOut,
  Menu,
  Plane,
  RadioTower,
  ShieldCheck,
  UsersRound,
  Waypoints,
} from "lucide-react";
import {
  api,
  Brand,
  Demo,
  Feedback,
  message,
  Theme,
  type Account,
  type Rec,
} from "./shared";
import { Login } from "./login";
import { Commercial } from "./coverage";
import { MapPin } from "lucide-react";
import { Published, Records } from "./catalog";
import { Audit, Events, Planning } from "./operations";
import "./style.css";

const pages = [
  { id: "painel", name: "Painel operacional", icon: LayoutDashboard },
  { id: "malha", name: "Malha aérea", icon: Waypoints },
  { id: "cobertura", name: "Cobertura comercial", icon: MapPin },
  { id: "voos", name: "Voos", icon: Plane },
  { id: "escalas", name: "Escalas publicadas", icon: CalendarDays },
  { id: "disrupcoes", name: "Disrupções", icon: RadioTower },
  { id: "cadastros", name: "Cadastros", icon: Database, private: true },
  {
    id: "replanejamento",
    name: "Replanejamento",
    icon: GitBranch,
    private: true,
  },
  {
    id: "conformidade",
    name: "Conformidade",
    icon: ShieldCheck,
    private: true,
  },
  { id: "auditoria", name: "Auditoria", icon: ClipboardList, private: true },
];
function Net({ d }: { d: Rec }) {
  const pts: Record<string, number[]> = {};
  d.airports.forEach((a: Rec) => {
    if (Number.isFinite(a.lat) && Number.isFinite(a.lon))
      pts[a.id] = [722 + 8.2 * a.lon, 50 - 7.8 * a.lat];
  });
  const offsets: Record<string, number[]> = {
    BVB: [-15, -5],
    MAO: [-12, 16],
    STM: [0, -12],
    BEL: [0, -14],
    SLZ: [11, -5],
    FOR: [13, 3],
    REC: [13, 8],
    PVH: [-11, 6],
    CGB: [-12, 7],
    BSB: [-10, 14],
    CNF: [13, 6],
    GRU: [14, 5],
    CWB: [-12, 7],
    POA: [-10, 15],
  };
  return (
    <svg
      className="route-map"
      viewBox="0 0 560 330"
      role="img"
      aria-label="Mapa do Brasil com locais de operação comercial em 2025 e rotas da semana fictícia. Consulte os registros em Cobertura comercial e os trechos na tabela de voos."
    >
      <defs>
        <pattern id="dots" width="15" height="15" patternUnits="userSpaceOnUse">
          <circle cx="2" cy="2" r="1" fill="#294658" />
        </pattern>
        {["normal", "affected"].map((key) => (
          <marker
            key={key}
            id={"arrow-" + key}
            viewBox="0 0 6 6"
            refX="5"
            refY="3"
            markerWidth="5"
            markerHeight="5"
            orient="auto"
          >
            <path
              d="M0 0 6 3 0 6"
              fill={key === "affected" ? "#ffcf79" : "#7ce5d2"}
            />
          </marker>
        ))}
      </defs>
      <rect width="100%" height="100%" fill="url(#dots)" />
      <image href="/brasil-contorno.svg" x="0" y="0" width="560" height="330" />
      <image href="/pontos-comerciais.svg" width="560" height="330" />
      {[...d.routes]
        .sort((a, b) => Number(a.affected) - Number(b.affected))
        .map((r: Rec) => {
          const a = pts[r.origin],
            b = pts[r.dest];
          if (!a || !b) return null;
          const dx = b[0] - a[0],
            dy = b[1] - a[1],
            len = Math.max(1, Math.hypot(dx, dy)),
            cx = (a[0] + b[0]) / 2 + dy * 0.105,
            cy = (a[1] + b[1]) / 2 - dx * 0.105;
          return (
            <path
              key={r.origin + r.dest}
              d={`M ${a[0]} ${a[1]} Q ${cx} ${cy} ${b[0] - (5 * dx) / len} ${b[1] - (5 * dy) / len}`}
              fill="none"
              stroke={r.affected ? "#ffca77" : "#72cbbf"}
              opacity={r.affected ? 1 : 0.82}
              strokeDasharray={r.affected ? "4 2" : undefined}
              strokeWidth={r.affected ? 2 : 1}
              markerEnd={
                r.affected ? "url(#arrow-affected)" : "url(#arrow-normal)"
              }
            >
              <title>
                {r.origin} → {r.dest} · {r.count} voos
                {r.affected ? " · afetado" : ""}
              </title>
            </path>
          );
        })}
      {d.airports
        .filter((a: Rec) => pts[a.id])
        .map((a: Rec) => {
          const [x, y] = pts[a.id],
            [dx, dy] = offsets[a.id] || [8, 8];
          return (
            <g key={a.id}>
              <title>
                {a.id} · {a.city} ({a.state}) · {a.region}
              </title>
              <circle
                cx={x}
                cy={y}
                r="4"
                fill="#102d3e"
                stroke="#a3f4df"
                strokeWidth="1.4"
              />
              <circle cx={x} cy={y} r="1.4" fill="#a3f4df" />
              <text
                x={x + dx}
                y={y + dy}
                textAnchor={dx < 0 ? "end" : dx > 0 ? "start" : "middle"}
                paintOrder="stroke"
                stroke="#102d3e"
                strokeWidth="3"
                fill="#f2fcfc"
                fontSize="12.5"
                fontWeight="bold"
              >
                {a.id}
              </text>
            </g>
          );
        })}
    </svg>
  );
}
function RegionList({ d }: { d: Rec }) {
  return (
    <div
      className="region-list"
      aria-label="Aeroportos da escala fictícia por região"
    >
      {["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"].map((r) => (
        <span key={r}>
          {r} <b>{d.airports.filter((a: Rec) => a.region === r).length}</b>
        </span>
      ))}
    </div>
  );
}

function Overview({
  d,
  manager,
  go,
}: {
  d: Rec;
  manager: boolean;
  go: (v: string) => void;
}) {
  return (
    <>
      <div className="kpi-grid">
        {[
          [Plane, d.stats.flights, "Voos programados"],
          [UsersRound, d.stats.uncovered, "Voos sem cobertura"],
          [RadioTower, d.events, "Disrupções ativas"],
          manager
            ? [AlarmClock, d.stats.warnings, "Alertas de jornada ou repouso"]
            : [CalendarDays, "v" + d.version, "Escala publicada"],
        ].map(([Icon, v, label]: any) => (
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
              <Waypoints size={16} /> MALHA OPERACIONAL
            </span>
            <h2>Malha aérea brasileira</h2>
            <small>
              {d.coverage.explicit_fixed} aeroportos com serviço comercial
              explícito e {d.coverage.inferred_fixed} com indício de táxi-aéreo
              em 2025. A semana fictícia utiliza {d.stats.scheduled_airports}{" "}
              aeroportos.
            </small>
          </div>
          <Net d={d} />
          <RegionList d={d} />
          <div className="map-key">
            <span>• Locais comerciais · 2025</span>
            <span>━ Rotas fictícias · 2026</span>
          </div>
          <button className="map-link" onClick={() => go("malha")}>
            Consultar malha <ChevronRight size={16} />
          </button>
        </section>
        <div className="panel current">
          <div className="role-icon">
            <CalendarDays size={22} />
          </div>
          <div>
            <div className="overline">ESCALA PUBLICADA</div>
            <h2>Semana operacional</h2>
            <p>23 a 29 de novembro de 2026</p>
          </div>
          <div className="version">
            <CheckCheck size={17} /> Versão {d.version} vigente
          </div>
          <button className="btn subtle" onClick={() => go("escalas")}>
            Consultar escala
          </button>
        </div>
      </div>
      <section className="panel">
        <div className="section-row">
          <h2>Alertas operacionais</h2>
          <button className="linkbtn" onClick={() => go("disrupcoes")}>
            {manager ? "Gerenciar disrupções" : "Consultar alertas"}
          </button>
        </div>
        {d.alerts.length ? (
          d.alerts.map((e: Rec, i: number) => (
            <div key={i} className="event">
              <CircleAlert size={18} />
              <div>
                <b>
                  {e.kind} · {e.target}
                </b>
                <p>{e.affected.length} voos impactados</p>
              </div>
            </div>
          ))
        ) : (
          <div className="calm">
            <ShieldCheck size={20} />
            Nenhuma disrupção ativa na malha.
          </div>
        )}
        {d.duty_alerts?.map((a: string, i: number) => (
          <div className="event" key={i}>
            <AlarmClock size={18} />
            {a}
          </div>
        ))}
      </section>
    </>
  );
}
function Console({
  a,
  dark,
  toggle,
  logout,
}: {
  a: Account;
  dark: boolean;
  toggle: () => void;
  logout: () => void;
}) {
  const manager = a.role === "Gestor",
    [page, setPage] = useState(location.hash.slice(1) || "painel"),
    [menu, open] = useState(false),
    [tick, inc] = useState(0),
    [kind, cad] = useState("airports"),
    [err, setErr] = useState("");
  const titleRef = useRef<HTMLHeadingElement>(null),
    menuButton = useRef<HTMLButtonElement>(null);
  const [d, store] = useState<Rec | null>(null);
  useEffect(() => {
    let live = true;
    api("dashboard")
      .then((x) => {
        if (live) {
          store(x);
          setErr("");
        }
      })
      .catch((e) => live && setErr(message(e)));
    return () => {
      live = false;
    };
  }, [tick]);
  useEffect(() => {
    const listen = () => {
      setPage(location.hash.slice(1) || "painel");
      open(false);
    };
    window.addEventListener("hashchange", listen);
    return () => window.removeEventListener("hashchange", listen);
  }, []);
  useEffect(() => {
    titleRef.current?.focus();
    window.scrollTo(0, 0);
  }, [page]);
  const go = (v: string) => {
      location.hash = v;
      open(false);
    },
    refresh = () => inc((x) => x + 1);
  const allowed = pages.filter((p) => manager || !p.private),
    found = allowed.find((p) => p.id === page),
    name =
      page === "disrupcoes" && !manager
        ? "Alertas"
        : found?.name || "Acesso restrito";
  const props = { manager, tick, refresh, revision: d?.revision || 0 };
  async function leave() {
    try {
      await api("logout", {});
      logout();
    } catch (e) {
      setErr(message(e));
    }
  }
  const nav = (
    <>
      <div className="nav-overline">OPERAÇÃO</div>
      <nav aria-label="Navegação principal">
        {allowed.map((p) => (
          <a
            key={p.id}
            href={"#" + p.id}
            className={p.id === page ? "selected" : ""}
            aria-current={p.id === page ? "page" : undefined}
            onClick={() => open(false)}
          >
            <p.icon size={18} />
            {p.id === "disrupcoes" && !manager ? "Alertas" : p.name}
          </a>
        ))}
      </nav>
    </>
  );
  return (
    <div className="console">
      <a
        href="#conteudo"
        onClick={(e) => {
          e.preventDefault();
          titleRef.current?.focus();
        }}
        className="skip"
      >
        Ir para o conteúdo
      </a>
      <aside className="sidebar">
        <Brand />
        {nav}
        <div className="sidebar-end">
          <Activity size={16} /> Centro de operações
        </div>
      </aside>
      <div className="console-main">
        <header className="console-head">
          <div className="actionrow">
            <button
              className="square mobile"
              ref={menuButton}
              aria-expanded={menu}
              aria-label="Abrir menu"
              onClick={() => open(true)}
            >
              <Menu size={20} />
            </button>
            <span className="crumb">
              Operações aéreas <ChevronRight size={14} /> <b>{name}</b>
            </span>
          </div>
          <div className="actionrow">
            <Demo />
            <Theme dark={dark} toggle={toggle} />
            <span className="profile">
              <ShieldCheck size={15} /> Perfil {a.role}
            </span>
            <button className="linkbtn logout" onClick={leave}>
              <LogOut size={15} /> Sair
            </button>
          </div>
        </header>
        {menu && (
          <MobileNav
            close={() => {
              open(false);
              menuButton.current?.focus();
            }}
          >
            {nav}
          </MobileNav>
        )}
        <main className="content" id="conteudo">
          <div className="page-title">
            <div>
              <div className="overline">
                <span className="line" /> CENTRO DE OPERAÇÕES
              </div>
              <h1 ref={titleRef} tabIndex={-1}>
                {name}
              </h1>
            </div>
            <span className="date-chip">
              <CalendarDays size={15} />
              23–29 nov 2026
            </span>
          </div>
          <Feedback>{err}</Feedback>
          {!found ? (
            <Feedback>Este módulo exige acesso como Gestor.</Feedback>
          ) : !d ? (
            <p role="status">Carregando a operação…</p>
          ) : (
            <>
              {page === "painel" && (
                <Overview d={d} manager={manager} go={go} />
              )}{" "}
              {page === "malha" && (
                <>
                  <div className="net-panel">
                    <div className="net-title">
                      <h2>Conexões da malha nacional</h2>
                      <small>Linha tracejada · trecho afetado</small>
                    </div>
                    <Net d={d} />
                    <button
                      className="map-link"
                      onClick={() => go("cobertura")}
                    >
                      Filtrar a cobertura comercial <ChevronRight size={16} />
                    </button>
                    <RegionList d={d} />
                    <div className="map-key">
                      <span>• Locais comerciais · 2025</span>
                      <span>━ Rotas fictícias · 2026</span>
                    </div>
                  </div>
                  <Records {...props} />
                </>
              )}
              {page === "cobertura" && (
                <Commercial meta={d.coverage} tick={tick} />
              )}{" "}
              {page === "voos" && <Records {...props} />}{" "}
              {page === "cadastros" && (
                <>
                  <div className="tabs" aria-label="Tipo de cadastro">
                    {[
                      ["airports", "Aeroportos"],
                      ["flights", "Voos"],
                      ["crew", "Tripulantes"],
                    ].map(([k, t]) => (
                      <button
                        className={kind === k ? "active" : ""}
                        key={k}
                        aria-pressed={kind === k}
                        onClick={() => cad(k)}
                      >
                        {t}
                      </button>
                    ))}
                  </div>
                  <Records key={kind} kind={kind} draft {...props} />
                </>
              )}
              {page === "escalas" && <Published {...props} />}{" "}
              {page === "disrupcoes" && (
                <Events dash={d} manager={manager} refresh={refresh} go={go} />
              )}{" "}
              {(page === "replanejamento" || page === "conformidade") && (
                <Planning
                  onlyRules={page === "conformidade"}
                  tick={tick}
                  refresh={refresh}
                />
              )}{" "}
              {page === "auditoria" && <Audit tick={tick} />}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
import { Modal } from "./shared";
function MobileNav({
  close,
  children,
}: {
  close: () => void;
  children: React.ReactNode;
}) {
  return (
    <Modal title="Menu de navegação" close={close}>
      <div className="mobnav">{children}</div>
    </Modal>
  );
}
function App() {
  const [a, set] = useState<Account | null>(null),
    [loading, load] = useState(true),
    [dark, theme] = useState(localStorage.getItem("skysync-theme") === "dark");
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.setItem("skysync-theme", dark ? "dark" : "light");
  }, [dark]);
  useEffect(() => {
    api<Account>("me")
      .then(set)
      .catch(() => {})
      .finally(() => load(false));
    const expired = () => set(null);
    window.addEventListener("session-expired", expired);
    return () => window.removeEventListener("session-expired", expired);
  }, []);
  const toggle = () => theme((x) => !x);
  return loading ? (
    <main className="splash" role="status">
      <Brand />
      Carregando acesso…
    </main>
  ) : a ? (
    <Console
      a={a}
      dark={dark}
      toggle={toggle}
      logout={() => {
        history.replaceState(null, "", location.pathname);
        set(null);
      }}
    />
  ) : (
    <Login
      dark={dark}
      toggle={toggle}
      onLogin={(u) => {
        history.replaceState(null, "", location.pathname);
        set(u);
      }}
    />
  );
}
createRoot(document.getElementById("root")!).render(<App />);
