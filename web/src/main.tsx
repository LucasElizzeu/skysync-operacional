import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  CalendarDays,
  ChevronRight,
  ClipboardList,
  Database,
  GitBranch,
  LayoutDashboard,
  LogOut,
  Menu,
  Plane,
  RadioTower,
  ShieldCheck,
  Users,
  Waypoints,
} from "lucide-react";
import {
  api,
  Brand,
  Feedback,
  message,
  Theme,
  useData,
  type Account,
  type Rec,
} from "./shared";
import { Login } from "./login";
import { Airports, Flights, Network, Overview, period } from "./history";
import { MapPin } from "lucide-react";
import { Published, Records } from "./catalog";
import { CrewDirectory } from "./crew-directory";
import { ProposedRoster } from "./proposed-roster";
import { Audit, Events, Planning } from "./operations";
import "./style.css";

const pages = [
  { id: "painel", name: "Painel operacional", icon: LayoutDashboard },
  { id: "malha", name: "Malha aérea", icon: Waypoints },
  { id: "cobertura", name: "Aeroportos", icon: MapPin },
  { id: "voos", name: "Voos", icon: Plane },
  { id: "escala-proposta", name: "Escala proposta", icon: ClipboardList },
  { id: "tripulantes", name: "Tripulantes", icon: Users, private: true },
  { id: "escalas", name: "Escalas do TCC", icon: CalendarDays },
  { id: "disrupcoes", name: "Disrupções", icon: RadioTower },
  { id: "cadastros", name: "Cadastros do TCC", icon: Database, private: true },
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
    [inviteOpen, setInviteOpen] = useState(false),
    [tick, inc] = useState(0),
    [week, setWeek] = useState(""),
    [kind, cad] = useState("airports"),
    [err, setErr] = useState("");
  const titleRef = useRef<HTMLHeadingElement>(null),
    menuButton = useRef<HTMLButtonElement>(null);
  const [d, store] = useState<Rec | null>(null);
  useEffect(() => {
    let live = true;
    api(week ? "dashboard?week=" + week : "dashboard")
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
  }, [tick,week]);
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
  useEffect(() => {
    document.title = name + " · SkySync";
  }, [name]);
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
      <SessionWarning expiresAt={a.expires_at} />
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
            {["escala-proposta","tripulantes"].includes(page) ? <span className="badge">Planejamento SkySync</span> : ["painel", "malha", "cobertura", "voos"].includes(page) ? (
              <span className="badge">Histórico ANAC</span>
            ) : (
              <span className="badge">Cenário do TCC</span>
            )}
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
            {["painel","malha","cobertura","voos"].includes(page) ? d && (
              <label className="field">Semana da ANAC
                <select value={week || d.vra.start} onChange={e=>setWeek(e.target.value)}>
                  {d.vra.weeks.map((s:string)=><option value={s} key={s}>{period(s)}</option>)}
                </select>
              </label>
            ) : !["tripulantes","escala-proposta"].includes(page) && <span className="date-chip">
              <CalendarDays size={15} />
              23–29 nov 2026
            </span>}
          </div>
          <Feedback>{err}</Feedback>
          {!found ? (
            <Feedback>Este módulo exige acesso como Gestor.</Feedback>
          ) : !d || (week && week !== d.vra.start && ["painel","malha","cobertura","voos"].includes(page)) ? (
            !err && <p role="status">Carregando a operação…</p>
          ) : (
            <>
              {page === "painel" && <Overview d={d} go={go} />}{" "}
              {page === "malha" && <Network key={d.vra.start} info={d.vra} />}
              {page === "cobertura" && <Airports key={d.vra.start} info={d.vra} />}
              {page === "voos" && <Flights key={d.vra.start} info={d.vra} />}
              {page === "escala-proposta" && <ProposedRoster manager={manager} />}
              {page === "tripulantes" && <CrewDirectory airports={d.vra.airports} />}
              {page === "cadastros" && (
                <>
                  <div className="section-row">
                    <h2>Cadastros do cenário</h2>
                    <button
                      className="btn subtle"
                      onClick={() => setInviteOpen(true)}
                    >
                      Convidar gestor
                    </button>
                  </div>
                  {inviteOpen && (
                    <ManagerInvitation close={() => setInviteOpen(false)} />
                  )}
                  <div className="tabs" aria-label="Tipo de cadastro">
                    {[
                      ["airports", "Aeroportos"],
                      ["flights", "Voos"],
                      ["crew", "Tripulantes do cenário"],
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
                    <a className="btn subtle small" href="#tripulantes">Cadastro de tripulantes</a>
                  </div>
                  <Records key={kind} kind={kind} draft {...props} />
                </>
              )}
              {page === "escalas" && (
                <>
                  <p className="scenario-note">
                    Exercício do TCC · tripulantes e alocações de demonstração.
                  </p>
                  <Published {...props} />
                </>
              )}{" "}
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
function SessionWarning({ expiresAt }: { expiresAt: string }) {
  const [expires, setExpires] = useState(expiresAt),
    [open, setOpen] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    const warningAt = Date.parse(expires) - 5 * 60_000;
    if (!Number.isFinite(warningAt)) return;
    const timer = window.setTimeout(() => setOpen(true), Math.max(0, warningAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [expires]);
  async function extend() {
    try {
      const result = await api<{expires_at: string}>("session/extend", {});
      setExpires(result.expires_at);
      setError("");
      setOpen(false);
    } catch (e) {setError(message(e));}
  }
  return open ? <Modal title="Sua sessão vai expirar" close={() => setOpen(false)}>
    <p>Para continuar por mais oito horas e manter o formulário aberto, prolongue sua sessão.</p>
    <Feedback>{error}</Feedback>
    <button className="primary" onClick={extend}>Prolongar sessão</button>
  </Modal> : null;
}
function ManagerInvitation({ close }: { close: () => void }) {
  const { data, error } = useData<{ code: string }>("manager-invitation");
  const field = useRef<HTMLInputElement>(null);
  const [notice, setNotice] = useState("");
  async function copy() {
    if (!data) return;
    try {
      await navigator.clipboard.writeText(data.code);
      setNotice("ID copiado.");
    } catch {
      field.current?.select();
      setNotice("O ID está selecionado. Use a opção de copiar do navegador.");
    }
  }
  return (
    <Modal title="Convidar gestor" close={close}>
      <p>
        Compartilhe este código em particular com quem você autoriza a criar uma
        conta de Gestor.
      </p>
      <Feedback>{error}</Feedback>
      {data ? (
        <>
          <label className="field">
            ID global de gestor
            <input
              className="invite-input"
              readOnly
              ref={field}
              value={data.code}
              onFocus={(e) => e.target.select()}
            />
          </label>
          <div className="actions">
            <button className="btn subtle" onClick={copy}>
              Copiar ID
            </button>
          </div>
          <span role="status">{notice}</span>
        </>
      ) : (
        !error && <p role="status">Carregando convite…</p>
      )}
    </Modal>
  );
}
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
      <Brand interactive={false} />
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
        const target = pages.find(p => "#" + p.id === location.hash && (!p.private || u.role === "Gestor"));
        history.replaceState(null, "", location.pathname + (target ? "#" + target.id : ""));
        set(u);
      }}
    />
  );
}
createRoot(document.getElementById("root")!).render(<App />);
