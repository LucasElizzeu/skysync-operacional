import { useState } from "react";
import { api, Feedback, message, Modal, Pager, Table, useData, type Rec } from "./shared";
import { fmt, period } from "./history";

const moment = (stamp: string | null) => stamp
  ? stamp.slice(8, 10) + "/" + stamp.slice(5, 7) + " " + stamp.slice(11, 16)
  : "Sem horário";

export function ProposedRoster({ manager }: { manager: boolean }) {
  const [scope, setScope] = useState("assigned");
  const [airport, setAirport] = useState("");
  const [member, setMember] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Rec | null>(null);
  const [tick, setTick] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [calcError, setCalcError] = useState("");
  const params = new URLSearchParams({scope, airport, member, page:String(page)});
  const {data, error} = useData<Rec>("vra-proposal?" + params, tick);
  const [confirm,setConfirm]=useState(false);
  const summary = data?.summary;
  async function recalculate() {
    if (busy) return;
    setBusy(true);
    setNotice("");
    setCalcError("");
    try {
      const result = await api<Rec>("vra-proposal/recalculate", {});
      setPage(1);
      setTick(v => v + 1);
      setNotice(`Proposta recalculada com ${fmt(result.participants)} tripulantes no cadastro e ${fmt(result.assigned)} etapas com equipe.`);
    } catch (e) {
      setCalcError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return <section className="panel">
    <div className="section-row"><h2>Distribuição nos voos da ANAC</h2>
      {manager && <button className="primary" disabled={busy} onClick={recalculate}>{busy ? "Recalculando…" : "Recalcular proposta"}</button>}
    </div>
    <p>Os trechos e horários realizados vêm do histórico VRA da ANAC. As equipes são uma proposta de planejamento do SkySync.</p>
    {manager && <a className="linkbtn" href="#simulador">Simular uma disrupção com CP-SAT</a>}
    <Feedback>{calcError}</Feedback><Feedback ok>{notice}</Feedback>
    {summary && manager && <button className="btn subtle" onClick={()=>setConfirm(true)}>Publicar escalas individuais</button>}
    {confirm && summary && <Modal title="Publicar escalas individuais" close={()=>setConfirm(false)}>
      <p>{period(summary.start)} · {fmt(summary.used)} tripulantes · {fmt(summary.assigned)} trechos com equipe. Cada pessoa receberá somente as próprias jornadas. Esta publicação substitui a distribuição de voos publicada para essa semana.</p>
      <button disabled={busy} className="primary" onClick={async()=>{setBusy(true);setCalcError("");try{const r=await api("vra-proposal/publish",{crew_sha256:summary.crew_sha256});setNotice(r.changed?fmt(r.changed)+" jornadas atualizadas.":"Esta distribuição já está publicada.");}catch(e){setCalcError(message(e));}finally{setBusy(false);setConfirm(false);}}}>Confirmar publicação</button></Modal>}
    {summary && <>
      <p>Semana da proposta · {period(summary.start)}</p>
      <p><strong>{fmt(summary.assigned)} etapas com equipe</strong> de {fmt(summary.performed)} realizadas.
        {" "}{fmt(summary.uncovered)} ficaram sem equipe. As {fmt(summary.cancelled)} canceladas ficam fora da distribuição.</p>
      <p>{fmt(summary.used)} de {fmt(summary.participants)} pessoas receberam trechos, incluindo {fmt(summary.reserves_used)} da reserva.</p>
    </>}
    <details><summary>Como a distribuição foi feita</summary>
      <p>Cada matrícula recebe somente voos da companhia vinculada ao cadastro. A equipe de cada companhia parte de sua base e retorna após duas a quatro etapas, com um comandante, um copiloto e quatro tripulantes de cabine. Se faltar alguém da operadora na função necessária, a etapa fica sem equipe.</p>
      {summary?.rotations && <p>A proposta reúne {fmt(summary.rotations["2"] || 0)} jornadas de duas etapas, {fmt(summary.rotations["3"] || 0)} de três e {fmt(summary.rotations["4"] || 0)} de quatro.
        {" "}A distribuição das funções por companhia e base e o limite de cinco jornadas por pessoa permitem até {fmt(summary.max_rotations)} jornadas completas. Os destinos e horários determinam quantas etapas cabem em cada uma.</p>}
      <p>O cálculo usa os horários realizados em Brasília. A conexão mínima é de 30 minutos. Cada pessoa recebe até uma rotação por dia, cinco na semana, com pelo menos 12 horas entre jornadas. A proposta considera no máximo 8 horas de voo e 9 horas de jornada por rotação e 44 horas de jornada na semana.</p>
      <p>O planejamento usa a companhia que o gestor vinculou à matrícula. A confirmação de quem operou cada voo, das habilitações e das folgas depende dos registros da operadora.</p>
    </details>
    <div className="filters">
      <label>Cobertura<select aria-label="Cobertura" value={scope} onChange={e=>{setScope(e.target.value);setPage(1);}}>
        <option value="assigned">Com equipe proposta</option><option value="uncovered">Sem equipe proposta</option><option value="all">Todas as etapas realizadas</option>
      </select></label>
      <label>Aeroporto (IATA)<input maxLength={3} placeholder="Ex.: MAO" value={airport}
        onChange={e=>{setAirport(e.target.value.toUpperCase().trim());setPage(1);}} /></label>
      {manager && <label>Matrícula do tripulante<input value={member} maxLength={20} placeholder="Ex.: 0001"
        onChange={e=>{setMember(e.target.value.trim());setPage(1);}} /></label>}
    </div>
    <Feedback>{error}</Feedback>
    <p role="status">{error ? "" : !data ? "Consultando…" : !summary ? "Aguardando a primeira distribuição de equipes para a semana de referência." : fmt(data.total)+" etapas encontradas."}</p>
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
      <Table head={["Matrícula","Nome","Função","Base","Situação"]}>
        {selected.crew.map((p:Rec)=><tr key={p.id}><td>{p.id}</td><td>{p.first_name} {p.last_name}</td><td>{p.role}</td><td>{p.base}</td><td>{p.status}</td></tr>)}
      </Table>
    </Modal>}
  </section>;
}
