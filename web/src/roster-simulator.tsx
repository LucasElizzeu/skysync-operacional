import { useState, type FormEvent } from "react";
import { Play } from "lucide-react";
import { api, companyLabel, Feedback, message, Table, useData } from "./shared";

const absence = "Indisponibilidade de tripulante";
type Kind = "Atraso" | "Cancelamento" | typeof absence;
type Person = {id:string; name:string; role:string};
type Flight = {id:number; company:string; number:string; origin:string; dest:string; dep:string; crew:string[]};
type Options = {version:string|null; day:string|null; days:string[]; flights:Flight[]; people:Record<string,Person>};
type Assignment = {dep:string; arr:string; crew:string[]};
type Leg = {id:string; label:string; origin:string; dest:string; status:string; before:Assignment; after:Assignment|null};
type Result = {solver:string; seconds:number; legs:Leg[]; people:Record<string,Person>; published_days?:number};
const dayLabel = (day:string) => day.slice(8,10)+"/"+day.slice(5,7)+"/"+day.slice(0,4);
const moment = (stamp:string) => dayLabel(stamp.slice(0,10))+" às "+stamp.slice(11,16);

function SimulationResult({result}:{result:Result}) {
  const {legs,people}=result;
  const crewName=(id:string)=>people[id].name+(id==="reserva-teste"?"":" · "+id);
  return <section className="panel" aria-labelledby="resultado-cpsat">
    <h2 id="resultado-cpsat">{result.published_days===undefined?"Resultado da simulação":"Disrupção registrada"}</h2>
    {result.published_days!==undefined&&<p role="status">Escala atualizada. Jornadas individuais alteradas: {result.published_days}.</p>}
    <p role="status">CP-SAT encontrou uma solução {result.solver==="OPTIMAL"?"ótima para este cenário":"viável"} em {result.seconds.toLocaleString("pt-BR",{maximumFractionDigits:3})} s.</p>
    <p>{legs.filter(l=>l.status==="Com equipe").length} com equipe · {legs.filter(l=>l.status==="Sem equipe").length} sem equipe · {legs.filter(l=>l.status==="Cancelado").length} cancelados.</p>
    <Table head={["Voo e trecho","Antes","Depois","Situação"]}>
      {legs.map(l=><tr key={l.id}><th scope="row">{l.label}<br/>{l.origin} → {l.dest}</th>
        <td>Partida {moment(l.before.dep)}<br/>Chegada {moment(l.before.arr)}</td>
        <td>{l.after?<>Partida {moment(l.after.dep)}<br/>Chegada {moment(l.after.arr)}</>:"Voo cancelado"}</td>
        <td>{l.status}</td></tr>)}
    </Table>
    <h3>Alterações na tripulação</h3>
    {legs.map(l=>{
      const after=l.after?.crew||[];
      const out=l.before.crew.filter(c=>!after.includes(c)), added=after.filter(c=>!l.before.crew.includes(c));
      return <div className="crew-change" key={l.id}><strong>{l.label} · {l.origin} → {l.dest}</strong>
        {!out.length&&!added.length&&<p>Equipe mantida.</p>}
        {out.length>0&&<p>Saem do trecho · {out.map(crewName).join(", ")}</p>}
        {added.length>0&&<p>Entram no trecho · {added.map(crewName).join(", ")}</p>}
        {l.status==="Sem equipe"&&<p>O motor não encontrou uma equipe completa dentro dos limites da jornada.</p>}
        <details><summary>Ver equipe antes e depois</summary>
          <p>Antes · {l.before.crew.map(crewName).join(", ")}</p>
          <p>Depois · {after.length?after.map(crewName).join(", "):l.status}</p>
        </details></div>;
    })}
  </section>;
}

export function RosterSimulator() {
  const [preview,setPreview]=useState(false), [search,setSearch]=useState("");
  const [requestId,setRequestId]=useState(()=>crypto.randomUUID());
  const [day,setDay]=useState(""), [flightId,setFlight]=useState(0);
  const [kind,setKind]=useState<Kind>("Atraso"), [delay,setDelay]=useState("60");
  const [member,setMember]=useState(""), [reserve,setReserve]=useState(false);
  const [tick,reload]=useState(0), [busy,setBusy]=useState(false);
  const [error,setError]=useState(""), [result,setResult]=useState<Result|null>(null);
  const {data,error:loadError}=useData<Options>((preview?"simulador":"operacao/voos")+(day?"?day="+day:""),tick);
  const term=search.trim().toUpperCase().replace(/\s/g,"");
  const flights=(data?.flights||[]).filter(f=>(kind!==absence||f.crew.length>0)&&
    (!term||(f.company+f.number).includes(term)||f.origin.includes(term)||f.dest.includes(term)));
  const selected=flights.find(f=>f.id===flightId)||flights[0];
  const cid=selected?.crew.includes(member)?member:selected?.crew[0];
  function reset() {setResult(null);setError("");setRequestId(crypto.randomUUID());}
  async function simulate(e:FormEvent) {
    e.preventDefault();
    if (busy||!data?.version||!selected) return;
    setResult(null);setError("");setBusy(true);
    try {
      const next=await api<Result>(preview?"simulador":"operacao/disrupcoes",{version:data.version,flight_id:selected.id,kind,
        ...(!preview?{request_id:requestId}:{}),
        ...(kind==="Atraso"?{delay:Number(delay)}:{}),
        ...(kind===absence?{member_id:cid,test_reserve:preview&&reserve}:{})});
      setResult(next);
      if (!preview) reload(t=>t+1);
    } catch(e) {setError(message(e));} finally {setBusy(false);}
  }
  return <>
    <section className="panel"><h2>Disrupções na escala</h2>
      <label className="field">Ação<select value={preview?"preview":"register"} disabled={busy}
        onChange={e=>{setPreview(e.target.value==="preview");setDay("");setSearch("");setFlight(0);setMember("");setReserve(false);reset();}}>
        <option value="register">Registrar e realocar automaticamente</option><option value="preview">Apenas simular</option></select></label>
      <p>{preview?"A simulação mostra como a equipe e os horários mudariam.":"Ao registrar a ocorrência, o CP-SAT recalcula a jornada e atualiza a escala de cada tripulante afetado."} Horários de Brasília.</p>
      <Feedback>{loadError||error}</Feedback>
      {(loadError||error)&&<button className="btn subtle" onClick={()=>{reset();reload(t=>t+1);}}>Atualizar lista de voos</button>}
      {!data&&!loadError&&<p role="status">Carregando a escala de referência…</p>}
      {data&&!data.days.length&&<p>{preview?"Nenhum voo com equipe para simular.":"Nenhum voo ativo disponível no período da escala."}</p>}
      {data&&data.days.length>0&&<form onSubmit={simulate}><fieldset disabled={busy}><legend>Cenário</legend>
        <div className="fields-two">
          <label className="field">Data do voo<select aria-label="Data do voo" value={data.day||""} onChange={e=>{reset();setDay(e.target.value);setFlight(0);setMember("");}}>
            {data.days.map(d=><option key={d} value={d}>{dayLabel(d)}</option>)}</select></label>
          <label className="field">Buscar número, companhia ou aeroporto<input type="search" value={search} onChange={e=>{reset();setSearch(e.target.value);setFlight(0);setMember("");}}/></label>
          <label className="field">Voo de referência<select aria-label="Voo de referência" value={selected?.id||""} onChange={e=>{reset();setFlight(Number(e.target.value));setMember("");}}>
            {flights.slice(0,120).map(f=><option key={f.id} value={f.id}>{f.company}{f.number} · {f.origin} → {f.dest} · {f.dep.slice(11,16)}{f.crew.length?"":" · Sem equipe"}</option>)}</select></label>
          <label className="field">Ocorrência<select aria-label="Ocorrência" value={kind} onChange={e=>{reset();setKind(e.target.value as Kind);setReserve(false);}}>
            <option>Atraso</option><option>Cancelamento</option><option value={absence}>Falta de tripulante</option></select></label>
          {kind==="Atraso"&&<label className="field">Atraso em minutos<input required type="number" min={1} max={720} value={delay} onChange={e=>{reset();setDelay(e.target.value);}}/></label>}
          {kind===absence&&selected&&<label className="field">Tripulante ausente na jornada<select aria-label="Tripulante ausente na jornada" value={cid} onChange={e=>{reset();setMember(e.target.value);}}>
            {selected.crew.map(id=><option value={id} key={id}>{data.people[id] ? data.people[id].name+" · "+data.people[id].role : "Cadastro indisponível"} · {id}</option>)}</select></label>}
        </div>
        {flights.length>120&&<p>Exibindo os primeiros 120 de {flights.length} voos. Use a busca para filtrar a lista.</p>}
        {!flights.length&&<p role="status">{kind===absence?"Nenhum voo com tripulante escalado corresponde à seleção.":"Nenhum voo corresponde à busca nesta data."}</p>}
        {preview&&kind===absence&&selected&&<label className="sim-reserve"><input type="checkbox" checked={reserve} onChange={e=>{reset();setReserve(e.target.checked);}}/>
          Incluir nesta simulação uma reserva de teste da {companyLabel(selected.company)}, da mesma base e função</label>}
      </fieldset>
      <button className="primary" disabled={busy||!selected||result?.published_days!==undefined}><Play size={16} aria-hidden="true"/>{busy?"Replanejando…":preview?"Simular com CP-SAT":"Registrar disrupção e realocar"}</button></form>}
    </section>
    {result&&<SimulationResult result={result}/>}
  </>;
}
