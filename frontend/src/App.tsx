import { useState, type ReactNode } from 'react'
import {
  Activity, AlertCircle, ArrowDownRight, ArrowRight, Bell, Check, ChevronDown,
  ChevronRight, CircleHelp, Clock3, Command, FileText, Flame,
  Home, ListTodo, MoreHorizontal, Radio, Search, Settings,
  ShieldCheck, Siren, Sparkles, Users,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { BackendWorkspace } from '@/components/BackendWorkspace'
import { AgentInvestigationFeed } from '@/components/sre/AgentInvestigationFeed'
import { IncidentTopBar } from '@/components/sre/IncidentTopBar'
import { RemediationCommsDrawer } from '@/components/sre/RemediationCommsDrawer'
import { TelemetryWorkbench } from '@/components/sre/TelemetryWorkbench'
import { alerts, incident, remediation } from '@/data/mockIncident'

const teamTabs = ['Overview', 'Incidents', 'Agent Investigation', 'Telemetry', 'Follow-ups']
const sidebarCore = [
  { label: 'Home', icon: Home }, { label: 'Search', icon: Search },
  { label: 'My tasks', icon: ListTodo, count: '2' }, { label: 'Settings', icon: Settings },
]

function SectionLabel({ children }: { children: ReactNode }) {
  return <div className="rail-section-label">{children}</div>
}

function App() {
  const [activeNav, setActiveNav] = useState('Incidents')
  const [activeTab, setActiveTab] = useState('Overview')
  const [showAllFollowups, setShowAllFollowups] = useState(false)
  const [showAlerts, setShowAlerts] = useState(false)

  function selectTeamTab(tab: string) {
    setActiveTab(tab)
    const targetId: Record<string, string> = {
      Incidents: 'active-incidents',
      'Agent Investigation': 'agent-investigation',
      Telemetry: 'telemetry-workbench',
      'Follow-ups': 'followups',
    }
    const target = targetId[tab]
    if (target) window.requestAnimationFrame(() => document.getElementById(target)?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
    else window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  return (
    <div className="daylight-shell">
      <aside className="sidebar" aria-label="Main navigation">
        <button className="workspace-switcher" aria-label="Switch workspace">
          <span className="brand-mark"><Activity size={16} strokeWidth={2.5} /></span>
          <span className="workspace-copy"><b>TraceLens AI</b><small>Acme Systems</small></span>
          <ChevronDown size={14} />
        </button>
        <nav className="core-nav" aria-label="Workspace">
          {sidebarCore.map(({ label, icon: Icon, count }) => (
            <button key={label} className={`rail-link ${activeNav === label ? 'active' : ''}`} onClick={() => setActiveNav(label)}>
              <Icon size={15} /><span>{label}</span>{count && <span className="rail-count">{count}</span>}
            </button>
          ))}
        </nav>

        <SectionLabel>Your teams <ChevronDown size={12} /></SectionLabel>
        <button className="rail-link team-link" onClick={() => setActiveNav('Platform reliability')}>
          <span className="team-mark"><Activity size={13} /></span><span>Platform reliability</span><span className="team-count">1</span>
        </button>

        <SectionLabel>On-call <ChevronDown size={12} /></SectionLabel>
        <div className="rail-group">
          <button className="rail-link" onClick={() => setActiveNav('Alerts')}><Bell size={14} /><span>Alerts</span></button>
          <button className="rail-link" onClick={() => setActiveNav('Schedules')}><Clock3 size={14} /><span>Schedules</span></button>
        </div>

        <SectionLabel>Response <ChevronDown size={12} /></SectionLabel>
        <div className="rail-group">
          <button className={`rail-link ${activeNav === 'Incidents' ? 'active' : ''}`} onClick={() => setActiveNav('Incidents')}><Siren size={14} /><span>Incidents</span><span className="rail-count red-count">1</span></button>
          <button className="rail-link" onClick={() => { setActiveNav('Follow-ups'); selectTeamTab('Follow-ups') }}><ListTodo size={14} /><span>Follow-ups</span></button>
          <button className="rail-link" onClick={() => setActiveNav('Post-mortems')}><FileText size={14} /><span>Post-mortems</span></button>
        </div>

        <div className="sidebar-bottom">
          <div className="sidebar-help"><CircleHelp size={14} /><span>Help center</span><Command size={12} /></div>
          <div className="oncall-status"><span className="status-indicator" /><span>You’re not on call</span><button aria-label="Open on-call status"><MoreHorizontal size={16} /></button></div>
        </div>
      </aside>

      <div className="workspace">
        <header className="workspace-header">
          <div className="breadcrumbs"><span>Acme Systems</span><ChevronRight size={13} /><b>Platform reliability</b></div>
          <div className="header-actions">
            <Badge variant="outline" className="fixture-pill"><span className="status-dot mint" /> SYNTHETIC WORKSPACE</Badge>
            <Button variant="ghost" size="icon-sm" aria-label="Notifications" className="header-icon"><Bell size={16} /><i /></Button>
            <span className="avatar avatar-user">HT</span>
          </div>
        </header>

        <main className="workspace-main">
          <section className="team-heading">
            <div className="team-heading-main">
              <span className="team-emblem"><Activity size={19} /></span>
              <div><div className="team-title-line"><h1>Platform reliability</h1><button className="favorite-button" aria-label="Add team to favorites">☆</button></div><p>Incident response and service health</p></div>
            </div>
            <div className="team-heading-actions">
              <div className="avatar-stack" aria-label="Two team members"><span className="avatar avatar-green">AK</span><span className="avatar avatar-cream">RS</span></div>
              <span className="team-members"><b>2 members</b><span>·</span><span><i className="status-dot mint" /> 1 on call</span></span>
              <Button variant="outline" size="sm" className="request-cover"><Users size={14} /> Request cover</Button>
            </div>
          </section>

          <nav className="team-tabs" aria-label="Team views">
            {teamTabs.map((tab) => <button key={tab} className={`team-tab ${activeTab === tab ? 'selected' : ''}`} onClick={() => selectTeamTab(tab)}>{tab}{tab === 'Incidents' && <span className="tab-count">1</span>}</button>)}
          </nav>
          <BackendWorkspace />
          <IncidentTopBar />

          <div className="alert-banners">
            <div className="callout callout-critical">
              <span className="callout-icon"><AlertCircle size={16} /></span>
              <div className="callout-copy"><b>Remediation needs your approval</b><span>{remediation.title} is ready for a human review.</span></div>
              <Button size="sm" className="charcoal-button" onClick={() => document.getElementById('remediation-review')?.scrollIntoView({ behavior: 'smooth', block: 'center' })}>Review action <ArrowRight size={13} /></Button>
            </div>
            <div className="callout callout-warning">
              <span className="callout-icon"><Flame size={16} /></span>
              <div className="callout-copy"><b>Checkout SLO is burning fast</b><span>{incident.sloBurnRate}× burn rate · customer impact is ongoing.</span></div>
              <Button variant="outline" size="sm" className="charcoal-outline" onClick={() => selectTeamTab('Telemetry')}>View signals <ArrowRight size={13} /></Button>
            </div>
          </div>

          <div className="dashboard-grid">
            <div className="dashboard-main-column">
              <Card id="active-incidents" className="daylight-card active-incidents-card">
                <div className="card-heading-row"><div><div className="heading-with-count"><h2>Active incidents</h2><span className="count-muted">1</span></div><p className="section-description">Current incidents owned by this team</p></div><button className="text-action" onClick={() => selectTeamTab('Incidents')}>View all <ArrowRight size={13} /></button></div>
                <div className="incident-summary-strip"><span><i className="summary-dot critical-dot" /> <b>1</b> Critical</span><span><i className="summary-dot minor-dot" /> <b>0</b> Minor</span><span className="summary-open"><Radio size={13} /> Live response</span></div>
                <div className="stage-heading"><span className="stage-symbol investigating-symbol"><Search size={12} /></span><b>Investigating</b><span>1</span></div>
                <button className="incident-row" onClick={() => setActiveNav('Incidents')}>
                  <Badge className="incident-severity-pill">SEV-1</Badge>
                  <span className="incident-row-id">{incident.id}</span>
                  <span className="incident-row-title"><b>Checkout latency spike</b><small><span className="service-tag"><Activity size={11} /> checkout-api</span><span>·</span><span>us-east-1</span></small></span>
                  <span className="agent-owner"><Sparkles size={13} /> TraceLens AI</span>
                  <span className="incident-row-time"><small>Open</small><b className="tabular-nums">19m 42s</b></span><ChevronRight size={15} className="row-chevron" />
                </button>
                <div className="stage-heading fixing-heading"><span className="stage-symbol fixing-symbol"><ArrowDownRight size={12} /></span><b>Fixing</b><span>0</span></div>
                <div className="empty-stage">No incidents in this stage</div>
                {showAlerts && <div className="related-alerts"><div className="related-alerts-head"><b>Related signals</b><span>{alerts.length} signals</span></div>{alerts.slice(0, 3).map((alert) => <div className="related-alert-row" key={alert.id}><span className={`mini-severity ${alert.severity === 'SEV-1' ? 'critical-dot' : 'minor-dot'}`} /><span>{alert.title}</span><code>{alert.timestamp}</code></div>)}</div>}
                <div className="card-footer-action"><span><i className="status-dot red" /> 1 incident open</span><button className="text-action" onClick={() => setShowAlerts((value) => !value)}>{showAlerts ? 'Hide related signals' : 'Show related signals'} <ChevronDown size={13} /></button></div>
              </Card>

              <div className="detail-stack">
                <div id="agent-investigation"><AgentInvestigationFeed /></div>
                <div id="telemetry-workbench"><TelemetryWorkbench /></div>
              </div>

              <Card id="followups" className="daylight-card followups-card">
                <div className="card-heading-row"><div><div className="heading-with-count"><h2>Follow-ups &amp; remediations</h2><span className="count-muted">3</span></div><p className="section-description">Keep incident work moving after the first response</p></div><button className="text-action" onClick={() => selectTeamTab('Follow-ups')}>View all <ArrowRight size={13} /></button></div>
                <div className="followup-progress"><b>2</b><span>outstanding</span><span className="progress-change">· 1 completed</span></div>
                <FollowupRow title="Validate payment retry pressure after mitigation" incidentId="INC-014" progress={0} owner="AK" />
                <FollowupRow title="Confirm checkout latency returned within SLO" incidentId="INC-014" progress={0} owner="RS" />
                {showAllFollowups && <FollowupRow title="Capture architecture and deployment evidence" incidentId="INC-014" progress={100} owner="HT" done />}
                <div className="followup-bottom"><span>Fixture follow-ups · no tasks synced</span><button className="text-action" onClick={() => setShowAllFollowups((value) => !value)}>{showAllFollowups ? 'Show fewer' : 'View all 3'} <ArrowRight size={13} /></button></div>
              </Card>
            </div>

            <aside className="dashboard-context-column">
              <div id="remediation-review"><RemediationCommsDrawer /></div>
              <Card className="daylight-card oncall-card">
                <div className="card-heading-row"><div><div className="heading-with-count"><h2>On-call &amp; communications</h2><span className="count-muted">1</span></div><p className="section-description">Coverage and incident channels</p></div><button className="text-action" onClick={() => setActiveNav('Schedules')}>View all <ArrowRight size={13} /></button></div>
                <div className="oncall-now-label">ON CALL NOW</div>
                <div className="oncall-person"><span className="avatar avatar-green">AK</span><span><b>Alex Kim</b><small>Primary · Platform reliability</small></span><Badge className="oncall-pill"><i className="status-dot mint" /> On call</Badge></div>
                <div className="coverage-note"><Clock3 size={14} /><span>Shift ends at 18:00 UTC</span><span className="tabular-nums">in 3h 28m</span></div>
                <div className="comms-channel-row"><span className="channel-icon slack-icon">#</span><span><b>#inc-014-checkout</b><small>Slack channel · not connected</small></span><Badge variant="outline" className="not-connected">Preview</Badge></div>
                <div className="comms-channel-row"><span className="channel-icon pd-icon"><Radio size={13} /></span><span><b>PagerDuty incident</b><small>Updates are not being sent</small></span><Badge variant="outline" className="not-connected">Preview</Badge></div>
                <div className="oncall-footer"><ShieldCheck size={14} /><span>Human approval is required for operational changes.</span></div>
              </Card>
              <div className="evidence-integrity"><ShieldCheck size={13} /><span>Demo data is labeled synthetic. No live providers are connected.</span></div>
            </aside>
          </div>
          <footer className="workspace-footer"><span><i className="status-dot mint" /> Synthetic fixture · provider connections disabled</span><span>TraceLens AI <b>2.0</b><span className="footer-dot">·</span> Last refreshed <time className="tabular-nums">14:32 UTC</time></span></footer>
        </main>
      </div>
    </div>
  )
}

function FollowupRow({ title, incidentId, progress, owner, done = false }: { title: string; incidentId: string; progress: number; owner: string; done?: boolean }) {
  return <div className={`followup-row ${done ? 'is-done' : ''}`}><span className={`task-checkbox ${done ? 'checked' : ''}`}>{done && <Check size={11} />}</span><div className="followup-task"><b>{title}</b><small>{incidentId} <span>·</span> {done ? 'Completed' : 'Due today'}</small></div><div className="followup-meter"><span><i style={{ width: `${progress}%` }} /></span><b>{progress}%</b></div><span className="avatar avatar-small">{owner}</span></div>
}

export default App
