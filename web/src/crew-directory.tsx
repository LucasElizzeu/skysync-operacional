import { useState, type FormEvent } from "react";
import { api, Feedback, message, Modal, Pager, Table, useData } from "./shared";

type Person = {
  id: string;
  first_name: string;
  last_name: string;
  role: string;
  base: string;
  status: string;
};
type Summary = { total: number; new: number; existing: number; status: Record<string, number> };

type Airport = { iata: string; city: string };

function NewMember({ airports, close, saved }: { airports: Airport[]; close: () => void; saved: (id: string) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError("");
    try {
      const result = await api<{id: string}>("crew-directory", data);
      saved(result.id);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return <Modal title="Cadastrar tripulante" close={close}>
    <form onSubmit={save}>
      <div className="fields-two">
        <label className="field">Matrícula<input name="id" required inputMode="numeric" pattern="[0-9]{1,20}" maxLength={20} title="Use de 1 a 20 dígitos" /></label>
        <label className="field">Cargo<select name="role" aria-label="Cargo" required defaultValue="">
          <option value="">Selecione o cargo</option>{["Comandante","Copiloto","Tripulante de Cabine"].map(r=><option key={r}>{r}</option>)}
        </select></label>
        <label className="field">Nome<input name="first_name" required maxLength={120} /></label>
        <label className="field">Sobrenome<input name="last_name" required maxLength={120} /></label>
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
  const [creating, setCreating] = useState(false);
  const { data, error: listError } = useData<{ total: number; items: Person[] }>(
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
      {creating && <NewMember airports={airports} close={()=>setCreating(false)} saved={id=>{
        setCreating(false); setQuery(id); setPage(1); refresh(n=>n+1); setError("");
        setNotice(`Tripulante ${id} cadastrado. Para incluí-lo no planejamento, recalcule em Escala proposta.`);
      }} />}
      <details><summary>Importar em lote</summary>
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
        <input value={query} maxLength={120} placeholder="Matrícula, nome, cargo, base ou status"
          onChange={e => { setQuery(e.target.value); setPage(1); }} />
      </label></div>
      <Feedback>{listError}</Feedback>
      <p role="status">{data ? `${data.total} registros encontrados.` : listError ? "" : "Consultando…"}</p>
      {data && data.total > 0 && <>
        <Table head={["Matrícula", "Nome", "Cargo", "Base", "Situação"]}>
          {data.items.map(person => <tr key={person.id}>
            <td>{person.id}</td><td>{person.first_name} {person.last_name}</td>
            <td>{person.role}</td><td>{person.base}</td><td>{person.status}</td>
          </tr>)}
        </Table>
        <Pager page={page} total={data.total} size={20} set={setPage} />
      </>}
    </section>
  );
}
