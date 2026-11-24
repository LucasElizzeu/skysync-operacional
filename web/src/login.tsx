import { useState, type FormEvent } from "react";
import {
  Activity,
  ArrowDownToLine,
  BookOpen,
  Check,
  ChevronDown,
  Compass,
  Eye,
  EyeOff,
  KeyRound,
  LockKeyhole,
  Mail,
  RadioTower,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";
import {
  api,
  Brand,
  Feedback,
  message,
  Theme,
  type Account,
  type Role,
  type Rec,
  useData,
} from "./shared";
import { WeekMap, fmt, period } from "./history";
export function Login({
  onLogin,
  dark,
  toggle,
}: {
  onLogin: (a: Account) => void;
  dark: boolean;
  toggle: () => void;
}) {
  const { data: referenceInfo, error: referenceError } =
    useData<Rec>("vra/info");
  const [role, setRole] = useState<Role>("Gestor"),
    [email, em] = useState(""),
    [password, pw] = useState(""),
    [show, vis] = useState(false),
    [busy, pending] = useState(false),
    [error, err] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    err("");
    pending(true);
    try {
      onLogin(await api<Account>("login", { email, password, role }));
    } catch (e) {
      err(message(e));
    } finally {
      pending(false);
    }
  }
  return (
    <div className="login-page">
      <a className="skip" href="#acesso">
        Ir para o acesso
      </a>
      <header className="landing-head">
        <div className="brand-line">
          <Brand />
          <span className="separator" />
          <span className="platform">Operações aéreas</span>
        </div>
        <div className="actionrow">
          <span className="badge">Histórico ANAC</span>
          <Theme dark={dark} toggle={toggle} />
        </div>
      </header>
      <main className="login-grid">
        <aside
          className="map-card"
          aria-label="Malha aérea da semana histórica"
        >
          <div className="map-top">
            <div className="map-overline">
              <RadioTower size={15} /> CENTRO DE OPERAÇÕES
            </div>
            <h2>
              Malha aérea
              <br />
              <span>brasileira.</span>
            </h2>
            <p>
              Voos registrados pela ANAC entre os aeroportos do cadastro, de 21
              a 27 de setembro de 2026.
            </p>
          </div>
          <div className="map-art">
            {referenceInfo && <WeekMap info={referenceInfo} />}
          </div>
          <div className="map-bottom">
            <div className="map-caption">
              <span>
                Aeroportos do cadastro · seleção de ligações realizadas
              </span>
              <Compass size={17} />
            </div>
            <div className="map-stats">
              {[
                [referenceInfo?.airports.length ?? "…", "No cadastro"],
                [referenceInfo?.active_airports ?? "…", "Com voos realizados"],
                [
                  referenceInfo ? fmt(referenceInfo.counts.REALIZADO) : "…",
                  "Etapas realizadas",
                ],
              ].map(([n, t]) => (
                <div key={t}>
                  <strong>{n}</strong>
                  <small>{t}</small>
                </div>
              ))}
            </div>
            <small className="map-source">
              {referenceInfo && (
                <a href={referenceInfo.source}>
                  ANAC · Voo Regular Ativo · {period}
                </a>
              )}
            </small>
          </div>
        </aside>
        <section className="login-form" id="acesso">
          <div className="overline">
            <span className="line" /> ACESSO À PLATAFORMA
          </div>
          <h1>Entrar no SkySync</h1>
          <p className="intro">
            Selecione seu perfil e informe suas credenciais.
          </p>
          <form onSubmit={submit}>
            <fieldset className="roles">
              <legend>Perfil de acesso</legend>
              <div className="role-grid">
                {(["Gestor", "Leitor"] as Role[]).map((r) => (
                  <label
                    className={"role-card " + (role === r ? "chosen" : "")}
                    key={r}
                  >
                    <input
                      type="radio"
                      name="role"
                      value={r}
                      checked={role === r}
                      onChange={() => {
                        setRole(r);
                        err("");
                      }}
                    />
                    <span className="role-top">
                      <span className="role-icon">
                        {r === "Gestor" ? (
                          <SlidersHorizontal size={20} />
                        ) : (
                          <BookOpen size={20} />
                        )}
                      </span>
                      <span className="radio-mark">
                        {role === r && <Check size={12} strokeWidth={3} />}
                      </span>
                    </span>
                    <strong>Acesso {r}</strong>
                    <small>
                      {r === "Gestor"
                        ? "Cadastros, disrupções, replanejamento e publicação de escalas."
                        : "Consulta de voos, alertas e escalas publicadas."}
                    </small>
                  </label>
                ))}
              </div>
            </fieldset>
            <label className="field">
              E-mail
              <span className="input-icon">
                <Mail size={17} />
                <input
                  type="email"
                  autoComplete="username"
                  value={email}
                  onChange={(e) => em(e.target.value)}
                  placeholder="seu@email.com"
                  required
                />
              </span>
            </label>
            <label className="field" htmlFor="senha">
              Senha
            </label>
            <div className="input-icon password">
              <LockKeyhole size={17} />
              <input
                id="senha"
                autoComplete="current-password"
                type={show ? "text" : "password"}
                value={password}
                onChange={(e) => pw(e.target.value)}
                placeholder="Digite sua senha"
                required
              />
              <button
                type="button"
                className="eye"
                aria-label={show ? "Ocultar senha" : "Mostrar senha"}
                aria-pressed={show}
                title={show ? "Ocultar senha" : "Mostrar senha"}
                onClick={() => vis(!show)}
              >
                {show ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </div>
            <Feedback>{error || referenceError}</Feedback>
            <button className="primary login-submit" disabled={busy}>
              <ShieldCheck size={18} />
              {busy ? "Validando acesso…" : "Entrar como " + role}
            </button>
          </form>
          {referenceInfo?.demo_credentials && (
            <details className="demo-access">
              <summary>
                <KeyRound size={17} />
                Contas de demonstração
                <ChevronDown size={17} />
              </summary>
              <div>
                <p>Use a conta do perfil selecionado.</p>
                <code>{role.toLowerCase()}@skysync.demo</code>
                <p>
                  Senha <code>SkySync@2026</code>
                </p>
                <button
                  className="btn subtle small"
                  onClick={() => {
                    em(role.toLowerCase() + "@skysync.demo");
                    pw("SkySync@2026");
                    err("");
                  }}
                >
                  <ArrowDownToLine size={15} />
                  Preencher credenciais
                </button>
              </div>
            </details>
          )}
          <details className="mobile-map">
            <summary>
              <Compass size={16} />
              Mapa da malha brasileira
            </summary>
            {referenceInfo && (
              <>
                <WeekMap info={referenceInfo} />
                <p>
                  {referenceInfo.airports.length} aeroportos ·{" "}
                  {fmt(referenceInfo.counts.REALIZADO)} etapas realizadas ·{" "}
                  {period}
                </p>
              </>
            )}
          </details>
        </section>
      </main>
      <footer className="landing-foot">
        <span>
          <Activity size={15} /> SkySync · Planejamento de tripulações
        </span>
        <span>Horários dos voos · Brasília</span>
      </footer>
    </div>
  );
}
