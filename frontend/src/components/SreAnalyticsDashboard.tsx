import { useEffect, useMemo, useState } from 'react'
import { Activity, AlertTriangle, Boxes, Clock3, ShieldCheck } from 'lucide-react'
import { apiRequest, type ComponentRecord, type Project } from '@/lib/api'

type RangeKey = '15m' | '30m' | '1h' | '6h' | '24h' | '7d'
type Classification = 'production' | 'synthetic' | 'unverified' | 'corroborated'
type Filters = { range: RangeKey; serviceId: string; environment: string; region: string; classification: Classification }
type Point = { at: string; trace_spans: number; trace_errors: number; error_rate: number | null;
  span_p50_ms: number | null; span_p95_ms: number | null; span_p99_ms: number | null;
  logs: number; incidents: number; metrics: Record<string, number> }
type ServiceAnalytics = { component_id: string; name: string; service_name: string; kind: string;
  environment: string; region: string | null; traces: number; metric_points: number; logs: number;
  errors?: number; error_rate?: number | null; span_p95_ms?: number | null;
  sampled_traces?: number; sampled_error_ratio?: boolean; sampled_latency_percentiles?: boolean;
  errors_sampled?: boolean; trace_counts_sampled?: boolean;
  active_incidents: number; latest_observed_at: string | null; health: 'healthy'|'degraded'|'critical'|'unknown'; health_basis: string }
type Analytics = { scope: { project_id: string; start: string; end: string; interval_seconds: number; service_id: string|null;
    environment: string|null; region: string|null };
  classification: Classification; authority: string; completeness: string; freshness: string|null;
  bounded_reasons?: string[]; derived_metrics_sampled?: boolean; incidents_sampled?: boolean;
  logs_by_severity_sampled?: boolean; aggregate_counts_scope_limited?: boolean;
  summary: { services: number; traces: number; metric_points: number; logs: number;
    error_rate: number|null; span_p50_ms: number|null; span_p95_ms: number|null; span_p99_ms: number|null;
    error_rate_sampled?: boolean; latency_percentiles_sampled?: boolean;
    active_incidents: number; resolved_incidents: number; derived_metrics_sampled?: boolean };
  series: Point[]; services: ServiceAnalytics[];
  incidents: Array<{id:string;title:string;status:string;occurred_at:string;description:string}>;
  logs_by_severity: Record<string, number>; available_environments: string[]; available_regions: string[] }

const ranges: Array<{key:RangeKey;label:string;seconds:number}> = [
  {key:'15m',label:'Last 15 minutes',seconds:900}, {key:'30m',label:'Last 30 minutes',seconds:1800},
  {key:'1h',label:'Last 1 hour',seconds:3600}, {key:'6h',label:'Last 6 hours',seconds:21600},
  {key:'24h',label:'Last 24 hours',seconds:86400}, {key:'7d',label:'Last 7 days',seconds:604800},
]
const defaultFilters: Filters = {range:'1h',serviceId:'',environment:'',region:'',classification:'production'}

function readFilters(projectId: string): Filters {
  try {
    const saved = sessionStorage.getItem(`tracelens.analytics.v1.${projectId}`)
    return saved ? {...defaultFilters,...JSON.parse(saved) as Partial<Filters>} : defaultFilters
  } catch { return defaultFilters }
}

function numberLabel(value: number | null, suffix = '') {
  return value === null || !Number.isFinite(value) ? 'Unavailable' : `${new Intl.NumberFormat(undefined,{maximumFractionDigits:2}).format(value)}${suffix}`
}

function LineChart({title,points,readValue,unit}:{title:string;points:Point[];readValue:(point:Point)=>number|null;unit:string}) {
  const values=points.map(readValue)
  const defined=values.filter((value):value is number=>value!==null&&Number.isFinite(value))
  if(!defined.length)return <div className="tl-analytics-chart-empty">No matching measurements were persisted for this range.</div>
  const width=600,height=190,pad=32,min=Math.min(0,...defined),max=Math.max(1,...defined),span=max-min||1
  const coords=values.flatMap((value,index)=>value===null?[]:[`${pad+(index/Math.max(1,points.length-1))*(width-pad*2)},${height-pad-((value-min)/span)*(height-pad*2)}`])
  return <svg className="tl-analytics-line" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${title} chart`}>
    <title>{title} · ${unit}</title><line x1={pad} x2={width-pad} y1={height-pad} y2={height-pad} className="tl-analytics-axis"/>
    <polyline points={coords.join(' ')} className="tl-analytics-line-path"/>
    {values.map((value,index)=>value===null?null:<circle key={`${points[index].at}-${index}`} cx={pad+(index/Math.max(1,points.length-1))*(width-pad*2)} cy={height-pad-((value-min)/span)*(height-pad*2)} r="3" className="tl-analytics-dot"><title>{`${new Date(points[index].at).toLocaleString()}: ${numberLabel(value,` ${unit}`)}`}</title></circle>)}
  </svg>
}

function StatCard({label,value,detail,icon:Icon}:{label:string;value:string;detail:string;icon:typeof Activity}) {
  return <article className="tl-analytics-stat"><span><Icon size={16}/></span><small>{label}</small><b>{value}</b><p>{detail}</p></article>
}

export function SreAnalyticsDashboard({project,token,components,onOpenService,onOpenIncident,compact=false,onOpenAnalytics}:{project:Project;token:string;
  components:ComponentRecord[];onOpenService:(id:string)=>void;onOpenIncident:(id:string)=>void;compact?:boolean;onOpenAnalytics?:()=>void}) {
  const [filters,setFilters]=useState<Filters>(()=>readFilters(project.id))
  const [data,setData]=useState<Analytics|null>(null)
  const [loading,setLoading]=useState(true)
  const [error,setError]=useState('')
  const services=useMemo(()=>components.filter(component=>component.project_id===project.id),[components,project.id])
  const currentData=data?.scope.project_id===project.id?data:null

  useEffect(()=>{setFilters(readFilters(project.id));setData(null)},[project.id])
  useEffect(()=>{
    if(filters.serviceId&&!services.some(item=>item.id===filters.serviceId))setFilters(current=>({...current,serviceId:''}))
  },[filters.serviceId,services])
  useEffect(()=>{
    if(!project.id)return
    sessionStorage.setItem(`tracelens.analytics.v1.${project.id}`,JSON.stringify(filters))
    let current=true
    setLoading(true);setError('')
    const end=new Date(),range=ranges.find(item=>item.key===filters.range)??ranges[2]
    const params=new URLSearchParams({start:new Date(end.getTime()-range.seconds*1000).toISOString(),end:end.toISOString(),classification:filters.classification})
    const selected=services.find(item=>item.id===filters.serviceId)
    if(selected)params.set('service_id',selected.id)
    if(filters.environment)params.set('environment',filters.environment)
    if(filters.region)params.set('region',filters.region)
    void apiRequest<Analytics>(`/api/v1/projects/${project.id}/analytics?${params}`,token)
      .then(result=>{if(current)setData(result)})
      .catch(reason=>{if(current){setData(null);setError(reason instanceof Error?reason.message:'Analytics query failed')}})
      .finally(()=>{if(current)setLoading(false)})
    return()=>{current=false}
  },[project.id,token,filters,services])

  const availableServices=currentData?.services??[]
  const health=availableServices.reduce((counts,item)=>({...counts,[item.health]:(counts[item.health]??0)+1}),
    {healthy:0,degraded:0,critical:0,unknown:0} as Record<string,number>)
  const topError=availableServices.filter(item=>item.error_rate!==null&&item.error_rate!==undefined)
    .sort((a,b)=>(b.error_rate??0)-(a.error_rate??0)).slice(0,5)
  const topLatency=availableServices.filter(item=>item.span_p95_ms!==null&&item.span_p95_ms!==undefined)
    .sort((a,b)=>(b.span_p95_ms??0)-(a.span_p95_ms??0)).slice(0,5)
  const update=(key:keyof Filters,value:string)=>setFilters(current=>({...current,[key]:value}))

  return <>
    {!compact&&<div className="tl-section-intro"><div><h2>Project observability</h2><p>Analytics are computed from persisted, project-scoped OTLP evidence and incident records. No external provider samples are promoted into this dashboard.</p></div></div>}
    {compact&&<div className="tl-overview-analytics-head"><div><span className="eyebrow">PROJECT HEALTH · {ranges.find(item=>item.key===filters.range)?.label.toUpperCase()}</span><p>Only persisted, project-scoped telemetry is shown. Missing signals remain unavailable.</p></div><button className="tl-link" onClick={onOpenAnalytics}>Explore analytics →</button></div>}
    {compact&&<label className="tl-overview-range">Time window<select aria-label="Overview time range" value={filters.range} onChange={event=>update('range',event.target.value)}>{ranges.map(item=><option key={item.key} value={item.key}>{item.label}</option>)}</select></label>}
    {!compact&&<section className="tl-analytics-filters" aria-label="Dashboard filters">
      <label>Time range<select aria-label="Analytics time range" value={filters.range} onChange={event=>update('range',event.target.value)}>{ranges.map(item=><option key={item.key} value={item.key}>{item.label}</option>)}</select></label>
      <label>Service<select aria-label="Analytics service" value={filters.serviceId} onChange={event=>{const service=services.find(item=>item.id===event.target.value);setFilters(current=>({...current,serviceId:event.target.value,environment:service?.environment??'',region:service?.region??''}))}}><option value="">All services</option>{services.map(item=><option key={item.id} value={item.id}>{item.name} · {item.environment}</option>)}</select></label>
      <label>Environment<select aria-label="Analytics environment" value={filters.environment} onChange={event=>setFilters(current=>({...current,environment:event.target.value,serviceId:''}))}><option value="">All environments</option>{(data?.available_environments??[]).map(value=><option key={value}>{value}</option>)}</select></label>
      <label>Region<select aria-label="Analytics region" value={filters.region} onChange={event=>setFilters(current=>({...current,region:event.target.value,serviceId:''}))}><option value="">All regions</option>{(data?.available_regions??[]).map(value=><option key={value}>{value}</option>)}</select></label>
      <label>Data classification<select aria-label="Analytics data classification" value={filters.classification} onChange={event=>update('classification',event.target.value)}><option value="production">Production-authoritative</option><option value="synthetic">Synthetic laboratory</option><option value="unverified">Unverified</option><option value="corroborated">Corroborated</option></select></label>
    </section>}
    {loading&&<section className="tl-analytics-skeleton" role="status" aria-busy="true">Loading project analytics for {ranges.find(item=>item.key===filters.range)?.label}…</section>}
    {error&&<section className="tl-card tl-error" role="alert">Analytics unavailable: {error}</section>}
    {currentData&&!loading&&compact&&<>
      <div className="tl-analytics-provenance"><ShieldCheck size={15}/><span>{currentData.classification.replaceAll('_',' ')} · {currentData.authority.replaceAll('_',' ')} · latest matching record {currentData.freshness?new Date(currentData.freshness).toLocaleString():'not available'}</span></div>
      <div className="tl-analytics-stats tl-overview-kpis">
        <StatCard label="Service health" value={currentData.summary.services?`${health.healthy} healthy · ${health.degraded+health.critical} impaired`:'Not measured'} detail={`${health.unknown} unknown · ${currentData.classification}`} icon={Boxes}/>
        <StatCard label="Active incidents" value={String(currentData.summary.active_incidents)} detail="Persisted incidents in the selected time window" icon={AlertTriangle}/>
        <StatCard label="Trace error ratio" value={numberLabel(currentData.summary.error_rate===null?null:currentData.summary.error_rate*100,'%')} detail={`Explicit OTLP error status${currentData.summary.error_rate_sampled?' · sampled':''}`} icon={Activity}/>
        <StatCard label="Span P95 latency" value={numberLabel(currentData.summary.span_p95_ms,' ms')} detail={`Observed spans${currentData.summary.latency_percentiles_sampled?' · sampled':''}`} icon={Clock3}/>
        <StatCard label="Request throughput" value="Unavailable" detail="No common authoritative request counter is configured" icon={Activity}/>
        <StatCard label="Telemetry freshness" value={currentData.freshness?new Date(currentData.freshness).toLocaleTimeString():'Not measured'} detail={`${currentData.summary.traces} spans · ${currentData.summary.metric_points} metrics · ${currentData.summary.logs} logs`} icon={ShieldCheck}/>
      </div>
      <div className="tl-overview-lower">
        <section className="tl-card"><h3>Reliability trend · {currentData.classification}</h3><p className="tl-muted">Only explicit span errors and recorded durations are plotted.</p><div className="tl-overview-trends"><div><b>Error ratio</b><LineChart title="Trace error ratio" points={currentData.series} readValue={point=>point.error_rate===null?null:point.error_rate*100} unit="%"/></div><div><b>P95 span latency</b><LineChart title="Span P95 latency" points={currentData.series} readValue={point=>point.span_p95_ms} unit="ms"/></div></div></section>
        <section className="tl-card"><div className="tl-card-head"><h3>Recent incidents</h3><small>{currentData.incidents.length} in range</small></div>{currentData.incidents.slice(0,4).map(item=><button className="tl-analytics-rank" key={item.id} onClick={()=>onOpenIncident(item.id)}><span><b>{item.title}</b><small>{item.status} · {new Date(item.occurred_at).toLocaleString()}</small></span><span>Open →</span></button>)}{!currentData.incidents.length&&<p className="tl-analytics-chart-empty">No persisted incidents in this window.</p>}</section>
      </div>
      <section className="tl-card"><div className="tl-card-head"><h3>Affected services</h3><small>Health from explicit span status · {currentData.classification}</small></div>{availableServices.slice(0,5).map(item=><button className="tl-analytics-service" key={item.component_id} onClick={()=>onOpenService(item.component_id)}><span><b>{item.name}</b><small>{item.environment}{item.region?` · ${item.region}`:''}</small></span><span className={`tl-health-state ${item.health}`}>{item.health.replaceAll('_',' ')}</span><span>{item.traces} spans</span></button>)}{!availableServices.length&&<p className="tl-analytics-chart-empty">No services match this scope. No missing signal is treated as zero health.</p>}</section>
    </>}
    {currentData&&!loading&&!compact&&<>
      <div className="tl-analytics-provenance"><ShieldCheck size={15}/><span>{currentData.classification.replaceAll('_',' ')} · {currentData.authority.replaceAll('_',' ')} · {currentData.completeness==='bounded'?'bounded result':'complete query'} · latest matching record {currentData.freshness?new Date(currentData.freshness).toLocaleString():'not available'}</span><small>{new Date(currentData.scope.start).toLocaleString()} – {new Date(currentData.scope.end).toLocaleString()}</small></div>
      {currentData.completeness==='bounded'&&<p className="tl-analytics-warning" role="status">Bounded result: {(currentData.bounded_reasons??[]).join('; ')||'one or more result limits applied'}. SQL signal counts cover the selected component scope{currentData.aggregate_counts_scope_limited?' (component inventory is capped)':''}; {currentData.derived_metrics_sampled?'error ratios, percentiles, severity breakdowns and chart samples are sample-derived.':'derived telemetry metrics are not capped.'}{currentData.incidents_sampled?' Incident list and timeline are capped; incident KPIs count the full eligible filtered set.':''}</p>}
      <div className="tl-analytics-stats">
        <StatCard label="Services in scope" value={String(currentData.summary.services)} detail={`${health.healthy} healthy · ${health.unknown} unknown for ${currentData.classification}`} icon={Boxes}/>
        <StatCard label="Request throughput" value="Unavailable" detail="No authoritative request counter is defined for all service instrumentation." icon={Activity}/>
        <StatCard label="Persisted trace spans" value={String(currentData.summary.traces)} detail={`Error ratio ${numberLabel(currentData.summary.error_rate===null?null:currentData.summary.error_rate*100,'%')}${currentData.summary.error_rate_sampled?' (sampled)':''} · ${currentData.classification}`} icon={Activity}/>
        <StatCard label="Span P50 / P95 / P99" value={`${numberLabel(currentData.summary.span_p50_ms,' ms')} / ${numberLabel(currentData.summary.span_p95_ms,' ms')} / ${numberLabel(currentData.summary.span_p99_ms,' ms')}`} detail={`Observed span durations${currentData.summary.latency_percentiles_sampled?' (sampled)':''}; unavailable when timestamps are missing.`} icon={Clock3}/>
        <StatCard label="Active / resolved incidents" value={`${currentData.summary.active_incidents} / ${currentData.summary.resolved_incidents}`} detail={`Eligible persisted incidents · ${currentData.classification} · selected time and service filters`} icon={AlertTriangle}/>
        <StatCard label="Metric points / log records" value={`${currentData.summary.metric_points} / ${currentData.summary.logs}`} detail={`No values synthesized; ${currentData.logs_by_severity_sampled?'severity breakdown sampled':'exact SQL record counts'}`} icon={ShieldCheck}/>
      </div>
      <div className="tl-analytics-grid">
        <section className="tl-card"><h3>Trace span records over time{currentData.derived_metrics_sampled?' · sampled':''}</h3><p className="tl-muted">Span volume, not inferred request throughput; chart buckets use the detailed evidence sample.</p><LineChart title="Persisted trace spans" points={currentData.series} readValue={point=>point.trace_spans} unit="spans"/></section>
        <section className="tl-card"><h3>Trace error ratio over time{currentData.derived_metrics_sampled?' · sampled':''}</h3><p className="tl-muted">Only explicit OTLP error status codes count as errors.</p><LineChart title="Trace error ratio" points={currentData.series} readValue={point=>point.error_rate===null?null:point.error_rate*100} unit="%"/></section>
        <section className="tl-card"><h3>Span latency percentiles{currentData.derived_metrics_sampled?' · sampled':''}</h3><p className="tl-muted">Percentiles are absent when captured spans lack valid duration timestamps.</p><div className="tl-latency-series"><div><b>P50</b><LineChart title="Span P50 latency" points={currentData.series} readValue={point=>point.span_p50_ms} unit="ms"/></div><div><b>P95</b><LineChart title="Span P95 latency" points={currentData.series} readValue={point=>point.span_p95_ms} unit="ms"/></div><div><b>P99</b><LineChart title="Span P99 latency" points={currentData.series} readValue={point=>point.span_p99_ms} unit="ms"/></div></div></section>
        <section className="tl-card"><h3>Incident frequency{currentData.incidents_sampled?' · list capped':''}</h3><p className="tl-muted">Uses persisted incident occurrence timestamps; KPIs count the full eligible set.</p><LineChart title="Incidents per interval" points={currentData.series} readValue={point=>point.incidents} unit="incidents"/></section>
        <section className="tl-card"><h3>Service health distribution · {currentData.classification}</h3><div className="tl-analytics-bars">{Object.entries(health).map(([key,value])=><div key={key}><span>{key}</span><b>{value}</b><i style={{width:`${currentData.summary.services?value/currentData.summary.services*100:0}%`}}/></div>)}</div><p className="tl-muted">Health derives only from explicit span status in this classification; alerts are displayed separately. Unknown is not healthy.</p></section>
        <section className="tl-card"><h3>Top services by observed error ratio</h3>{topError.length?topError.map(item=><button className="tl-analytics-rank" key={item.component_id} onClick={()=>onOpenService(item.component_id)}><span>{item.name} · {item.environment}</span><b>{numberLabel(item.error_rate===null||item.error_rate===undefined?null:item.error_rate*100,'%')}</b></button>):<p className="tl-analytics-chart-empty">No error-status spans were returned for this scope.</p>}</section>
        <section className="tl-card"><h3>Top services by span P95</h3>{topLatency.length?topLatency.map(item=><button className="tl-analytics-rank" key={item.component_id} onClick={()=>onOpenService(item.component_id)}><span>{item.name} · {item.environment}</span><b>{numberLabel(item.span_p95_ms??null,' ms')}</b></button>):<p className="tl-analytics-chart-empty">No spans with valid duration timestamps were returned.</p>}</section>
        <section className="tl-card"><h3>Trace volume by service</h3>{availableServices.filter(item=>item.traces>0).sort((a,b)=>b.traces-a.traces).slice(0,8).map(item=><button className="tl-analytics-rank" key={item.component_id} onClick={()=>onOpenService(item.component_id)}><span>{item.name}</span><b>{item.traces}</b></button>)}{!availableServices.some(item=>item.traces>0)&&<p className="tl-analytics-chart-empty">No trace records for this scope.</p>}</section>
        <section className="tl-card"><h3>Logs by severity{currentData.logs_by_severity_sampled?' · sampled':''}</h3>{Object.entries(currentData.logs_by_severity).length?Object.entries(currentData.logs_by_severity).sort((a,b)=>b[1]-a[1]).map(([severity,count])=><div className="tl-analytics-severity" key={severity}><span>{severity}</span><b>{count}</b></div>):<p className="tl-analytics-chart-empty">No matching log records were persisted.</p>}</section>
      </div>
      <section className="tl-card"><div className="tl-card-head"><div><h3>Service inventory</h3><p className="tl-muted">Health state is derived from explicit span status in the selected classification—not a synthetic score. Active alerts are separate.</p></div><small>{availableServices.length} services in current filter</small></div>
        {availableServices.map(item=><button className="tl-analytics-service" key={item.component_id} onClick={()=>onOpenService(item.component_id)}><span><b>{item.name}</b><small>{item.service_name} · {item.environment}{item.region?` · ${item.region}`:''} · {item.kind}</small></span><span className={`tl-health-state ${item.health}`} title={item.health_basis}>{item.health.replaceAll('_',' ')}</span><span>{item.traces} spans · {item.metric_points} metrics · {item.logs} logs</span><small>Last telemetry {item.latest_observed_at?new Date(item.latest_observed_at).toLocaleString():'not in selected window'}</small></button>)}
        {!availableServices.length&&<p className="tl-analytics-chart-empty">No registered services match these filters. No missing signal is treated as zero health.</p>}
      </section>
      <section className="tl-card"><h3>Incidents in range · {currentData.classification}</h3>{currentData.incidents.map(item=><button className="tl-analytics-rank" key={item.id} onClick={()=>onOpenIncident(item.id)}><span><b>{item.title}</b><small>{item.status} · {new Date(item.occurred_at).toLocaleString()}</small></span><span>Open workspace →</span></button>)}{!currentData.incidents.length&&<p className="tl-analytics-chart-empty">No incidents match this classification and filter set.</p>}</section>
    </>}
  </>
}
