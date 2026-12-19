# Hindsight demo: prove that TraceLens learns

This guide demonstrates the Hindsight learning loop. The goal is to show that a confirmed operational experience is retained and later recalled in a related investigation—not merely that a memory screen exists.

## The story

A database connection-exhaustion incident affects the Orders API. An engineer confirms the root cause and records the remediation and observed outcome. TraceLens retains that experience in Hindsight. Later, a related incident occurs. TraceLens recalls the earlier experience, gives it to the Lead investigator as historical context, and independently checks whether the old remediation's assumptions still hold in the current architecture.

## Provider configuration

The current Hindsight Cloud API base URL documented by Hindsight is `https://api.hindsight.vectorize.io`. TraceLens uses that as its default in `backend/config.py` and `.env.example`. The demo uses a project-scoped bank ID derived by the backend:

```text
org-{organization_id}-project-{project_id}
```

Do not manually substitute a bank ID from another organization/project. The adapter derives it from the authenticated records. Configure:

```env
HINDSIGHT_API_KEY=your_hindsight_api_key
HINDSIGHT_BASE_URL=https://api.hindsight.vectorize.io
```

Hindsight's current [Cloud API reference](https://docs.hindsight.vectorize.io/api-reference/reflect/) documents this API host. TraceLens currently uses the bank, retain and recall endpoints; it does not call `reflect()`.

## Before the demo

- Use the hosted TraceLens demo and a dedicated synthetic project.
- Configure a valid Hindsight Cloud API key on the backend.
- Confirm that the Hindsight bank can be reached.
- Use synthetic incident data only.
- Have one confirmed incident outcome and one later related incident available.
- Keep the Hindsight provider status visible in the UI.
- Do not expose API keys, bearer tokens or credentials in screenshots or screen recordings.

## Run the learning loop

### 1. Investigate the first incident

1. Open the E2E Lab project.
2. Select the synthetic connection-exhaustion incident.
3. Run an investigation.
4. Review incident evidence, architecture context and the report.
5. Resolve the incident only after the team has a confirmed root cause and remediation.

### 2. Confirm the outcome

In the incident resolution form, record:

- **Confirmed root cause:** the cause the engineer/team actually established.
- **Action taken:** the remediation actually performed.
- **Observed result:** what changed after the remediation.
- **Lessons:** operational knowledge worth carrying into future incidents.

The outcome form records the team's confirmed resolution; it does not itself execute a production change.

### 3. Verify retention

1. Open Memory Explorer or the outcome detail.
2. Inspect the retention status.
3. Confirm the provider is configured and the outcome reaches the successful retained state.
4. If the state is pending or failed, inspect the retry/error category and retry after the provider is healthy.

Do not claim Hindsight retention solely because the outcome appears in PostgreSQL. The provider retention status must confirm the Hindsight write.

### 4. Create a later related incident

1. Create or select a second incident involving the same service/component and environment.
2. Use a related but not identical incident description.
3. Start a new investigation.
4. Open Memory retrieval or the investigation's recalled-experience section.

### 5. Prove recall and its influence

Show the historical query/context, provider status, recalled confirmed experience, project/component/environment scope, and how the Lead uses that experience as context for diagnostics or remediation suggestions.

The recalled experience is advisory. It is not current telemetry and does not prove that the old fix is still correct.

### 6. Prove temporal safety

Open Verification and run deterministic verification for the historical recommendation. Show whether its accepted assumptions are applicable, contradicted or require revalidation based on current architecture and evidence.

A useful demo deliberately changes an architecture dependency or uses evidence that contradicts an old assumption. The important result is that TraceLens does not blindly replay a historical fix.

## Evidence to capture

| Screenshot | What it should prove |
|---|---|
| Confirm incident resolution | Engineer-confirmed root cause, action, result and lessons |
| Memory Explorer / retention detail | Provider-backed retention state and scoped memory |
| Memory retrieval | Hindsight provider status and a relevant recalled experience |
| Investigation report | Recalled context appears in the later investigation |
| Verification | Historical recommendation is checked against current architecture/evidence |

## Troubleshooting

| Symptom | What to check |
|---|---|
| Hindsight is not configured | Backend `HINDSIGHT_API_KEY` and `HINDSIGHT_BASE_URL` |
| Retention stays pending | Worker health, due retry time and backend logs |
| Retention fails | Provider connectivity, credentials, bank setup and safe retry |
| Recall returns no experience | Confirm retention succeeded, bank/project scope matches, query is relevant and component/environment match |
| UI shows local recall | Do not describe it as Hindsight provider recall; confirm provider status and run again |
| Old fix is contradicted | Inspect current architecture events and evidence references; this may be the expected safe outcome |

## 60-second judge narration

“Most incident tools tell us what is happening right now. TraceLens also remembers what our team learned last time. We investigate this first incident, confirm the actual root cause and resolution, and retain that experience in Hindsight. Now we open a related incident. TraceLens recalls the previous experience and gives it to the investigator—but it does not blindly repeat the old fix. It checks the assumptions against the architecture and evidence we have today. That is the difference between an AI that answers once and an operational agent that learns over time.”
