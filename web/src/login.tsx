import { useEffect, useRef, useState, type FormEvent } from "react";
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
}: {
  onLogin: (a: Account) => void;
}) {
  const { data: referenceInfo, error: referenceError } =
    useData<Rec>("vra/info");
  const [registering, setRegistering] = useState(
      location.hash === "#criar-conta",
    ),
    [role, setRole] = useState<Role>(registering ? "Tripulante" : "Gestor"),
    [email, em] = useState(""),
    [password, pw] = useState(""),
    [confirmation, confirm] = useState(""),
    [managerId, setManagerId] = useState(""),
    [show, vis] = useState(false),
    [busy, pending] = useState(false),
    [error, err] = useState("");
  const title = registering ? "Criar conta no SkySync" : "Entrar no SkySync";
  const heading = useRef<HTMLHeadingElement>(null);
  const previousMode = useRef(registering);
  useEffect(() => {
    document.title = title;
    if (previousMode.current !== registering) heading.current?.focus();
    previousMode.current = registering;
  }, [registering, title]);
  useEffect(() => {
    function navigate() {
      const create = location.hash === "#criar-conta";
      setRegistering(create);
      setRole(create ? "Tripulante" : "Gestor");
      pw("");
      confirm("");
      setManagerId("");
      vis(false);
      err("");
    }
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  async function submit(e: FormEvent) {
    e.preventDefault();
    err("");
    if (registering && password !== confirmation) {
      err("As senhas precisam ser iguais.");
      return;
    }
    pending(true);
    try {
      const credentials = { email: email.trim(), password, role };
      const account = registering
        ? await api<Account>("register", {
            ...credentials,
            ...(role === "Gestor" ? { manager_id: managerId.trim() } : { invitation: managerId.trim() }),
          })
        : await api<Account>("login", credentials);
      onLogin(account);
    } catch (e) {
      err(message(e));
    } finally {
      pending(false);
    }
  }
  return (
    <div className="login-page">
      <a
        className="skip"
        href="#acesso"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("acesso")?.focus();
        }}
      >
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
          <Theme />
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
              Voos registrados pela ANAC entre os aeroportos do cadastro na semana mais recente disponível.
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
                  referenceInfo ? fmt(referenceInfo.counts.REALIZADO ?? 0) : "…",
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
                  ANAC · Voo Regular Ativo · {period(referenceInfo.start)}
                </a>
              )}
            </small>
          </div>
        </aside>
        <section className="login-form" id="acesso" tabIndex={-1}>
          <div className="overline">
            <span className="line" /> ACESSO À PLATAFORMA
          </div>
          <h1 ref={heading} tabIndex={-1}>{title}</h1>
          <p className="intro">
            {registering
              ? "Escolha o perfil da sua nova conta."
              : "Selecione seu perfil e informe suas credenciais."}
          </p>
          <form onSubmit={submit}>
            <fieldset className="roles">
              <legend>Perfil de acesso</legend>
              <div className="role-grid">
                {(["Gestor", "Tripulante"] as Role[]).map((r) => (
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
                        setManagerId("");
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
                        ? "Cadastro de tripulantes, convites e publicação de escalas."
                        : "Minha escala, próxima jornada e mudanças publicadas."}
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
                  maxLength={180}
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
                autoComplete={registering ? "new-password" : "current-password"}
                aria-describedby={registering ? "senha-ajuda" : undefined}
                minLength={registering ? 12 : undefined}
                maxLength={256}
                type={show ? "text" : "password"}
                value={password}
                onChange={(e) => pw(e.target.value)}
                placeholder={
                  registering ? "Pelo menos 12 caracteres" : "Digite sua senha"
                }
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
            {registering && (
              <div className="registration-fields">
                <small className="muted" id="senha-ajuda">Use uma senha com pelo menos 12 caracteres.</small>
                <label className="field">
                  Confirmar senha
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={confirmation}
                    aria-invalid={error === "As senhas precisam ser iguais." || undefined}
                    aria-describedby={error === "As senhas precisam ser iguais." ? "erro-acesso" : undefined}
                    onChange={(e) => confirm(e.target.value)}
                    maxLength={256}
                    required
                  />
                </label>
                {(
                  <label className="field">
                    {role==="Gestor" ? "ID global de gestor" : "Convite individual do gestor"}
                    <input
                      type="password"
                      value={managerId}
                      autoComplete="off"
                      maxLength={128}
                      onChange={(e) => setManagerId(e.target.value)}
                      required
                      aria-label={role==="Gestor"?"ID global de gestor":"Convite individual do gestor"}
                      aria-invalid={error.startsWith("ID global") || undefined}
                      aria-describedby={error.startsWith("ID global") ? "convite-ajuda erro-acesso" : "convite-ajuda"}
                    />
                    <small className="muted" id="convite-ajuda">
                      {role==="Gestor"?"Peça o código de convite a um gestor do SkySync.":"Use o e-mail para o qual o gestor emitiu o convite da sua matrícula."}
                    </small>
                  </label>
                )}
              </div>
            )}
            <div id="erro-acesso"><Feedback>{error || referenceError}</Feedback></div>
            <button className="primary login-submit" disabled={busy}>
              <ShieldCheck size={18} />
              {registering
                ? busy
                  ? "Criando conta…"
                  : "Criar conta de " + role
                : busy
                  ? "Validando acesso…"
                  : "Entrar como " + role}
            </button>
          </form>
          <p className="account-switch">
            {registering ? "Já tem uma conta? " : "Primeiro acesso? "}
            <a href={registering ? "#entrar" : "#criar-conta"}>
              {registering ? "Entrar" : "Criar conta"}
            </a>
          </p>
          {!registering && referenceInfo?.demo_credentials && (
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
                  {fmt(referenceInfo.counts.REALIZADO ?? 0)} etapas realizadas ·{" "}
                  {period(referenceInfo.start)}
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
