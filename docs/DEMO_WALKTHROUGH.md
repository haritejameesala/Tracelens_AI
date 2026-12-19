# TraceLens visual demo walkthrough

> A judge-facing walkthrough of the complete incident-learning story. Follow the six stages in order so the audience can see that TraceLens learns from a confirmed incident and applies that experience cautiously to a later one.

**Live application:** [TraceLens](https://tracelens-frontend-production.up.railway.app)  
**API reference:** [OpenAPI / Swagger](https://tracelensai-production.up.railway.app/docs)  
**Detailed Hindsight procedure:** [Hindsight demo guide](HINDSIGHT_DEMO.md)

## Screenshot evidence status

The public deployment exposes the secure sign-in screen before any product workspace. The screenshot below was captured from the live deployment on 19 December 2026. It is genuine deployment evidence, but it is **not** evidence of incident resolution, Hindsight retention, recall or Memory Explorer behavior.

The six product screenshots must be captured from an authenticated demo session with the synthetic project and provider status visible. They are intentionally not replaced with mockups or generated illustrations.

![Live TraceLens secure workspace entry screen](assets/demo/00-live-entry.png)

*Figure 0 — Live deployment entry point. Authentication is required before incident and memory screens can be inspected.*

## The six-stage story

Use one consistent synthetic service and project throughout. A recommended narrative is a connection-exhaustion incident affecting the Orders API. Confirm the actual root cause and remediation in the first incident; later create a related but non-identical incident.

### 1. First incident and confirmed resolution

**Walkthrough**

1. Open the synthetic E2E Lab project and select the first connection-exhaustion incident.
2. Show its incident timeline, service/component, environment and available traces, metrics and logs.
3. Run the investigation and review the Lead and Challenger findings.
4. Resolve the incident only after the team has established the root cause and performed the remediation.
5. Enter the confirmed root cause, action taken, observed result and lessons.

**Screenshot must prove:** incident identity and affected service; evidence and investigation result; an explicitly engineer-confirmed outcome; and what was done plus the observed result.

**Narration:** “TraceLens does not learn from an AI guess. It learns from an outcome an engineer has confirmed after investigating the evidence.”

**Capture file:** 01-confirmed-incident.png

### 2. Successful Hindsight retention

**Walkthrough**

1. Open the outcome detail or Memory Explorer.
2. Show the retention lifecycle for the outcome.
3. Confirm that Hindsight is configured and the outcome reaches the successful retained state.
4. Keep provider status and project/component/environment scope visible.

**Screenshot must prove:** provider-backed retained status, not merely a PostgreSQL record; the provider is Hindsight rather than a local fallback; and the retained experience links to the confirmed incident.

**Narration:** “PostgreSQL guarantees that our confirmed outcome is durable. Hindsight provides the persistent experience layer that makes it retrievable in a later investigation.”

**Capture file:** 02-hindsight-retention.png

### 3. Second incident and actual Hindsight recall

**Walkthrough**

1. Create or select a later, related incident involving the same project, service/component and environment.
2. Use a related but not identical incident description.
3. Start a new investigation.
4. Open the recalled-experience or memory retrieval details.

**Screenshot must prove:** this is a distinct, later incident; recall came from the Hindsight provider; the returned memory refers to the first confirmed outcome; and the scope matches the correct project/component/environment.

**Narration:** “Now the same service has another incident. TraceLens retrieves the earlier confirmed experience instead of starting with a blank slate.”

**Capture file:** 03-hindsight-recall.png

### 4. Show how recalled memory changes the investigation

**Walkthrough**

1. Open the second incident's investigation report.
2. Show the recalled experience supplied as historical context to the Lead investigator.
3. Point out the earlier root cause, remediation and lessons relevant to the new incident.
4. Show the current evidence and independent Challenger/verifier assessment.
5. If possible, change an architecture dependency or introduce evidence that contradicts an old assumption. Show the old remediation being flagged for revalidation or contradiction rather than blindly repeated.

**Screenshot must prove:** recalled experience is present in the later investigation; current incident evidence remains distinct; historical memory is advisory rather than current telemetry; and the deterministic verifier independently evaluates whether the old remediation still applies.

**Narration:** “The memory changes what the investigator knows and considers. It does not dictate the answer. TraceLens checks the old assumptions against today's architecture and evidence.”

**Capture file:** 04-memory-influences-investigation.png

### 5. Memory Explorer: show the learning history

**Walkthrough**

1. Open the Experience memory / Memory Explorer workspace.
2. Show the confirmed-outcome library and retention states.
3. Open the first outcome to show provenance, version and scope.
4. Show the later recall or related experience, where available.
5. If demo data supports it, show architecture history, Memory Critic findings or reviewed remediation effectiveness. Do not imply unmeasured metrics are measured.

**Screenshot must prove:** memory is inspectable and tied to confirmed outcomes; retention state and provenance are visible; history is project-scoped; and charts use actual persisted/reviewed data.

**Narration:** “This is not an opaque vector store. Engineers can inspect what was remembered, why it was trusted, when it was corrected and how it relates to the system's architecture.”

**Capture file:** 05-memory-explorer.png

### 6. A clear, polished UI walkthrough

**Walkthrough**

Show the product in a deliberate sequence, without jumping between unrelated screens:

1. Incidents — identify the operational problem.
2. Alerts and evidence — establish what the system observed.
3. Architecture history — establish service context.
4. Investigations — show multi-perspective reasoning.
5. Verification — show the deterministic safety decision.
6. Experience memory — show retention and later recall.

Keep the same project, service and incident pair visible throughout. Use a clean browser viewport, close developer tools, hide credentials and avoid long loading pauses.

**Screenshot must prove:** navigation between workspaces is clear; project and service context are consistent; statuses and evidence are legible; and the interface supports the full story without requiring judges to understand internal APIs.

**Narration:** “TraceLens brings incident response, architecture context, investigation, verification and operational learning into one SRE workspace.”

**Capture file:** 06-workspace-overview.png

## Capture checklist

| File | Required evidence | Status |
|---|---|---|
| 00-live-entry.png | Public deployment entry screen | Captured |
| 01-confirmed-incident.png | Engineer-confirmed first incident outcome | Needs authenticated capture |
| 02-hindsight-retention.png | Successful Hindsight provider retention | Needs authenticated capture |
| 03-hindsight-recall.png | Actual Hindsight recall in second incident | Needs authenticated capture |
| 04-memory-influences-investigation.png | Recalled context and independent verification | Needs authenticated capture |
| 05-memory-explorer.png | Learning history, scope and provenance | Needs authenticated capture |
| 06-workspace-overview.png | Polished authenticated workspace | Needs authenticated capture |

## Evidence integrity rules

- Never label a PostgreSQL fallback result as Hindsight recall.
- Never label a pending/failed retention attempt as successful retention.
- Never use a static mockup as proof of a live product capability.
- Keep synthetic E2E Lab data labelled as synthetic.
- Redact API keys, bearer tokens, email addresses and private data before committing screenshots.
- Record deployment URL, capture date and commit SHA in the demo evidence log.
- If a workflow is not demonstrated live, describe it as documented or implemented—not verified in the hosted environment.

## Recommended presentation timing

| Stage | Time |
|---|---:|
| First incident and confirmed resolution | 60 sec |
| Hindsight retention | 30 sec |
| Second incident and recall | 60 sec |
| Investigation influence and verification | 90 sec |
| Memory Explorer | 45 sec |
| Workspace tour and close | 45 sec |
| **Total** | **5 min 30 sec** |

The most important moment is the transition from stage 2 to stage 4: show that a confirmed experience was retained by Hindsight, recalled during a later incident, used as advisory context, and checked against current evidence. That is the core proof that TraceLens learns safely over time.
