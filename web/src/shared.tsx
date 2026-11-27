import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  FlaskConical,
  X,
} from "lucide-react";

export type Rec = Record<string, any>;
export type Role = "Gestor" | "Tripulante";
export type Account = { email: string; role: Role; expires_at: string };
export const days = [
  "23 nov · Seg",
  "24 nov · Ter",
  "25 nov · Qua",
  "26 nov · Qui",
  "27 nov · Sex",
  "28 nov · Sáb",
  "29 nov · Dom",
];
export const roles = ["Comandante", "Copiloto", "Comissário"];
export function clock(n: number) {
  return (
    String(Math.floor(n / 60) % 24).padStart(2, "0") +
    ":" +
    String(n % 60).padStart(2, "0")
  );
}
export function time(n: number) {
  return 23 + Math.floor(n / 1440) + "/11 " + clock(n);
}
export function localDate(s: string) {
  return new Date(s).toLocaleString("pt-BR", {
    timeZone: "America/Manaus",
    dateStyle: "short",
    timeStyle: "short",
  });
}
export function message(e: unknown) {
  return e instanceof Error
    ? e.message
    : "Falha de comunicação. Tente novamente.";
}
export async function api<T = Rec>(path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch("/api/" + path, {
      method: body === undefined ? "GET" : "POST",
      credentials: "same-origin",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Sem conexão com o servidor. Tente novamente.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && path !== "login" && path !== "me")
      window.dispatchEvent(new Event("session-expired"));
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "Verifique os campos e tente novamente.",
    );
  }
  return data;
}
export function useData<T>(path: string, tick = 0) {
  const [data, set] = useState<T | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    set(null);
    setError("");
    api<T>(path)
      .then((x) => {
        if (live) set(x);
      })
      .catch((e) => {
        if (live) setError(message(e));
      });
    return () => {
      live = false;
    };
  }, [path, tick]);
  return { data, error };
}
export function Feedback({
  children,
  ok = false,
}: {
  children: ReactNode;
  ok?: boolean;
}) {
  return children ? (
    <div
      className={"notice " + (ok ? "good" : "bad")}
      role={ok ? "status" : "alert"}
    >
      {ok ? <CheckCircle2 size={18} /> : <AlertCircle size={18} />}
      <div>{children}</div>
    </div>
  ) : null;
}
export function Brand({ interactive = true }: { interactive?: boolean }) {
  const [paused, setPaused] = useState(
    () => localStorage.getItem("skysync-radar-paused") === "1",
  );
  const action = paused ? "Retomar animação do radar" : "Pausar animação do radar";
  function toggleRadar() {
    const next = !paused;
    setPaused(next);
    localStorage.setItem("skysync-radar-paused", next ? "1" : "0");
  }
  return (
    <div className={interactive ? "brand brand-interactive" : "brand"}>
      <img src="/marca.svg" width="38" height="38" alt="" />
      {interactive && (
        <button type="button" className="brand-radar" onClick={toggleRadar}
          aria-label={action} title={action}>
          <svg viewBox="0 0 44 44" aria-hidden="true" focusable="false">
            <use href="/marca.svg#mostrador" />
            <use href="/marca.svg#feixe" className="radar-sweep"
              style={{ animationPlayState: paused ? "paused" : "running" }} />
          </svg>
        </button>
      )}
      <span>
        Sky<span className="brand-accent">Sync</span>
      </span>
    </div>
  );
}
export function Demo() {
  return (
    <span className="badge">
      <FlaskConical size={14} /> Demonstração
    </span>
  );
}
const themeOptions = [["light","Claro"],["dark","Escuro"],["system","Tema do dispositivo"]] as const;
export function Theme() {
  const [choice,choose]=useState(() => {
    const stored=localStorage.getItem("skysync-theme");
    return themeOptions.some(([id])=>id===stored) ? stored : "system";
  });
  useLayoutEffect(()=>{
    const preference=window.matchMedia("(prefers-color-scheme: dark)");
    const apply=()=>{document.documentElement.dataset.theme=choice==="system" ? (preference.matches?"dark":"light") : choice!;};
    apply();
    localStorage.setItem("skysync-theme",choice!);
    if(choice==="system")preference.addEventListener("change",apply);
    return ()=>preference.removeEventListener("change",apply);
  },[choice]);
  return <fieldset className="theme-picker"><legend className="visually-hidden">Aparência</legend>
    {themeOptions.map(([id,label])=><label key={id}><input type="radio" name="aparencia" value={id} checked={choice===id} onChange={()=>choose(id)}/><span>{label}</span></label>)}</fieldset>;
}
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const el = ref.current!;
    const opener = document.activeElement;
    el.showModal();
    return () => {
      el.close();
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className="dialog-head">
        <h2>{title}</h2>
        <button className="square" onClick={close} aria-label="Fechar">
          <X size={20} />
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function Pager({
  page,
  total,
  size = 12,
  set,
}: {
  page: number;
  total: number;
  size?: number;
  set: (n: number) => void;
}) {
  return (
    <div className="pager">
      <span>
        {total} registro{total !== 1 ? "s" : ""} · página {page} de{" "}
        {Math.max(1, Math.ceil(total / size))}
      </span>
      <div>
        <button
          className="square"
          aria-label="Página anterior"
          disabled={page === 1}
          onClick={() => set(page - 1)}
        >
          <ChevronLeft size={18} />
        </button>
        <button
          className="square"
          aria-label="Próxima página"
          disabled={page * size >= total}
          onClick={() => set(page + 1)}
        >
          <ChevronRight size={18} />
        </button>
      </div>
    </div>
  );
}
export function Exports({
  kind,
  params = "",
}: {
  kind: string;
  params?: string;
}) {
  return (
    <div className="actionrow">
      {["PDF", "CSV"].map((f) => (
        <a
          className="btn subtle small"
          href={"/api/export/" + kind + "/" + f.toLowerCase() + params}
          key={f}
          download
        >
          <Download size={15} />
          {f}
        </a>
      ))}
    </div>
  );
}
export function Table({
  head,
  children,
}: {
  head: string[];
  children: ReactNode;
}) {
  return (
    <div
      className="scrolltable"
      tabIndex={0}
      aria-label="Tabela com rolagem horizontal"
    >
      <table>
        <thead>
          <tr>
            {head.map((h) => (
              <th key={h} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
export function Status({ value }: { value: string }) {
  const bad = [
    "Bloqueada",
    "Falha",
    "Sem solução",
    "Cancelado",
    "Afetado",
    "Violação",
  ].includes(value);
  return (
    <span className={"pill " + (bad ? "amber" : "")}>
      {bad ? <AlertCircle size={13} /> : <CheckCircle2 size={13} />} {value}
    </span>
  );
}
export function Scope({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="panel">
      <h2>{title}</h2>
      {children}
    </section>
  );
}
const operatorNames: Record<string,string> = { AZU:"Azul", GLO:"GOL", TAM:"LATAM Brasil" };
export const companyLabel = (code:string) => operatorNames[code] ? operatorNames[code]+" ("+code+")" : code;

