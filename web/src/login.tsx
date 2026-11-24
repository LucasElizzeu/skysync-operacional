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
  Demo,
  Feedback,
  message,
  Theme,
  type Account,
  type Role,
  type Rec,
  useData,
} from "./shared";
export function Login({
  onLogin,
  dark,
  toggle,
}: {
  onLogin: (a: Account) => void;
  dark: boolean;
  toggle: () => void;
}) {
  const { data: referenceInfo } = useData<Rec>("coverage-info");
  const commercial = referenceInfo?.fixed_wing?.toLocaleString("pt-BR") || "…";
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
          <Demo />
          <Theme dark={dark} toggle={toggle} />
        </div>
      </header>
      <main className="login-grid">
        <aside className="map-card" aria-label="Malha da demonstração">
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
              Operações comerciais observadas em 2025 e voos fictícios de 23 a
              29 de novembro de 2026.
            </p>
          </div>
          <div className="map-art">
            <img
              src="/malha-brasileira.svg"
              alt="Mapa do Brasil com aeroportos nas cinco regiões e conexão Manaus, Belém e São Luís"
            />
          </div>
          <div className="map-bottom">
            <div className="map-caption">
              <span>• Locais comerciais · 2025　 ━ Rotas fictícias</span>
              <Compass size={17} />
            </div>
            <div className="map-stats">
              {[
                [commercial, "Asa fixa em 2025¹"],
                ["14", "Na semana fictícia"],
                ["259", "Voos fictícios"],
              ].map(([n, t]) => (
                <div key={t}>
                  <strong>{n}</strong>
                  <small>{t}</small>
                </div>
              ))}
            </div>
            <small className="map-source">
              ¹ {referenceInfo?.explicit_fixed} com serviço comercial explícito
              e {referenceInfo?.inferred_fixed} com indício de táxi-aéreo.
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
            <Feedback>{error}</Feedback>
            <button className="primary login-submit" disabled={busy}>
              <ShieldCheck size={18} />
              {busy ? "Validando acesso…" : "Entrar como " + role}
            </button>
          </form>
          {referenceInfo?.demo_credentials && <details className="demo-access">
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
          </details>}
          <details className="mobile-map">
            <summary>
              <Compass size={16} />
              Mapa da malha brasileira
            </summary>
            <img
              src="/malha-brasileira.svg"
              alt="Malha nacional da demonstração com 14 aeroportos nas cinco regiões"
            />
            <p>
              {commercial} locais de asa fixa observados em 2025 · 14 na escala
              fictícia
            </p>
          </details>
        </section>
      </main>
      <footer className="landing-foot">
        <span>
          <Activity size={15} /> SkySync · Planejamento de tripulações
        </span>
        <span>Horário de Manaus · UTC−4</span>
      </footer>
    </div>
  );
}
