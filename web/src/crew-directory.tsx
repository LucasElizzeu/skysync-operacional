import { InviteMember, MemberPeriod } from "./personal";
import { useState, type FormEvent } from "react";
import { api, companyLabel, Feedback, message, Modal, Pager, Table, useData } from "./shared";

type Person = {
  id: string;
  first_name: string;
  last_name: string;
  role: string;
  base: string;
  status: string;
  company: string | null;
};
type Summary = { total: number; new: number; existing: number; status: Record<string, number> };

type Airport = { iata: string; city: string };

function CompanyField({ companies }: { companies: string[] }) {
  return <label className="field">Companhia operadora<select name="company" required defaultValue="">
    <option value="">Selecione a companhia</option>
    {companies.map(code=><option key={code} value={code}>{companyLabel(code)}</option>)}
  </select></label>;
}

function LinkCompany({person,companies,close,saved}:{person:Person;companies:string[];close:()=>void;saved:(message:string)=>void}) {
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  async function save(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const company=String(new FormData(e.currentTarget).get("company"));
    setBusy(true);
    try {
      const result=await api<{withdrawn:number}>("crew-directory/"+person.id+"/company",{company});
      const correction = result.withdrawn ? `O vínculo retirou ${result.withdrawn} ${result.withdrawn===1 ? "jornada incompatível" : "jornadas incompatíveis"}. ` : "";
      saved(`Matrícula ${person.id} vinculada a ${companyLabel(company)}. ${correction}Recalcule a proposta para distribuir os voos.`);
    } catch(err) {setError(message(err));} finally {setBusy(false);}
  }
  return <Modal title="Vincular companhia" close={close}><form onSubmit={save}>
    <p>{person.first_name} {person.last_name} · matrícula {person.id}</p><CompanyField companies={companies}/>
    <p>Ao confirmar, jornadas publicadas que incluam voos de outra companhia serão retiradas da escala. O tripulante verá a mudança no histórico.</p>
    <Feedback>{error}</Feedback><button className="primary" disabled={busy}>Confirmar vínculo</button>
  </form></Modal>;
}

function NewMember({ airports, companies, close, saved }: { airports: Airport[]; companies:string[]; close: () => void; saved: (id: string) => void }) {
  const [registrationKey] = useState(() => crypto.randomUUID());
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError("");
    try {
      const result = await api<{id: string}>("crew-directory", {...data, registration_key: registrationKey});
      saved(result.id);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return <Modal title="Cadastrar tripulante" close={close}>
    <form onSubmit={save}>
      <p>O SkySync gera a matrícula ao salvar o cadastro.</p>
      <div className="fields-two">
        <label className="field">Nome<input name="first_name" required maxLength={120} /></label>
        <label className="field">Sobrenome<input name="last_name" required maxLength={120} /></label>
        <label className="field">Cargo<select name="role" aria-label="Cargo" required defaultValue="">
          <option value="">Selecione o cargo</option>{["Comandante","Copiloto","Tripulante de Cabine"].map(r=><option key={r}>{r}</option>)}
        </select></label>
        <CompanyField companies={companies}/>
        <label className="field">Base<select name="base" aria-label="Base" required defaultValue="">
          <option value="">Selecione o aeroporto</option>{airports.map(a=><option key={a.iata} value={a.iata}>{a.iata} · {a.city}</option>)}
        </select></label>
        <label className="field">Situação<select name="status" aria-label="Situação" defaultValue="Disponível">
          <option>Disponível</option><option>Reserva</option>
        </select></label>
      </div>
      <Feedback>{error}</Feedback>
      <button className="primary" disabled={busy}>{busy ? "Salvando…" : "Salvar tripulante"}</button>
    </form>
  </Modal>;
}

export function CrewDirectory({ airports }: { airports: Airport[] }) {
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");
  const [tick, refresh] = useState(0);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Summary | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [action,setAction]=useState<{kind:"invite"|"period"|"company";person:Person}|null>(null);
  const [creating, setCreating] = useState(false);
  const { data, error: listError } = useData<{ total: number; items: Person[]; companies:string[] }>(
    "crew-directory?" + new URLSearchParams({ q: query, page: String(page) }), tick,
  );

  async function submit(confirm: boolean) {
    if (!file || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      if (file.size > 2000000) throw new Error("Selecione um arquivo de até 2 MB.");
      const result = await api<Summary>("crew-directory/import", { content: await file.text(), confirm });
      if (confirm) {
        setPreview(null);
        setNotice(`Importação concluída. ${result.new} incluídos e ${result.existing} já cadastrados.`);
        setPage(1);
        refresh(n => n + 1);
      } else {
        setPreview(result);
      }
    } catch (e) {
      setError(message(e));
      setPreview(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <div className="section-row"><h2>Cadastro de tripulantes</h2>
        <button className="primary" onClick={()=>setCreating(true)}>Cadastrar tripulante</button>
      </div>
      {action?.kind==="invite" && <InviteMember person={action.person} close={()=>setAction(null)}/>}
      {action?.kind==="period" && <MemberPeriod person={action.person} close={()=>setAction(null)} done={()=>{setAction(null);setNotice("Publicação conferida e salva.");}}/>}
      {action?.kind==="company" && <LinkCompany person={action.person} companies={data?.companies||[]} close={()=>setAction(null)} saved={msg=>{setAction(null);setNotice(msg);refresh(n=>n+1);}}/>}
      {creating && <NewMember airports={airports} companies={data?.companies||[]} close={()=>setCreating(false)} saved={id=>{
        setCreating(false); setQuery(id); setPage(1); refresh(n=>n+1); setError("");
        setNotice(`Cadastro salvo. Matrícula gerada: ${id}. Use Convidar na linha do tripulante para vincular a conta.`);
      }} />}
      <details><summary>Importar em lote</summary>
      <p>Após a coluna Status, inclua a coluna Companhia com o código ICAO da operadora. Cadastros novos em arquivos antigos ficam pendentes de vínculo.</p>
      <label className="field">
        Arquivo de tripulantes
        <input type="file" accept=".txt,text/plain" disabled={busy} onChange={e => {
          setFile(e.target.files?.[0] ?? null);
          setPreview(null);
          setNotice("");
          setError("");
        }} />
      </label>
      <div role="status">{preview && <p>{preview.total} registros · {preview.new} novos · {preview.existing} já cadastrados.</p>}</div>
      <button className="primary small" disabled={!file || busy} onClick={() => submit(Boolean(preview))}>
        {busy ? "Aguarde…" : preview ? "Confirmar importação" : "Validar arquivo"}
      </button>
      </details>
      <Feedback>{error}</Feedback>
      <Feedback ok>{notice}</Feedback>
      <div className="filters"><label>Buscar tripulante
        <input value={query} maxLength={120} placeholder="Matrícula, nome, cargo, base, sigla da companhia ou status"
          onChange={e => { setQuery(e.target.value); setPage(1); }} />
      </label></div>
      <Feedback>{listError}</Feedback>
      <p role="status">{data ? `${data.total} registros encontrados.` : listError ? "" : "Consultando…"}</p>
      {data && data.total > 0 && <>
        <Table head={["Matrícula", "Nome", "Cargo", "Companhia", "Base", "Situação","Ações"]}>
          {data.items.map(person => <tr key={person.id}>
            <td>{person.id}</td><td>{person.first_name} {person.last_name}</td>
            <td>{person.role}</td><td>{person.company ? companyLabel(person.company) : <button className="linkbtn" aria-label={"Vincular companhia de "+person.first_name+" · "+person.id} onClick={()=>setAction({kind:"company",person})}>Vincular companhia</button>}</td>
            <td>{person.base}</td><td>{person.status}</td><td><button className="linkbtn" aria-label={"Convidar "+person.first_name+" · "+person.id} onClick={()=>setAction({kind:"invite",person})}>Convidar</button> <button className="linkbtn" aria-label={"Publicar período para "+person.first_name+" · "+person.id} onClick={()=>setAction({kind:"period",person})}>Publicar período</button></td>
          </tr>)}
        </Table>
        <Pager page={page} total={data.total} size={20} set={setPage} />
      </>}
    </section>
  );
}
