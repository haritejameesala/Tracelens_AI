import { useEffect, useMemo, useState } from 'react'
import { Activity, Clock3, Database, Logs, Radio, ShieldCheck } from 'lucide-react'
import { apiRequest, type ComponentRecord, type ComponentTelemetry } from '@/lib/api'
import { StatusBadge, TelemetrySignalSamples } from '@/components/WorkspaceVisuals'

type Classification='production'|'synthetic'|'unverified'|'corroborated'
const authorityFor:Record<Classification,string>={production:'authoritative',synthetic:'synthetic',unverified:'unverified',corroborated:'corroborated'}
const ranges=[{value:'15',label:'15 minutes'},{value:'30',label:'30 minutes'},{value:'60',label:'1 hour'},{value:'360',label:'6 hours'},{value:'1440',label:'24 hours'}]
type RecordRow=Record<string,unknown>&{evidence_authority?:string;credential_classification?:string;observed_at?:string;traceID?:string}

function recordsOf(records:unknown[],authority:string):RecordRow[]{return records.filter((item):item is RecordRow=>Boolean(item&&typeof item==='object'&&(item as RecordRow).evidence_authority===authority))}

export function ServiceObservabilityWorkspace({component,token}:{component:ComponentRecord;token:string}) {
  const [range,setRange]=useState('60')
  const [classification,setClassification]=useState<Classification>('production')
  const [telemetry,setTelemetry]=useState<ComponentTelemetry|null>(null)
  const [loading,setLoading]=useState(true)
  const [error,setError]=useState('')
  useEffect(()=>{
    let active=true
    const end=new Date(),start=new Date(end.getTime()-Number(range)*60_000)
    setLoading(true);setError('')
    void apiRequest<ComponentTelemetry>(`/api/v1/telemetry/components/${component.id}?${new URLSearchParams({start:start.toISOString(),end:end.toISOString()})}`,token)
      .then(result=>{if(active)setTelemetry(result)})
      .catch(reason=>{if(active){setTelemetry(null);setError(reason instanceof Error?reason.message:'Service telemetry query failed')}})
      .finally(()=>{if(active)setLoading(false)})
    return()=>{active=false}
  },[component.id,range,token])
  const authority=authorityFor[classification]
  const traces=useMemo(()=>recordsOf(telemetry?.sources.otlp?.traces??[],authority),[telemetry,authority])
  const metrics=useMemo(()=>recordsOf(telemetry?.sources.otlp?.metrics??[],authority),[telemetry,authority])
  const logs=useMemo(()=>recordsOf(telemetry?.sources.otlp?.logs??[],authority),[telemetry,authority])
  const severity=useState('all')
  const search=useState('')
  const visibleLogs=logs.filter(row=>{
    const data=row.data&&typeof row.data==='object'?row.data as Record<string,unknown>:{ }
    const level=String(data.severityText??'unspecified').toLowerCase()
    const body=JSON.stringify(data.body??data)
    return (severity[0]==='all'||level===severity[0])&&(!search[0]||body.toLowerCase().includes(search[0].toLowerCase())||String(row.traceID??'').includes(search[0]))
  })
  const lastSeen=[...traces,...metrics,...logs].map(row=>row.observed_at??'').filter(Boolean).sort().at(-1)
  const sources=telemetry?.sources
  return <section className="tl-service-observability" aria-label={`Service observability for ${component.name}`}>
    <div className="tl-section-intro"><div><h3>{component.name} · service observability</h3><p>{component.external_id} · {component.environment}{component.region?` · ${component.region}`:''}. Current telemetry is from the selected service's authenticated project scope.</p></div>
      <div className="tl-analytics-service-filters"><label>Window<select aria-label="Service telemetry window" value={range} onChange={event=>setRange(event.target.value)}>{ranges.map(item=><option key={item.value} value={item.value}>Last {item.label}</option>)}</select></label><label>Trust class<select aria-label="Service trust classification" value={classification} onChange={event=>setClassification(event.target.value as Classification)}><option value="production">Production-authoritative</option><option value="synthetic">Synthetic laboratory</option><option value="unverified">Unverified</option><option value="corroborated">Corroborated</option></select></label></div>
    </div>
    {loading&&<div className="tl-analytics-skeleton" role="status" aria-busy="true">Querying traces, metrics and logs…</div>}
    {error&&<div className="tl-card tl-error" role="alert">Service query failed: {error}</div>}
    {telemetry&&!loading&&<>
      <div className="tl-analytics-provenance"><ShieldCheck size={15}/><span>{classification} view · evidence authority {authority} · stored scope verified by authenticated project credential</span><small>last signal {lastSeen?new Date(lastSeen).toLocaleString():'not observed in window'}</small></div>
      <div className="tl-analytics-stats">
        <article className="tl-analytics-stat"><span><Activity size={16}/></span><small>Trace spans</small><b>{traces.length}</b><p>Persisted for {classification}</p></article>
        <article className="tl-analytics-stat"><span><Database size={16}/></span><small>Metric points</small><b>{metrics.length}</b><p>Names and values are shown from stored points</p></article>
        <article className="tl-analytics-stat"><span><Logs size={16}/></span><small>Log records</small><b>{logs.length}</b><p>Unmatched severity is not inferred</p></article>
        <article className="tl-analytics-stat"><span><Clock3 size={16}/></span><small>Current architecture</small><b>{component.environment}</b><p>{component.region??'Region not configured'}</p></article>
      </div>
      <div className="tl-two-col"><section className="tl-card"><h4>Signal provider status</h4><div className="tl-provider-card"><span>OTLP storage</span><StatusBadge value={sources?.otlp?.status??'unavailable'}/><small>Project scope {sources?.otlp?.scope_status??'unavailable'} · provenance {sources?.otlp?.scope_provenance??'not reported'}</small>{sources?.otlp?.trust_summary&&<small>{Object.entries(sources.otlp.trust_summary.evidence_authority).map(([key,count])=>`${count} ${key}`).join(' · ')}</small>}</div>{(['prometheus','tempo','loki'] as const).map(name=><div className="tl-provider-card" key={name}><span>{name}</span><StatusBadge value={sources?.[name].status??'unavailable'}/><small>Connectivity: {sources?.[name].connectivity_status??sources?.[name].status??'unavailable'}</small>{sources?.[name].scope_status==='unverified'&&<small>Unverified provider data withheld from service records.</small>}</div>)}</section>
        <section className="tl-card"><h4>Metrics and dimensions</h4>{metrics.map((row,index)=>{const data=row.data&&typeof row.data==='object'?row.data as Record<string,unknown>:{ };const attrs=row.attributes&&typeof row.attributes==='object'?row.attributes as Record<string,unknown>:{ };return <details className="tl-service-data-row" key={String(row.evidence_id??index)}><summary>{String(data.name??'unnamed metric')} · {String(row.observed_at??'time unavailable')}</summary><p>Attributes: {JSON.stringify(attrs)}</p><pre>{JSON.stringify(data,null,2)}</pre></details>})}{!metrics.length&&<p className="tl-analytics-chart-empty">No matching metric points in this trust class and time window.</p>}</section></div>
      <section className="tl-card"><h4>Traces</h4><TelemetrySignalSamples traces={traces} logs={[]}/>{!traces.length&&<p className="tl-analytics-chart-empty">No trace spans in this trust class and time window.</p>}</section>
      <section className="tl-card"><div className="tl-card-head"><div><h4>Logs</h4><p className="tl-muted">Filters apply only to the bounded, persisted log records returned for this service.</p></div><div className="tl-analytics-service-filters"><label>Severity<select aria-label="Log severity filter" value={severity[0]} onChange={event=>severity[1](event.target.value)}><option value="all">All severities</option>{['trace','debug','info','warn','error','fatal','unspecified'].map(value=><option key={value}>{value}</option>)}</select></label><label>Search text or trace ID<input aria-label="Search logs" value={search[0]} onChange={event=>search[1](event.target.value)}/></label></div></div><TelemetrySignalSamples traces={[]} logs={visibleLogs}/>{!visibleLogs.length&&<p className="tl-analytics-chart-empty">No matching log records.</p>}</section>
      <p className="tl-muted"><Radio size={14}/> External provider telemetry remains withheld unless provider-side project ownership is independently verified. OTLP connection status is shown separately from trust classification.</p>
    </>}
  </section>
}
