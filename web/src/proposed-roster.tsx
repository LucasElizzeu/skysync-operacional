import { useState } from "react";
import { Feedback, Modal, Pager, Table, useData, type Rec } from "./shared";
import { fmt } from "./history";

const moment = (stamp: string | null) => stamp
  ? stamp.slice(8, 10) + "/" + stamp.slice(5, 7) + " " + stamp.slice(11, 16)
  : "Sem horário";

export function ProposedRoster({ manager }: { manager: boolean }) {
  const [scope, setScope] = useState("assigned");
  const [airport, setAirport] = useState("");
  const [member, setMember] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Rec | null>(null);
  const params = new URLSearchParams({scope, airport, member, page:String(page)});
  const {data, error} = useData<Rec>("vra-proposal?" + params);
  const summary = data?.summary;
  return <section className="panel">
    <h2>Distribuição nos voos da ANAC</h2>
    <p>Os horários e trechos vêm do histórico VRA. O SkySync propôs as equipes com o pré-cadastro acadêmico de tripulantes.</p>
    {summary && <>
      <p><strong>{fmt(summary.assigned)} etapas com equipe</strong> de {fmt(summary.performed)} realizadas.
        {" "}{fmt(summary.uncovered)} ficaram sem equipe. As {fmt(summary.cancelled)} canceladas ficam fora da distribuição.</p>
      <p>{fmt(summary.used)} de {fmt(summary.participants)} pessoas receberam trechos, incluindo {fmt(summary.reserves_used)} da reserva.</p>
    </>}
    <details><summary>Como a distribuição foi feita</summary>
      <p>Cada equipe reúne um comandante, um copiloto e quatro tripulantes de cabine em uma ida e volta da mesma companhia, com início e término na base informada no TXT. A escolha prioriza quem recebeu menos jornadas. Em caso de empate, têm preferência os disponíveis.</p>
      <p>O cálculo usa os horários realizados em Brasília. A conexão mínima é de 30 minutos. Cada pessoa recebe até uma rotação por dia, cinco na semana, com pelo menos 12 horas entre jornadas. A proposta considera no máximo 8 horas de voo e 9 horas de jornada por rotação e 44 horas de jornada na semana.</p>
      <p>O TXT não informa vínculo com a companhia, habilitações, folgas pessoais nem histórico anterior de jornada. A escala efetivamente cumprida só pode ser confirmada pela operadora.</p>
    </details>
    <div className="filters">
      <label>Cobertura<select aria-label="Cobertura" value={scope} onChange={e=>{setScope(e.target.value);setPage(1);}}>
        <option value="assigned">Com equipe proposta</option><option value="uncovered">Sem equipe proposta</option><option value="all">Todas as etapas realizadas</option>
      </select></label>
      <label>Aeroporto (IATA)<input maxLength={3} placeholder="Ex.: MAO" value={airport}
        onChange={e=>{setAirport(e.target.value.toUpperCase().trim());setPage(1);}} /></label>
      {manager && <label>Matrícula do TXT<input value={member} maxLength={20} placeholder="Ex.: 0001"
        onChange={e=>{setMember(e.target.value.trim());setPage(1);}} /></label>}
    </div>
    <Feedback>{error}</Feedback>
    <p role="status">{error ? "" : !data ? "Consultando…" : !summary ? "A proposta aguarda o lote de tripulantes e a semana de referência." : fmt(data.total)+" etapas encontradas."}</p>
    {data && data.total>0 && <>
      <Table head={["Voo","Trecho","Partida · Brasília","Chegada · Brasília","Equipe proposta"]}>
        {data.items.map((f:Rec)=><tr key={f.id}>
          <td>{f.company} {f.number}</td><td>{f.origin} → {f.dest}</td>
          <td>{moment(f.dep)}</td><td>{moment(f.arr)}</td>
          <td>{f.seats === 0 ? "Sem equipe proposta" : manager ?
            <button className="linkbtn" aria-label={`Ver equipe proposta de ${f.company} ${f.number}, ${f.origin} a ${f.dest}, ${moment(f.dep)}`}
              onClick={()=>setSelected(f)}>Ver {f.seats} tripulantes</button> : f.seats+" tripulantes"}</td>
        </tr>)}
      </Table>
      <Pager page={page} total={data.total} size={20} set={setPage} />
    </>}
    {selected && <Modal title="Equipe proposta" close={()=>setSelected(null)}>
      <p>{selected.company} {selected.number} · {selected.origin} → {selected.dest} · {moment(selected.dep)} (Brasília)</p>
      <Table head={["Matrícula","Nome","Função","Base","Status no TXT"]}>
        {selected.crew.map((p:Rec)=><tr key={p.id}><td>{p.id}</td><td>{p.first_name} {p.last_name}</td><td>{p.role}</td><td>{p.base}</td><td>{p.status}</td></tr>)}
      </Table>
    </Modal>}
  </section>;
}
