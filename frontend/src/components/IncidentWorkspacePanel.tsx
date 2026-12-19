import { useEffect, useState } from 'react'
import { apiRequest, type Incident } from '@/lib/api'

type WorkspaceData = {
  incident: Incident
  affected_services: Array<{id:string;name:string;external_id:string;environment:string;region:string|null}>
  alerts: Array<{id:string;title:string;severity:string;status:string;provider:string;received_at:string;component_id:string}>
  evidence: Array<{id:string;evidence_type:string;provider:string;source_ref:string;observed_at:string;authority:string;source_kind:string;verified_at:string|null;component_id:string|null;payload:Record<string,unknown>}>
  architecture_events: Array<{id:string;event_kind:string;valid_from:string;evidence_id:string;component_id:string;attribute_path:string|null;value:unknown}>
  investigations: Array<{id:string;status:string;created_at:string;report:{summary:string;ai_status:string;memory_status:string;memory?:Array<{id:string;text:string;source?:string;provenance?:Record<string,unknown>}>;verification:Array<{verdict:string;verification_id:string}>;hypotheses:Array<{title:string;rationale:string}>;blind_challenger?:Record<string,unknown>;falsification_challenger?:Record<string,unknown>}}>
  follow_ups: Array<{id:string;title:string;status:string;assignee_id:string|null;due_at:string|null}>
  outcomes: Array<{id:string;root_cause:string;remediation:string;outcome:string;lessons:string;memory_status:string;confirmed_at:string}>
  timeline: Array<{type:string;at:string;source:string;description:string;evidence_id?:string;authority?:string;investigation_id?:string}>
}

function localDate(value:string){return new Date(value).toLocaleString()}

export function IncidentWorkspacePanel({incident,token,onOpenInvestigation}:{incident:Incident;token:string;onOpenInvestigation:(id:string)=>void}) {
  const [data,setData]=useState<WorkspaceData|null>(null)
  const [loading,setLoading]=useState(true)
  const [error,setError]=useState('')
  useEffect(()=>{
    let active=true
    setLoading(true);setError('');setData(null)
    void apiRequest<WorkspaceData>(`/api/v1/incidents/${incident.id}/workspace`,token)
      .then(value=>{if(active)setData(value)})
      .catch(reason=>{if(active)setError(reason instanceof Error?reason.message:'Incident workspace unavailable')})
      .finally(()=>{if(active)setLoading(false)})
    return()=>{active=false}
  },[incident.id,token])
  if(loading)return <section className="tl-card" role="status" aria-busy="true">Loading incident evidence and history…</section>
  if(error)return <section className="tl-card tl-error" role="alert">Incident workspace could not be loaded: {error}</section>
  if(!data)return null
  return <div className="tl-incident-workspace">
    <section className="tl-card"><div className="tl-card-head"><div><span className="eyebrow">INCIDENT WORKSPACE · {data.incident.status.toUpperCase()}</span><h3>Incident overview</h3></div><small>Occurred {localDate(data.incident.occurred_at)}</small></div>
      <p>{data.incident.description||'No incident description was recorded.'}</p><div className="tl-incident-services"><b>Affected services linked by records</b>{data.affected_services.map(service=><span key={service.id}>{service.name} · {service.environment}{service.region?` · ${service.region}`:''}</span>)}{!data.affected_services.length&&<small>No service correlation is stored for this incident.</small>}</div>
      <p className="tl-muted">Incident severity and resolution time are not fields in the current incident model; related alert severity is shown in the timeline and alert records.</p>
    </section>
    <section className="tl-card"><h3>Incident timeline · persisted sources</h3>{data.timeline.map((entry,index)=><article className="tl-incident-timeline-entry" key={`${entry.type}-${entry.at}-${index}`}><time dateTime={entry.at}>{localDate(entry.at)}</time><div><b>{entry.type.replaceAll('_',' ')}</b><p>{entry.description}</p><small>Source: {entry.source}{entry.authority?` · authority: ${entry.authority}`:''}{entry.evidence_id?` · evidence ${entry.evidence_id}`:''}</small>{entry.investigation_id&&<button className="tl-link" onClick={()=>onOpenInvestigation(entry.investigation_id!)}>Open saved investigation</button>}</div></article>)}{!data.timeline.length&&<p className="tl-analytics-chart-empty">No timeline records have been persisted.</p>}</section>
    <section className="tl-card"><h3>Evidence explorer</h3>{data.evidence.map(item=><details className="tl-incident-evidence" key={item.id}><summary><span className={`authority-pill ${item.authority}`}>{item.authority.replaceAll('_',' ')}</span> {item.evidence_type} · {item.provider} · {localDate(item.observed_at)}</summary><p>Source reference: {item.source_ref} · kind: {item.source_kind}{item.verified_at?` · verified ${localDate(item.verified_at)}`:''}</p><pre>{JSON.stringify(item.payload,null,2)}</pre></details>)}{!data.evidence.length&&<p className="tl-analytics-chart-empty">No evidence is linked directly to this incident.</p>}</section>
    <section className="tl-card"><h3>Investigation history</h3>{data.investigations.map(run=><article className="tl-incident-run" key={run.id}><div><b>{run.status} · {localDate(run.created_at)}</b><p>{run.report.summary}</p><small>AI {run.report.ai_status} · memory {run.report.memory_status} · {run.report.hypotheses.length} hypotheses · {run.report.verification.length} deterministic Arbiter checks</small></div><button className="tl-secondary" onClick={()=>onOpenInvestigation(run.id)}>Open saved report</button>{run.report.verification.map(result=><span className={`tl-health-state ${result.verdict.toLowerCase()}`} key={result.verification_id}>{result.verdict}</span>)}</article>)}{!data.investigations.length&&<p className="tl-analytics-chart-empty">No saved investigation has been run for this incident.</p>}</section>
    <div className="tl-two-col"><section className="tl-card"><h3>Follow-ups</h3>{data.follow_ups.map(item=><div className="tl-incident-compact" key={item.id}><b>{item.title}</b><span>{item.status}{item.due_at?` · due ${localDate(item.due_at)}`:''}</span></div>)}{!data.follow_ups.length&&<p className="tl-analytics-chart-empty">No follow-up actions are linked to this incident.</p>}</section>
      <section className="tl-card"><h3>Confirmed post-mortem</h3>{data.outcomes.map(outcome=><article key={outcome.id}><small>Confirmed {localDate(outcome.confirmed_at)} · Hindsight {outcome.memory_status}</small><p><b>Root cause:</b> {outcome.root_cause}</p><p><b>Remediation:</b> {outcome.remediation}</p><p><b>Outcome:</b> {outcome.outcome}</p>{outcome.lessons&&<p><b>Lessons:</b> {outcome.lessons}</p>}</article>)}{!data.outcomes.length&&<p className="tl-analytics-chart-empty">No confirmed post-mortem is stored for this incident.</p>}</section></div>
    <section className="tl-card"><h3>Architecture facts linked through incident services</h3>{data.architecture_events.map(event=><article className="tl-incident-compact" key={event.id}><span>{event.event_kind.replaceAll('_',' ')}{event.attribute_path?` · ${event.attribute_path}`:''} · {localDate(event.valid_from)}</span><small>Event {event.id} · supporting evidence {event.evidence_id}</small></article>)}{!data.architecture_events.length&&<p className="tl-analytics-chart-empty">No architecture event is linked through a service already associated with this incident.</p>}</section>
    <section className="tl-card"><h3>Related alert records</h3>{data.alerts.map(alert=><article className="tl-incident-compact" key={alert.id}><b>{alert.title}</b><span>{alert.severity} · {alert.status} · {alert.provider} · {localDate(alert.received_at)}</span></article>)}{!data.alerts.length&&<p className="tl-analytics-chart-empty">No alert is explicitly correlated to this incident.</p>}</section>
  </div>
}
