import { useState } from "react";
import { api, Feedback, message, Pager, Table, useData } from "./shared";

type Person = {
  id: string;
  first_name: string;
  last_name: string;
  role: string;
  base: string;
  status: string;
};
type Summary = { total: number; new: number; existing: number; status: Record<string, number> };

export function CrewDirectory() {
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");
  const [tick, refresh] = useState(0);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Summary | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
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
      <h2>Pré-cadastro de tripulantes</h2>
      <p>O TXT reúne matrícula, nome, cargo, base e status. Para entrar no planejamento de escalas, cada pessoa precisa ter habilitações e histórico de jornada validados.</p>
      <label className="field">
        Arquivo de tripulantes (.txt)
        <input type="file" accept=".txt,text/plain" disabled={busy} onChange={e => {
          setFile(e.target.files?.[0] ?? null);
          setPreview(null);
          setNotice("");
          setError("");
        }} />
      </label>
      <div role="status">
        {preview && <p>{preview.total} registros · {preview.new} novos · {preview.existing} já cadastrados. Disponíveis: {preview.status["Disponível"] ?? 0}. Reserva: {preview.status["Reserva"] ?? 0}.</p>}
        {notice && <p>{notice}</p>}
      </div>
      <Feedback>{error}</Feedback>
      <button className="primary small" disabled={!file || busy} onClick={() => submit(Boolean(preview))}>
        {busy ? "Aguarde…" : preview ? "Confirmar importação" : "Validar TXT"}
      </button>
      <h3>Tripulantes cadastrados pelo TXT</h3>
      <div className="filters"><label>Buscar no pré-cadastro
        <input value={query} maxLength={120} placeholder="Matrícula, nome, cargo, base ou status"
          onChange={e => { setQuery(e.target.value); setPage(1); }} />
      </label></div>
      <Feedback>{listError}</Feedback>
      <p role="status">{data ? `${data.total} registros encontrados.` : listError ? "" : "Consultando…"}</p>
      {data && data.total > 0 && <>
        <Table head={["Matrícula", "Nome", "Cargo", "Base", "Status no TXT"]}>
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
