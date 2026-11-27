import { useEffect, useRef, useState, type FormEvent } from "react";
import { CalendarDays, Clock3, ChevronRight, Send } from "lucide-react";
import { api, Brand, companyLabel, Feedback, message, Modal, Theme, useData } from "./shared";

type Leg = {id:number|string; flight:string; origin:string; dest:string; dep:string; arr:string};
type Entry = {kind:string; source:string; origin:string; role:string; report?:string; end?:string; legs:Leg[]};
type Day = {day:string; entry:Entry};
type Change = {id:number; day:string; created:string; seen:string|null; previous:Entry|null; current:Entry|null};
type Personal = {person:{id:string;first_name:string;base:string;role:string;company:string|null}|null; zone:string; days:Day[]; changes:Change[]};
const dayLabel=(day:string)=>new Intl.DateTimeFormat("pt-BR",{dateStyle:"full",timeZone:"UTC"}).format(new Date(day+"T12:00:00Z"));
const localClock=(stamp?:string)=>stamp ? stamp.slice(11,16)+" (UTC"+stamp.slice(-6)+")" : "sem horário";
const legLabel=(leg:Leg)=>leg.flight+" · "+leg.origin+" → "+leg.dest;
function details(e:Entry) {
  return e.kind==="Folga" ? "Folga" : e.kind+" em "+e.origin+" · "+localClock(e.report)+" a "+localClock(e.end);
}
function ChangeText({item}:{item:Change}) {
  const {previous:a,current:b}=item;
  if(!a || !b) {
    const entry=(a||b)!;
    return <><p>{b?"Incluído na sua escala":"Retirado da sua escala"} · {details(entry)}.</p>
      {entry.legs.map(l=><p key={l.id}>{legLabel(l)} · {localClock(l.dep)}</p>)}</>;
  }
  const edits:string[]=[];
  if(a.kind!==b.kind || a.origin!==b.origin) edits.push(details(a)+" → "+details(b));
  if(a.report!==b.report) edits.push("Apresentação anterior "+localClock(a.report)+". Nova apresentação "+localClock(b.report)+".");
  if(a.end!==b.end) edits.push("Término anterior "+localClock(a.end)+". Novo término "+localClock(b.end)+".");
  if(a.role!==b.role) edits.push("Função anterior "+a.role+". Nova função "+b.role+".");
  for(const leg of a.legs.filter(l=>!b.legs.some(n=>n.id===l.id))) edits.push("Trecho retirado da sua escala · "+legLabel(leg));
  for(const leg of b.legs){
    const old=a.legs.find(l=>l.id===leg.id);
    if(!old) edits.push("Trecho adicionado · "+legLabel(leg)+" · "+localClock(leg.dep));
    else if(old.flight!==leg.flight || old.dep!==leg.dep || old.arr!==leg.arr || old.origin!==leg.origin || old.dest!==leg.dest)
      edits.push("Antes · "+legLabel(old)+" · "+localClock(old.dep)+" a "+localClock(old.arr)+". Agora · "+legLabel(leg)+" · "+localClock(leg.dep)+" a "+localClock(leg.arr)+".");
  }
  return <>{edits.map((s,i)=><p key={i}>{s}</p>)}</>;
}
function Duty({item,featured=false}:{item:Day;featured?:boolean}){
  const e=item.entry;
  return <details className="crew-duty"><summary>{featured?"Ver detalhes":<><span>{dayLabel(item.day)}</span><strong>{e.kind} · {e.origin}</strong></>}</summary>
    <p>{details(e)} · {e.role}</p>{e.legs.length>0 && <ol>{e.legs.map(l=><li key={l.id}><strong>{legLabel(l)}</strong><br/>
      Partida {localClock(l.dep)} · Chegada {localClock(l.arr)}</li>)}</ol>}</details>;
}
export function PersonalRoster({leave}:{leave:()=>void}) {
  const [tick,reload]=useState(0), [error,setError]=useState(""), [notice,setNotice]=useState(""), [busy,setBusy]=useState(false);
  const {data,error:loadError}=useData<Personal>("minha-escala",tick);
  const title=useRef<HTMLHeadingElement>(null);
  const receipt=useRef<HTMLDivElement>(null);
  const [now,setNow]=useState(Date.now);
  const [allChanges,showAllChanges]=useState(false);
  useEffect(()=>{document.title="Minha escala · SkySync";title.current?.focus();const id=setInterval(()=>setNow(Date.now()),30000);return ()=>clearInterval(id);},[]);
  async function act(path:string,body:object,text:string){
    setError("");setNotice("");setBusy(true);
    try{await api(path,body);setNotice(text);reload(v=>v+1);requestAnimationFrame(()=>receipt.current?.focus());}catch(e){setError(message(e));}finally{setBusy(false);}
  }
  const today=data?.person ? new Intl.DateTimeFormat("sv-SE",{timeZone:data.zone}).format(now) : "";
  const next=data?.days?.filter(d=>d.entry.report && Date.parse(d.entry.report)>=now).sort((a,b)=>Date.parse(a.entry.report!)-Date.parse(b.entry.report!))[0];
  const upcoming=data?.days?.filter(d=>d.day>=today) || [], past=data?.days?.filter(d=>d.day<today).reverse() || [];
  const changes=[...(data?.changes||[])].sort((a,b)=>Number(b.day>=today)-Number(a.day>=today)||b.id-a.id);
  return <div className="crew-page"><a className="skip" href="#minha-escala" onClick={e=>{e.preventDefault();title.current?.focus();}}>Ir para minha escala</a>
    <header className="crew-header"><Brand interactive={false}/><div className="crew-actions"><Theme/><button className="btn subtle" onClick={async()=>{
      try{await api("logout",{});leave();}catch(e){setError(message(e));}
    }}>Sair</button></div></header>
    <main className="crew-main"><div className="crew-title"><div><p className="crew-kicker">Área do tripulante</p>
      <h1 id="minha-escala" tabIndex={-1} ref={title}>Minha escala</h1></div>
      {data?.person && <p>{data.person.first_name} · {data.person.role}<br/>{data.person.company ? companyLabel(data.person.company) : "Companhia pendente de vínculo pelo gestor"}<br/>Matrícula {data.person.id} · Base {data.person.base}</p>}</div>
      <Feedback>{error||loadError}</Feedback><div ref={receipt} tabIndex={-1}><Feedback ok>{notice}</Feedback></div>
      {!data && !loadError && <p role="status">Consultando suas publicações…</p>}
      {data && !data.person && <section className="panel"><h2>Vincular minha matrícula</h2>
        <form onSubmit={e=>{e.preventDefault();act("minha-escala/ativar",{invitation:new FormData(e.currentTarget).get("code")},"Matrícula vinculada.");}}>
          <label className="field">Convite individual do gestor<input name="code" required maxLength={128}/></label>
          <button className="primary" disabled={busy}>Ativar acesso</button></form></section>}
      {data?.person && <><section className="crew-hero"><Clock3 aria-hidden="true"/><div><h2>Próxima jornada</h2>
        {next ? <><p className="crew-when">{next.entry.kind==="Reserva"?"Reserva":"Apresentação"} às {next.entry.report!.slice(11,16)} · {next.entry.origin}</p>
          <p>{dayLabel(next.day)} · Horário local (UTC{next.entry.report!.slice(-6)})</p><Duty item={next} featured/></> : <p className="crew-when">Aguardando a próxima jornada publicada</p>}</div></section>
        <div className="crew-grid"><section className="panel"><h2><CalendarDays aria-hidden="true"/> Próximas escalas</h2>
          {upcoming.length?upcoming.map(d=><Duty key={d.day} item={d}/>):<p>Nenhum período futuro publicado para sua matrícula.</p>}
          {past.length>0 && <details className="past"><summary>Consultar escalas anteriores ({past.length})</summary>{past.map(d=><Duty key={d.day} item={d}/>)}</details>}</section>
        <section className="panel"><h2>Mudanças publicadas</h2>
          {data.changes.length===0 && <p>Você ainda não recebeu alterações.</p>}
          {(allChanges?changes:changes.slice(0,3)).map(c=><article className="crew-change" key={c.id}><h3>{dayLabel(c.day)}</h3><ChangeText item={c}/>
            <small>Publicado em {new Date(c.created).toLocaleString("pt-BR",{timeZone:data.zone,dateStyle:"short",timeStyle:"short"})} · horário da base</small>
            {c.seen?<span className="seen">Lido</span>:<button className="linkbtn" disabled={busy} aria-label={"Já vi a publicação "+c.id+" de "+dayLabel(c.day)}
              onClick={()=>act("minha-escala/mudancas/"+c.id+"/ler",{},"Alteração marcada como lida.")}>Já vi</button>}</article>)}
          {changes.length>3&&<button className="btn subtle" aria-expanded={allChanges} onClick={()=>showAllChanges(!allChanges)}>
            {allChanges?"Mostrar menos":"Ver todas as mudanças ("+changes.length+")"}</button>}</section></div></>}
    </main></div>;
}
type Person={id:string;first_name:string;last_name:string;company:string|null};
export function InviteMember({person,close}:{person:Person;close:()=>void}){
  const [code,setCode]=useState(""),[busy,setBusy]=useState(false),[error,setError]=useState("");
  async function create(e:FormEvent<HTMLFormElement>){e.preventDefault();setBusy(true);setError("");
    try{setCode((await api("crew-directory/"+person.id+"/invitation",{email:String(new FormData(e.currentTarget).get("email")).trim()})).code);}
    catch(err){setError(message(err));}finally{setBusy(false);}}
  return <Modal title="Convidar tripulante" close={close}><p>{person.first_name} {person.last_name} · matrícula {person.id}</p>
    {code?<><p role="status">Convite gerado. Envie o código em particular. Ele vale por 48 horas e permite uma ativação.</p>
      <label className="field">Código individual<input readOnly value={code} onFocus={e=>e.target.select()}/></label></>:
      <form onSubmit={create}><label className="field">E-mail da conta<input type="email" name="email" required maxLength={180}/></label>
        <p>Gerar um novo convite substitui o anterior desta matrícula.</p><button className="primary" disabled={busy}><Send size={16}/> Gerar convite</button></form>}
    <Feedback>{error}</Feedback></Modal>;
}
function PeriodForm({person,day,done}:{person:Person;day:string;done:()=>void}){
  const {data,error}=useData<{entry:Entry|null}>("crew-directory/"+person.id+"/period?day="+day);
  const [kind,setKind]=useState("Reserva"),[confirm,setConfirm]=useState(false),[busy,setBusy]=useState(false),[err,setErr]=useState("");
  const [start,setStart]=useState(""),[end,setEnd]=useState("");
  const emptyLeg=()=>({id:crypto.randomUUID() as string|number,flight:person.company||"",origin:"",dest:"",dep:day+"T08:00",arr:day+"T10:00"});
  const [legs,setLegs]=useState<Leg[]>([]);
  const orig=data?.entry;
  useEffect(()=>{setKind(orig?.kind || "Reserva");setStart(orig?.report?.slice(11,16)||"");setEnd(orig?.end?.slice(11,16)||"");
    setLegs(orig?.legs.length ? orig.legs.map(l=>({...l,dep:l.dep.slice(0,16),arr:l.arr.slice(0,16)})):[emptyLeg()]);},[orig,day]);
  async function submit(e:FormEvent){e.preventDefault();if(!confirm){setConfirm(true);return;}setBusy(true);setErr("");
    try{await api("crew-directory/"+person.id+"/period",{day,kind,start:start||null,end:end||null,previous:orig,
      legs:kind==="Jornada"&&orig?.source!=="VRA"?legs:[]});done();}
    catch(e){setErr(message(e));setConfirm(false);}finally{setBusy(false);}}
  if(!data)return <><Feedback>{error}</Feedback>{!error&&<p role="status">Consultando a data…</p>}</>;
  return <form onSubmit={submit}><p>Publicação atual · {orig?details(orig):"Sem escala publicada"}</p>
    <fieldset disabled={confirm}><legend>Período em horário local</legend>
    <label className="field">Tipo<select value={kind} onChange={e=>setKind(e.target.value)}>
      {(orig?.source==="VRA"?["Jornada"]:orig?["Reserva","Folga","Jornada","Retirar"]:["Reserva","Folga","Jornada"]).map(k=><option key={k} disabled={k==="Jornada"&&!person.company}>{k}</option>)}</select></label>
    {!person.company && <p>Vincule a companhia no cadastro para publicar jornadas de voo.</p>}
    {["Reserva","Jornada"].includes(kind)&&<label className="field">Apresentação<input type="time" value={start} onChange={e=>setStart(e.target.value)} required/></label>}
    {kind==="Reserva"&&<label className="field">Término<input type="time" value={end} onChange={e=>setEnd(e.target.value)} required/></label>}
    {kind==="Jornada"&&orig?.source!=="VRA"&&<><p>Use os trechos confirmados na programação da operadora e os horários locais de cada aeroporto.</p>
      {legs.map((leg,i)=><fieldset key={leg.id}><legend>Trecho {i+1}</legend>
        <label className="field">Número do voo · {person.company}
          <input value={leg.flight.slice(3)} pattern="[0-9]{1,4}[A-Z]?" maxLength={5} required title="De 1 a 4 dígitos e uma letra final opcional"
            onChange={e=>setLegs(legs.map((l,k)=>k===i?{...l,flight:person.company+e.target.value.toUpperCase()}:l))}/></label>
        {(["origin","dest","dep","arr"] as const).map((field,j)=><label className="field" key={field}>{["Origem (IATA)","Destino (IATA)","Partida local","Chegada local"][j]}
          <input value={leg[field]} type={j>=2?"datetime-local":"text"} maxLength={j<2?3:undefined} required
            onChange={e=>setLegs(legs.map((l,k)=>k===i?{...l,[field]:e.target.value.toUpperCase()}:l))}/></label>)}
          {legs.length>1&&<button className="btn subtle" type="button" onClick={()=>setLegs(legs.filter((_,k)=>k!==i))}>Remover trecho {i+1}</button>}</fieldset>)}
      {legs.length<12&&<button className="btn subtle" type="button" onClick={()=>setLegs([...legs,emptyLeg()])}>Adicionar trecho</button>}</>}</fieldset>
    {confirm&&<p role="status">{dayLabel(day)} · {kind} {["Reserva","Jornada"].includes(kind)?start:""} {kind==="Reserva"?"a "+end:""} · visível para a matrícula {person.id}.</p>}
    <Feedback>{err}</Feedback><div className="actions">{confirm&&<button type="button" className="btn subtle" onClick={()=>setConfirm(false)}>Voltar</button>}
    <button className="primary" disabled={busy || (kind==="Jornada"&&!person.company)}>{confirm?"Confirmar publicação":"Revisar publicação"}<ChevronRight size={16}/></button></div></form>;
}
export function MemberPeriod({person,close,done}:{person:Person;close:()=>void;done:()=>void}){
  const [day,setDay]=useState(new Intl.DateTimeFormat("sv-SE").format(new Date()));
  return <Modal title="Publicar período individual" close={close}><p>{person.first_name} {person.last_name} · matrícula {person.id}{person.company && " · "+companyLabel(person.company)}</p>
    <label className="field">Data da escala<input type="date" required value={day} onChange={e=>setDay(e.target.value)}/></label>
    {day&&<PeriodForm key={day} day={day} person={person} done={done}/>}</Modal>;
}
