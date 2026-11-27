import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  ChevronRight,
  ClipboardList,
  LayoutDashboard,
  LogOut,
  Menu,
  Plane,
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
import { PersonalRoster } from "./personal";
import { Login } from "./login";
import { Airports, Flights, Network, Overview, period } from "./history";
import { MapPin } from "lucide-react";
import { CrewDirectory } from "./crew-directory";
import { ProposedRoster } from "./proposed-roster";
import { RosterSimulator } from "./roster-simulator";
import { Audit } from "./operations";
import "./style.css";
import "./navy.css";

const pages = [
  { id: "painel", name: "Painel operacional", icon: LayoutDashboard },
  { id: "malha", name: "Malha aérea", icon: Waypoints },
  { id: "cobertura", name: "Aeroportos", icon: MapPin },
  { id: "voos", name: "Voos", icon: Plane },
  { id: "escala-proposta", name: "Escala proposta", icon: ClipboardList },
  { id: "simulador", name: "Disrupções e CP-SAT", icon: Activity, private: true },
  { id: "tripulantes", name: "Tripulantes", icon: Users, private: true },
  { id: "auditoria", name: "Auditoria", icon: ClipboardList, private: true },
];
function Console({
  a,
  logout,
}: {
  a: Account;
  logout: () => void;
}) {
  const manager = a.role === "Gestor",
    [page, setPage] = useState(location.hash.slice(1) || "painel"),
    [menu, open] = useState(false),
    [inviteOpen, setInviteOpen] = useState(false),
    
    [week, setWeek] = useState(""),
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
  }, [week]);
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
    };
  const allowed = pages.filter((p) => manager || !p.private),
    found = allowed.find((p) => p.id === page),
    name =
      page === "disrupcoes" && !manager
        ? "Alertas"
        : found?.name || "Acesso restrito";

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
              <span className="badge">Gestão de escalas</span>
            )}
            <Theme />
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
            ) : null}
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
              {page === "simulador" && manager && <RosterSimulator />}
              {page === "tripulantes" && <CrewDirectory airports={d.vra.airports} />}
              {page==="tripulantes" && <button className="btn subtle" onClick={()=>setInviteOpen(true)}>Convidar gestor</button>}
              {inviteOpen && <ManagerInvitation close={()=>setInviteOpen(false)}/>}
              {page === "auditoria" && <Audit tick={0} />}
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
    [loading, load] = useState(true);
  useEffect(() => {
    api<Account>("me")
      .then(set)
      .catch(() => {})
      .finally(() => load(false));
    const expired = () => set(null);
    window.addEventListener("session-expired", expired);
    return () => window.removeEventListener("session-expired", expired);
  }, []);
  const leave=()=>{history.replaceState(null,"",location.pathname);set(null);};
  return loading ? (
    <main className="splash" role="status">
      <Brand interactive={false} />
      Carregando acesso…
    </main>
  ) : a ? (
    a.role==="Tripulante" ? <><SessionWarning expiresAt={a.expires_at}/><PersonalRoster leave={leave}/></> : <Console a={a} logout={leave}/>
  ) : (
    <Login
      onLogin={(u) => {
        const target = pages.find(p => "#" + p.id === location.hash && (!p.private || u.role === "Gestor"));
        history.replaceState(null, "", location.pathname + (u.role==="Tripulante" ? "#minha-escala" : target ? "#" + target.id : ""));
        set(u);
      }}
    />
  );
}
createRoot(document.getElementById("root")!).render(<App />);
