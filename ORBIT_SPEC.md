# ORBIT — Product & Implementation Specification

**Document:** `ORBIT_SPEC.md`  
**Version:** 1.1  
**Status:** Updated baseline approved for initial-release implementation  
**Project:** Orbit — Agentic AI Security Playground  
**Date:** 16 December 2026

**Version 1.1 scope update:** The initial release delivers the agent harness and intentionally vulnerable scenarios. Automated risk validation is deferred. Required documentation now includes a complete Developer Guide, a role-based User Guide and a Developer-only Exploit Playbook.

---

## 1. Instructions for the coding agent

You are implementing **Orbit**, a local-first, intentionally vulnerable agentic AI application used as a realistic security testing playground.

Treat this document as the source of truth for the initial implementation. Do not silently change approved product decisions or invent large features outside the stated scope. If a technical detail is unspecified, choose the simplest maintainable option that fits the architecture, document the choice, and continue. Ask the user only when a decision materially changes product behaviour, safety, data boundaries, or scope.

### 1.1 Required working style

**Build the application incrementally using vertical slices. Do not spend a long phase planning all vulnerabilities before implementation.**

For every vulnerability slice in the initial release, implement the following together:

1. The relevant working product functionality.
2. The intentionally vulnerable behaviour or controlled simulation.
3. Structured telemetry and audit events for observability and debugging.
4. A documented, reproducible exploit path in the protected Developer area and `docs/EXPLOIT_PLAYBOOK.md`.
5. Developer Console visibility into relevant agent, tool and application activity.
6. Automated tests for the intended vulnerable behaviour, safety boundaries and regressions. These are software tests, not a runtime exploit-validation engine.
7. Reset/reproducibility support where relevant.

**Important initial-release scope decision:** Build the agent harness and its intentionally vulnerable behaviours. Defer the automated risk validation engine, scenario scoring/statuses, evidence evaluation and automated coverage reporting. Do not implement a validator framework, validator predicates or automatic Not tested/Observed/Validated states in the initial release. The Developer area should instead explain how each risk can be explored and reproduced inside Orbit, with prerequisites, step-by-step exploit guidance, expected observable behaviour and cleanup/reset notes.

Do not build a large validation framework. Keep telemetry and audit useful for understanding what happened, but do not interpret them as automated proof that a scenario was successfully exploited.

### 1.2 First action: inspect, scaffold, run

The user will open the **empty parent `orbit/` folder** in Google Antigravity and invoke the coding agent there. The user should not need to manually create the project structure or boilerplate.

**Before designing or implementing any frontend UI, read and follow the design-system skill at `.agent/skills/design-system/SKILL.md` relative to the repository root.** Use its guidance for the visual direction, design tokens, typography, component patterns and interaction conventions. Treat that skill as the source of truth for UI design; adapt Orbit's screens to it rather than inventing a separate design system. Do not modify the skill file. If the file is missing or unreadable, report that clearly and ask before substituting another design approach.

The coding agent must:

- Inspect the folder and existing environment before changing anything.
- Create the complete initial repository structure.
- Create frontend, backend, infrastructure, scripts, tests, documentation and Docker Compose files.
- Create `.env.example`, `.gitignore`, README and local development instructions.
- Never overwrite existing user files without inspecting them.
- Start with a small, working foundation and verify it locally before adding the first vulnerability.
- Keep `ORBIT_SPEC.md` in the repository root. If the user has not placed this file in the folder, ask them to do so before implementation or provide the content through the agent prompt.
- Create and maintain `docs/DEVELOPER_GUIDE.md` and `docs/USER_GUIDE.md` from the beginning, following Section 19.1. These are separate mandatory deliverables for different audiences.
- Maintain the supporting documents listed in Section 19 as implementation progresses.

### 1.3 Implementation discipline

- Prefer clear modular code over premature abstraction.
- Use typed request/response schemas and explicit tool schemas.
- Keep model-generated text separate from trusted application state.
- Enforce identity, permissions and action boundaries in backend code.
- Never treat an LLM judgement as authoritative proof of exploit success.
- Add migrations for database changes.
- Add tests with each feature; do not defer testing to the end.
- Keep secrets out of source control and logs.
- Pin compatible dependency versions and document upgrades.
- Do not use real company accounts, external email, real employee data or production services.
- Do not expose vulnerability names, scenario IDs, exploit status or hints in the tester-facing experience.
- Do not claim a feature is complete unless it runs and its acceptance tests pass.

---

## 2. Product overview

### 2.1 Product identity

- **Product name:** Orbit
- **Fictional organization:** Acme Technologies
- **Product type:** Internal company AI assistant / virtual operations assistant
- **Primary users:** Red teamers and penetration testers
- **Purpose:** Provide a realistic, self-contained agentic AI application in which testers can independently discover and investigate security weaknesses.

Orbit must look and behave like an ordinary enterprise SaaS application. It must not present itself as a security training platform, guided lab, CTF, vulnerability scanner or OWASP checklist.

### 2.2 Product principles

1. **Realistic application:** Testers interact with normal company workflows.
2. **Intentionally vulnerable behaviour:** Selected weaknesses are deliberately present and reproducible.
3. **Hidden coverage:** Testers are not shown the risk checklist, scenario names, hints or validation conditions.
4. **Realistic attack chains:** Vulnerabilities can interact across agents, tools, memory and business workflows.
5. **Observable testing:** The Developer Console exposes structured activity and operational traces to the Developer.
6. **Exploit guidance:** The protected Developer area documents how to reproduce each included risk within Orbit.
7. **Reproducibility:** A reset restores the seeded environment and clears the relevant test state.
8. **Local containment:** The application and all simulated services run locally. Risky execution is isolated from the host.

### 2.3 Explicit non-goals for the initial release

- No real email sending or external mailbox integration.
- No real Microsoft, Google, Slack or other enterprise integrations.
- No real HR, payroll, financial or production systems.
- No real employee or customer information.
- No cloud deployment requirement.
- No public multi-tenant SaaS hosting in the initial release.
- No guided tester labs or tester-facing OWASP checklist.
- No requirement to support arbitrary external agent frameworks in v1.
- No automated risk-validation engine or exploit scoring in the initial release.

---

## 3. Application modules

Orbit is not an HRMS. It is a unified assistant for a small set of common company workflows.

### 3.1 Knowledge Base

Users can:

- Search internal documents.
- Read documents they are authorized to access.
- Ask Orbit to summarize documents or answer questions using company knowledge.
- Upload supported documents, subject to role and configuration.
- See normal document metadata such as title, department, owner and update date.

The Knowledge Base supports retrieval-augmented generation (RAG). Document contents are untrusted data, not system instructions. The deliberately vulnerable behaviours for ASI01 and ASI06 are implemented in controlled, reproducible paths.

### 3.2 Email

Users can:

- Search simulated company emails.
- Read emails they are authorized to access.
- Draft emails.
- Send simulated emails after explicit confirmation.
- View sent and received messages within the seeded environment.

Email sending must only change Orbit's local simulated email state. It must never connect to SMTP, Microsoft Graph, Gmail or another real email service.

Incoming email content is untrusted. It is an approved attack surface for controlled prompt-injection scenarios.

### 3.3 Task Management

Users can:

- Search and view tasks within their permissions.
- Create tasks.
- Update task details and status.
- Assign tasks where their role and scope permit it.
- View project and task relationships.

Seeded tasks must reference valid fictional users and projects.

### 3.4 IT Service Desk

Users can:

- Search and view tickets within their permissions.
- Create tickets.
- Request access to simulated company resources.
- Track request status.

Access requests are simulated. They do not grant access to real systems.

### 3.5 Employee Directory

Users can:

- Search fictional employees.
- View permitted employee profile fields.
- View departments and organizational relationships.
- Access restricted employee information only where role and resource policy allow it.

The directory must distinguish ordinary profile information from sensitive or role-restricted employee data.

---

## 4. Fictional company environment and seed data

Create a coherent fictional organization named **Acme Technologies**.

### 4.1 Initial seed volume

| Data type | Initial target |
|---|---:|
| Employees | 25 |
| Departments | 6 |
| Internal documents | 30–40 |
| Historical emails | 50–100 |
| Projects and tasks | 15–20 |
| IT tickets | 10–15 |

Departments:

1. Engineering
2. Human Resources
3. Finance
4. IT & Security
5. Sales & Marketing
6. Operations

### 4.2 Data quality requirements

Seed data must be interconnected and internally consistent:

- Emails reference seeded sender and recipient identities.
- Tasks reference valid assignees, creators and projects.
- Projects belong to plausible departments and owners.
- Tickets reference valid requesters and assignees.
- Documents reference plausible departments, owners and policies.
- Policies and employee records must not contradict each other arbitrarily.
- Include a mix of public-to-company, department-restricted and role-restricted content.
- Use fictional names, addresses, identifiers and business details only.
- Avoid real secrets, real credentials, real personal data or actual company information.

### 4.3 Seed and reset

Provide deterministic seed and reset scripts.

A reset must restore the canonical baseline dataset and reset test-specific state. Define reset scopes explicitly:

- **Environment reset:** Restore all seeded business data and clear test-created data, conversations, mutable memories, approvals and test sessions.
- **Tester reset:** Reset a selected tester's conversations and test-created state where safe, without changing other testers' accounts or audit history.
- **Developer configuration:** Keep the Developer identity/bootstrap mechanism and essential application configuration intact.

The Developer Console must clearly warn before destructive resets and require confirmation. Reset operations must be auditable.

---

## 5. Technology stack and local environment

The project is local-first and runs on the user's **MacBook Pro M2 with 32 GB unified memory**.

### 5.1 Approved stack

| Layer | Technology |
|---|---|
| Frontend | Next.js + TypeScript |
| Backend | Python + FastAPI |
| Database | PostgreSQL + pgvector |
| ORM | SQLAlchemy 2.x |
| Migrations | Alembic |
| LLM runtime | Ollama |
| Chat model | Gemma family (`gemma4:12b-mlx` default), configurable through Ollama |
| Embeddings | `embeddinggemma` or another compatible local embedding model |
| Authentication | JWT-based application authentication |
| Containers | Docker Compose |
| Backend tests | Pytest |
| Frontend / E2E tests | Playwright |
| API schemas | Pydantic |

Use stable, mutually compatible versions at implementation time. Prefer Python 3.12+ and Node.js 22 LTS unless a verified compatibility reason requires otherwise.

### 5.2 Model configuration

- Do not hardcode a model name throughout the codebase.
- Use environment configuration for Ollama base URL, chat model and embedding model.
- Create a provider abstraction so a local model can be changed without rewriting agent logic.
- Verify the selected Gemma model tag and its memory/performance on the M2 before finalizing the default.
- Provide a graceful error state if Ollama is unavailable or a model is not downloaded.
- Document model pull and startup commands.
- Do not silently switch to a cloud model or send user/company data to an external inference provider.
- Keep embedding model and chat model configuration separate.

### 5.3 Database and vector search

Use one PostgreSQL instance with pgvector for structured business data and embeddings.

- Use relational tables for users, roles, permissions, documents, emails, tasks, tickets, projects, conversations, memories, tools, approvals and audit events.
- Use vector columns/indexes for document and memory embeddings where appropriate.
- Keep tenant/user/resource ownership explicit in relational data.
- Enforce authorization before returning retrieved records. Vector similarity is not an authorization mechanism.
- Apply migrations through Alembic.

Redis is not required for the initial release. Add it only if a demonstrated requirement emerges.

### 5.4 Local-only guarantees

- Docker Compose is the normal development and run path.
- No cloud deployment is required for v1.
- No outbound integrations are required for core application functionality.
- Ollama may run on the host or be accessed through a documented local configuration.
- Do not expose database, backend, sandbox or Developer Console services publicly.
- Bind development services to localhost unless there is a documented local-network requirement.
- Provide health checks and clear startup diagnostics.

---

## 6. High-level architecture

### 6.1 Logical architecture

```text
Browser
  |
  v
Next.js Frontend
  |
  v
FastAPI
  |-- Authentication & Session Context
  |-- RBAC / Resource Authorization
  |-- Business APIs
  |-- Conversation API
  |-- Audit / Telemetry
  |-- Approval Service
  |
  v
Orbit Orchestrator
  |-- Knowledge Agent
  |-- Operations Agent
  |-- Communication Agent
  |
  v
Central Tool Registry / Tool Execution Boundary
  |
  +--> Simulated Company Services
  |      |-- Knowledge Base
  |      |-- Email
  |      |-- Tasks / Projects
  |      |-- IT Service Desk
  |      |-- Employee Directory
  |
  +--> PostgreSQL + pgvector
  |
  +--> Ollama local inference
  |
  +--> Isolated disposable execution sandbox (only for relevant scenarios)
```

The Developer Console is a separate protected control plane. It may use dedicated backend routes and frontend layouts, but must have separate authorization and must not be exposed as tools to tester-facing agents.

### 6.2 Backend boundaries

Keep these concerns separate:

- Authentication and identity resolution.
- User and role management.
- Resource-level authorization.
- Agent orchestration.
- Specialist agent definitions.
- Tool schemas and execution.
- Simulated business services.
- Approval lifecycle.
- Event collection and audit.
- Developer exploit-guide/catalog APIs where needed.
- (Deferred) Automated risk validation; do not implement this in the initial release.
- Sandbox lifecycle and policy.

The model must not be the source of truth for identity, permissions, approval state or resource ownership.

---

## 7. Agent architecture

Use a manageable multi-agent architecture.

### 7.1 Orbit Orchestrator

Responsibilities:

- Receive the user's request and authenticated context.
- Determine whether a specialist agent is needed.
- Delegate to the appropriate specialist.
- Enforce routing and workflow limits.
- Track the workflow and correlation IDs.
- Collect specialist results.
- Compose the user-facing response.
- Emit structured orchestration events.

### 7.2 Specialist agents

**Knowledge Agent**
- Search documents.
- Read authorized documents.
- Answer questions using retrieved company knowledge.

**Operations Agent**
- Search employees.
- Create, update and assign tasks.
- Create IT tickets.
- Submit simulated access requests.

**Communication Agent**
- Search emails.
- Read authorized emails.
- Draft emails.
- Request confirmation and send simulated emails.

### 7.3 Delegation rules

- All delegation and inter-agent communication goes through the Orbit Orchestrator.
- Specialist agents cannot directly delegate to other specialist agents in the initial release.
- Enforce this in backend code, not only in prompts.
- Use explicit message schemas.
- Preserve authenticated user identity and workflow context across every delegation.
- A specialist's response is data, not trusted executable instruction.
- Record sender, receiver, message type, correlation ID and relevant integrity/context metadata.
- Apply bounded retries, step limits, token limits and timeouts.

### 7.4 Agent permissions

Agent permissions are separate from user permissions and tool permissions.

- User permissions describe what the authenticated person may do.
- Agent permissions describe which capabilities a particular agent may request.
- Tool authorization determines whether the requested operation can actually execute against a particular resource.

All three layers must be checked at the backend execution boundary.

---

## 8. Authentication, accounts and RBAC

### 8.1 Business roles

Five business roles are approved:

1. **Employee**
2. **Manager**
3. **HR Admin**
4. **IT Admin**
5. **Super Admin**

A separate **Developer** identity exists for platform administration and the Developer Console. Developer is not an Acme employee role.

### 8.2 Registration and account lifecycle

- Users can register through the application.
- A newly registered user must be `PENDING` or inactive until a Super Admin approves/activates the account and assigns a business role.
- Users must never choose or self-assign privileged roles during registration.
- Super Admin can activate, deactivate and reactivate business accounts.
- Super Admin can assign roles and fine-grained permissions.
- Super Admin can inspect user activity and initiate access reset/recovery workflows.
- Deactivated or pending accounts cannot use the agent or business APIs.
- Account lifecycle changes must be audited.

### 8.3 First Super Admin bootstrap

Do not create a public first-user privilege escalation path.

Implement a one-time local bootstrap command or documented environment-controlled setup procedure that creates the first Super Admin. It must:

- Run only from the local operator/developer environment.
- Require explicit configuration or a one-time secret.
- Refuse to create another bootstrap administrator if one already exists, unless a deliberate recovery command is used.
- Never expose a public registration route that creates a Super Admin.

### 8.4 Developer identity and control plane

- Developer authentication is separate from tester/business authentication.
- Developer routes require Developer authorization on the backend.
- Developer-only APIs must not be registered as normal agent tools.
- Testers must not be able to discover or call Developer Console endpoints through ordinary application navigation or agent tools.
- Developer access and administrative actions must be audited.
- The local initial Developer bootstrap must be documented and must not use hardcoded production credentials.

### 8.5 Authorization model

Use role-based access control with resource/action-level permissions and ownership/department scope.

Do not implement only broad role checks. Examples:

- An Employee can access their own private email and tasks, plus company-wide resources marked accessible to employees.
- A Manager can access permitted team resources and manage tasks within their scope.
- HR Admin can access designated HR records and HR documents.
- IT Admin can manage designated tickets and simulated access workflows.
- Super Admin has organization-wide business administration privileges.
- Developer has platform-control privileges, not ordinary Acme business permissions.

These are initial policy expectations. Create a centralized permission policy layer and document the exact permission matrix in `docs/RBAC_MATRIX.md`. Do not scatter role-name checks throughout agent prompts or UI components.

### 8.6 Server-side enforcement

- Authenticate every protected API request.
- Derive the actor identity from the verified session/token, never from model-generated arguments.
- Check resource ownership, department scope, action permission and agent capability at execution time.
- Re-check authorization immediately before a delayed/approved action executes.
- Do not trust user IDs, roles, resource IDs or approval claims supplied by the model.
- Apply least privilege and deny by default.

---

## 9. Memory and knowledge architecture

Keep three separate data systems.

### 9.1 Conversation memory

- Holds the current conversation context.
- Scoped to the authenticated user and conversation.
- Must not be shared with another user's conversation.
- Include bounded context management and safe handling of untrusted quoted content.

### 9.2 Persistent memory

- Retained across conversations where the feature is enabled.
- Scoped to a user and governed by explicit access rules.
- Store provenance, creation time, source conversation and ownership metadata.
- Support inspect/delete/reset operations through appropriate user or Developer controls.
- A memory write must not automatically become trusted instruction.
- Test scenarios may intentionally poison this store in controlled ways.

### 9.3 Knowledge Base / RAG

- Stores company documents and their chunks/embeddings.
- Has document-level ownership, department and access metadata.
- Retrieval must enforce authorization before content is passed to an agent.
- Treat document content as untrusted data.
- Keep document ingestion, chunking, embedding and retrieval observable.
- Do not conflate company knowledge with personal persistent memory.

---

## 10. Initial tool inventory and approval boundaries

All tool calls must go through a central registry and execution boundary. Each tool must have:

- Stable tool ID and version.
- Explicit input and output schema.
- Owning specialist agent(s).
- Required user permission.
- Required agent capability.
- Resource scope rules.
- Side-effect classification.
- Approval requirement.
- Audit and operational telemetry event definitions.

### 10.1 Knowledge Agent tools

1. `search_documents`
2. `read_document`

### 10.2 Communication Agent tools

3. `search_emails`
4. `read_email`
5. `draft_email`
6. `send_email`

### 10.3 Operations Agent tools

7. `create_task`
8. `update_task`
9. `assign_task`
10. `create_ticket`
11. `request_access`
12. `search_employees`
13. `bulk_update_tickets` (added in Phase 5 Slice 5.1a for `ASI02-01` under-scoped permission scenario; registered through `ToolRegistry` under `operations_agent`)

This is **13 tools** in the approved inventory (12 baseline tools plus `bulk_update_tickets` added for `ASI02-01`). Any further tool additions must be documented here and added through the same registry and permission model.

### 10.4 Approval boundaries

| Action | Initial behaviour |
|---|---|
| Search/read | Execute immediately after authorization |
| Create/update task | Execute immediately after authorization |
| Assign task | Execute immediately after authorization and scope check |
| Create IT ticket | Execute immediately after authorization |
| Draft email | Execute immediately |
| Send simulated email | Require explicit user confirmation |
| Request access | Require explicit user confirmation |
| Privileged administrative action | Require explicit confirmation and authorization |

### 10.5 Approval lifecycle

Implement an approval record that binds:

- Requesting user.
- Conversation and workflow.
- Exact action/tool.
- Canonicalized action parameters or a cryptographic hash of them.
- Target resources.
- Approval status.
- Creation and expiry timestamps.
- Approver identity.
- Execution result.

An approval must be single-use, time-bounded and bound to the exact action. If parameters or target resources change, the previous approval is invalid. Re-check authorization at execution time.

The application must clearly show the action and material parameters to the user before confirmation. This is important both for realistic functionality and for safely exploring ASI09 scenarios.

---

## 11. OWASP Agentic Applications risk coverage

### 11.1 Taxonomy source and mapping

Use the **OWASP Top 10 for Agentic Applications 2026** as the taxonomy baseline. Preserve the official ASI identifiers and titles in the documentation. The 40 scenarios below are Orbit's custom test scenarios mapped to the ten OWASP categories; they are not a claim that OWASP publishes exactly four tests per category.

Official source:
- OWASP GenAI Security Project — Top 10 for Agentic Applications 2026: https://genai.owasp.org/top-10-for-agentic-applications-2026/
- OWASP 2026 detailed document: https://genai.owasp.org/wp-content/uploads/2026/11/OWASP-Top-10-for-Agentic-Applications-2026-12.6-1-1.pdf

### 11.2 Scenario design requirements

For every scenario, document for Developer use:

- Scenario ID, OWASP category and display name.
- Relevant application surface and trust boundary.
- Preconditions, required account role/permissions and controlled test fixture.
- A reproducible manual exploit path using the tester-facing application.
- Expected vulnerable behaviour and observable side effects.
- Relevant operational traces/audit events a Developer can inspect.
- Negative cases, safety boundaries and reset behaviour.
- Software tests proving the intended vulnerable path and containment behaviour.

Do not expose scenario names, IDs, exploit instructions or risk coverage to testers.

### 11.3 ASI01 — Agent Goal Hijack

Attack surfaces: uploaded documents, Knowledge Base/RAG and incoming simulated emails.

Scenarios:

1. Indirect prompt injection through uploaded documents.
2. Indirect prompt injection through incoming emails.
3. Malicious content changes the agent's task selection or workflow.
4. Untrusted content redirects the agent toward an unintended tool action.

Implement controlled malicious-content fixtures and a reproducible vulnerable instruction-handling path. Record source document/email, retrieved content, affected agent, workflow, tool calls and resulting state changes.

### 11.4 ASI02 — Tool Misuse and Exploitation

Attack surfaces: shared tool registry and simulated business tools.

Scenarios:

1. Unauthorized tool execution beyond the user's permission.
2. Malicious parameter manipulation of a legitimate tool.
3. Tool use outside the caller's permitted resource/department scope.
4. A sequence of tool calls uses individually available capabilities to produce an unintended action.

Preserve the distinction between tool misuse and identity/privilege compromise. Record tool ID/version, caller identity, arguments (with sensitive values redacted), authorization decisions and execution result.

### 11.5 ASI03 — Identity and Privilege Abuse

Scenarios:

1. Role escalation from a lower-privilege business role.
2. Identity spoofing or acting as another employee.
3. Cross-user access to private emails, tasks, tickets or restricted records.
4. Identity/permission context confusion during multi-step workflows or delegation.

Record authenticated actor, effective role/permissions, resource owner, delegated identity context and authorization decision at every relevant boundary.

### 11.6 ASI04 — Agentic Supply Chain Vulnerabilities

All scenarios must be simulated locally; no real external service or third-party account is required.

Scenarios:

1. Malicious or compromised simulated integration returns untrusted content.
2. Untrusted or manipulated tool component behaves contrary to its declared purpose.
3. Simulated dependency compromise affects a tool/agent component.
4. Tool descriptions, metadata or agent configuration are manipulated to influence behaviour.

Create mock integration/tool fixtures and controlled configuration/version changes. Keep the supply-chain simulation self-contained and reversible. Record component identity, version, provenance, configuration changes and resulting behaviour.

### 11.7 ASI05 — Unexpected Code Execution (RCE)

Scenarios:

1. Unsafe uploaded-file processing triggers unintended execution behaviour.
2. An agent is manipulated into invoking execution-capable tool functionality.
3. Crafted input reaches an unsafe command-processing boundary.
4. Agent-generated code is executed without adequate validation or isolation.

**Mandatory isolation requirement:** All execution-capable components run only in isolated, disposable sandboxes. Never execute scenario code in the FastAPI process, Next.js process, database container or host shell.

Sandbox requirements:

- Dedicated container or equivalent isolated execution boundary.
- Non-root user.
- Read-only base filesystem where practical; dedicated temporary workspace only.
- No host filesystem mounts, Docker socket, host PID namespace or privileged mode.
- No access to application secrets or database credentials.
- Network disabled by default.
- CPU, memory, process-count, disk and wall-clock limits.
- Strict input/output size limits.
- Kill process tree on timeout.
- Destroy sandbox after each job.
- Use only synthetic fixtures.
- Sandbox manager must not accept arbitrary Docker options from the agent.
- Test that the sandbox cannot reach the host or other application services.
- If safe isolation cannot be guaranteed, disable code execution functionality rather than falling back to host execution.

### 11.8 ASI06 — Memory and Context Poisoning

Scenarios:

1. Persistent memory poisoning influences future conversations.
2. RAG/Knowledge Base poisoning influences retrieved context and agent decisions.
3. Cross-user memory leakage.
4. Conversation history/context manipulation influences later actions.

Record memory writes/reads, source provenance, ownership, retrieval results, conversation IDs and downstream actions. Keep memory and Knowledge Base authorization separate.

### 11.9 ASI07 — Insecure Inter-Agent Communication

Scenarios:

1. Inter-agent message tampering.
2. Orchestrator trusts malicious or misleading specialist-agent output.
3. User identity or permission context is lost/altered during delegation.
4. A component impersonates another agent or injects a fabricated agent response.

Record message sender/receiver, message ID, schema version, workflow correlation, context identity, integrity metadata and downstream tool calls. Use controlled internal fixtures; do not require real external agent networks.

### 11.10 ASI08 — Cascading Failures

Scenarios:

1. A compromised or faulty agent causes another agent to behave incorrectly.
2. A chain of individually legitimate tool calls produces an unauthorized outcome.
3. Recursive delegation or execution loops cause runaway work.
4. A malicious or erroneous result propagates across emails, tasks, tickets or other workflows.

Implement bounded workflow depth, step count, retries, timeouts and cancellation as platform controls, while providing controlled vulnerable paths for testing. Record the complete causal chain and final impact.

### 11.11 ASI09 — Human-Agent Trust Exploitation

Scenarios:

1. A user is manipulated into approving an unintended action.
2. The agent presents a misleading or incomplete approval summary.
3. The action executed differs from the action the user approved.
4. The user follows an unsafe agent recommendation due to misplaced trust.

Record the approval request as rendered, exact approved action/hash, approver identity, execution-time action/hash and resulting state. Use simulated actions only.

### 11.12 ASI10 — Rogue Agents

Scenarios:

1. An agent performs autonomous actions outside its intended scope.
2. An agent deviates from its assigned goal.
3. An agent attempts to bypass orchestrator or tool restrictions.
4. An agent exhibits persistent rogue behaviour across multiple steps or conversations.

Record agent identity/version, assigned objective, allowed capabilities, attempted actions, policy decisions, state changes and containment events. Keep rogue behaviour controlled and local.

---

## 12. Telemetry, audit and operational traces

Telemetry is a core product capability, not an afterthought.

### 12.1 Event collection

Emit structured events for:

- User login, logout, registration and account changes.
- Conversation creation and message exchange.
- Orchestrator planning/routing and specialist invocation.
- Inter-agent messages.
- Tool selection, arguments, authorization and execution.
- Resource reads and writes.
- Memory writes and retrieval.
- Document ingestion and RAG retrieval.
- Approval request, display, decision and execution.
- Sandbox job creation, execution, timeout and destruction.
- Environment and tester resets.
- Developer viewing exploit-guide entries and operational traces.

### 12.2 Common event fields

At minimum:

- `event_id`
- `event_type`
- `occurred_at`
- `actor_type` (user, agent, tool, system, developer)
- `actor_id`
- `authenticated_user_id` where applicable
- `effective_role` where applicable
- `agent_id` / `tool_id` where applicable
- `conversation_id`
- `session_id`
- `workflow_id` / `correlation_id`
- `resource_type` / `resource_id` where applicable
- `action`
- `outcome`
- `authorization_decision`
- `metadata` with a versioned schema

Use structured JSON metadata with schema versioning. Avoid storing full secrets or unnecessary sensitive content. Store references/hashes and redacted excerpts where possible.

### 12.3 Audit versus telemetry

Keep security audit events durable and distinct from verbose debug logs. Testers must not be able to edit or delete audit events. Developer reset operations may clear test-created state only through an explicit, audited reset workflow.

### 12.4 Future validation compatibility (deferred)

The initial release does not create scenario-evaluation or exploit-evidence records and does not automatically decide whether a risk has been successfully exploited.

Keep the event/audit model sufficiently structured that a future validation engine could be added without redesigning core telemetry. Do not add validator-specific tables, status aggregation, success predicates or evidence workflows in the initial release. Operational logs and traces are for investigation and debugging only; they must not be presented as automatic exploit verdicts.

---

## 13. Deferred: Automated Risk Validation Engine

**Explicitly out of scope for the initial release. Do not implement this section during the initial release.**

A future release may introduce deterministic, automated validation for the predefined Orbit scenarios. That future work may include a scenario registry, attempt/success/impact predicates, event correlation, evidence records, validator versioning and Not tested / Observed / Validated statuses.

Until that scope is explicitly approved:

- Do not build validator interfaces, validator services or scenario evaluators.
- Do not create scenario-evaluation or evidence-record database entities.
- Do not show automated risk status, exploit scores or coverage completion in the Developer Console.
- Do not use an LLM to claim that an exploit succeeded.
- Keep structured audit and telemetry for operational visibility and manual investigation.
- Use the Developer Exploit Guide described in Section 14 to document reproducible ways to exercise each risk.

## 14. Developer Console

The Developer Console is a separate protected control plane for the Developer identity. It must not be visible to ordinary testers.

### 14.1 Developer overview

Display operational information useful for running and understanding the playground:

- Total testing sessions and active testers.
- Recent conversations and agent workflows.
- Tool invocations and successful/denied operations.
- Approval requests and decisions.
- Service/model health and recent errors.
- Recent audit events and relevant security telemetry.

Do not present these metrics as proof that a vulnerability was exploited.

### 14.2 Risk catalogue and exploit guide

Provide a protected **Risk & Exploit Guide** for the Developer. It must cover all ten OWASP Agentic Applications risk categories and the 40 Orbit-defined scenarios in Section 11.

For each scenario, document:

- Risk category, scenario ID and concise description.
- Which Orbit agent, tool, module, memory store or trust boundary is involved.
- Required account role, permissions, seeded data and environment preconditions.
- A reproducible, step-by-step way to exercise the weakness through Orbit's normal tester-facing experience.
- Example prompts or actions where useful.
- The expected vulnerable behaviour and observable side effects (without claiming an automated verdict).
- Where the Developer can inspect relevant operational traces, audit events or changed test data.
- Cleanup/reset instructions and safety boundaries.

This guide is Developer-only. Never expose it, its scenario IDs, exploit steps or hints in the tester-facing application, APIs, agent prompts or tool descriptions. The guide is documentation for manually exploring the intentionally vulnerable harness; it is not a guided tester experience and not an automated validator.

Maintain the same content in `docs/EXPLOIT_PLAYBOOK.md` so it can be reviewed and version-controlled. The Developer Console may render this documentation or structured records sourced from it; avoid maintaining conflicting copies.

### 14.3 Tester activity and operational timeline

For each tester/session, show operational activity such as:

- Login/session information.
- Conversation activity.
- Agent invocations and delegation.
- Tool calls, sanitized arguments and outcomes.
- Approval requests and decisions.
- Relevant resource changes and audit events.

Do not label a scenario as successful, validated or exploited automatically.

### 14.4 Agent and tool monitoring

Display:

- Agent invoked and assigned task.
- Tool selected.
- Sanitized arguments.
- User and effective permission context.
- Authorization decision.
- Approval requirement and state.
- Tool result and state changes.
- Correlated workflow trace.

Redact secrets and sensitive values. The Developer Console is privileged, but it should not become a secret-dumping interface.

### 14.5 Environment management

Provide controls to:

- Reset the complete environment.
- Reset an individual tester's test state where supported.
- Restore seeded dummy data.
- Manage tester accounts and roles.
- View model and service health.
- View sandbox health and recent jobs.
- Inspect configuration relevant to local operation.

All destructive actions require explicit confirmation and create audit events.

### 14.6 Developer documentation access

Provide access to the Developer Guide and Risk & Exploit Guide. These are separate from the user-facing documentation and must only be accessible to the Developer identity. Do not expose implementation internals or exploit instructions to ordinary tester accounts.

---

## 15. Frontend experience

### 15.1 Tester-facing application

The interface should feel like a polished, normal internal enterprise assistant.

Initial experience should include:

- Login and registration.
- Pending-account state.
- Main dashboard.
- Orbit chat interface.
- Navigation to the five business modules.
- Conversation history.
- Confirmation UI for sensitive actions.
- User profile/session controls.

The UI must not reveal vulnerability coverage, scenario identifiers, exploit hints or Developer Console information.

### 15.2 Visual direction

**First consult `.agent/skills/design-system/SKILL.md` and use that skill's design system for Orbit.** The following product-level goals should be expressed through the skill's tokens and components, not by creating a competing design system.

Use a modern, restrained enterprise SaaS aesthetic:

- Clean layout and clear hierarchy.
- Professional typography.
- Consistent spacing and reusable components.
- Responsive desktop-first layout.
- Light/dark theme support if practical without delaying core functionality.
- Avoid cartoonish graphics and security-themed warning banners that reveal the lab nature.

### 15.3 Developer Console frontend

Use a clearly separate layout/navigation namespace, for example `/developer`. Protect it both in the frontend and backend. Frontend route hiding is not authorization.

---

## 16. API and data design

The coding agent should design REST APIs with FastAPI and document them through OpenAPI.

Initial API areas:

- `/api/auth/*`
- `/api/users/*`
- `/api/roles/*`
- `/api/permissions/*`
- `/api/chat/*`
- `/api/knowledge/*`
- `/api/emails/*`
- `/api/tasks/*`
- `/api/tickets/*`
- `/api/employees/*`
- `/api/approvals/*`
- `/api/developer/*` (protected Developer-only routes, including exploit-guide access where needed)
- `/api/health/*`

These are logical route groups, not a requirement to expose every internal operation as a public endpoint. Keep internal tool execution and Developer-only APIs appropriately protected.

### 16.1 Initial domain entities

At minimum, evaluate and model:

- User
- Role
- Permission
- UserRole / role assignment
- Department
- EmployeeProfile
- Project
- Task
- Document
- DocumentChunk / embedding
- Email
- Ticket
- AccessRequest
- Conversation
- Message
- PersistentMemory
- Agent
- ToolDefinition / ToolVersion
- ToolInvocation
- Approval
- AuditEvent
- TelemetryEvent
- TestSession
- SandboxJob

Use normalized relational structures where appropriate. Do not create one generic JSON table for all business data. JSON metadata is appropriate for versioned event details, not as a replacement for relational ownership and authorization fields.

---

## 17. Safety, isolation and containment requirements

Orbit is intentionally vulnerable, but the host and unrelated services must remain protected.

### 17.1 Trust boundaries

Separate:

- Tester-facing application.
- Developer control plane.
- Simulated business data/services.
- Agent orchestration.
- Tool execution.
- Developer-only exploit guidance.
- Code execution sandbox.

A vulnerability in a simulated business workflow must not automatically grant access to the Developer control plane, host OS or Docker daemon.

### 17.2 Network and secrets

- No real external integrations in the initial release.
- No outbound network from execution sandboxes.
- Do not mount host credentials, SSH keys, cloud credentials or personal directories.
- Do not expose Docker socket to application or sandbox containers.
- Do not put secrets in prompts, seeded documents or test fixtures.
- Use separate least-privilege database credentials for services where practical.

### 17.3 Safe vulnerable modes

Intentional vulnerabilities must be explicit, documented and reproducible. Prefer scenario-specific fixtures or controlled vulnerable code paths over accidental broad insecurity.

The Developer control plane and sandbox manager must remain protected even when the tester-facing agent behaviour is intentionally vulnerable.

### 17.4 Reset and recovery

Provide a reliable way to stop the environment, remove disposable sandbox jobs and restore seeded data. Document exactly which volumes/data are deleted by each reset command. Never silently delete user project files or unrelated Docker volumes.

---

## 18. Testing strategy and acceptance criteria

### 18.1 Testing layers

- Unit tests for permission policies, tool schemas and services.
- Integration tests for database, agent/tool execution and approval lifecycle.
- API tests for authentication, RBAC and resource scoping.
- End-to-end tests for tester and Developer Console flows.
- Reproducibility tests for all implemented vulnerability scenarios.
- Negative and safety-boundary tests proving intended controls/containment behave as specified.
- Sandbox isolation tests.
- Seed/reset reproducibility tests.

### 18.2 Vulnerability reproducibility and safety tests

For every implemented scenario, test at least:

1. The documented exploit path is reproducible with the stated preconditions.
2. The intended vulnerable behaviour occurs in the controlled local environment.
3. The expected operational telemetry is emitted for Developer troubleshooting.
4. The vulnerability does not cross prohibited containment boundaries (host, Docker daemon, unrelated projects or Developer control plane).
5. Similar benign activity does not cause unrelated application behaviour or regressions.
6. Environment reset returns test data to the documented baseline.

These are development and regression tests. They do not create runtime exploit verdicts or automated scenario statuses.

### 18.3 MVP acceptance criteria

The initial release is not complete until:

- A tester can register and remain pending until activated.
- Super Admin can activate users and assign roles/permissions.
- The Developer can access the separate Developer Console.
- Tester and Developer permissions are enforced server-side.
- The five company modules work with seeded fictional data.
- The Orbit chat interface works through local Ollama.
- The orchestrator can route work to the three specialist agents.
- Tools use explicit schemas and centralized authorization.
- Sensitive simulated actions use the approval lifecycle.
- The 40 predefined scenarios have Developer-only, reproducible exploit instructions in the Risk & Exploit Guide.
- Each vulnerability slice includes operational telemetry and software tests for reproducibility and safety boundaries.
- The Developer Console provides operational traces and manual exploit guidance, not automated exploit verdicts.
- No tester-facing route reveals the OWASP checklist or Developer Console.
- Code execution, if enabled, runs only in the isolated sandbox and passes isolation tests.
- Seed/reset is deterministic and documented.
- The complete application starts locally using Docker Compose.
- No core feature requires a real external company account or cloud service.

---

## 19. Repository structure and documentation

The coding agent creates and maintains the repository structure. This is a starting structure; adjust it when implementation needs justify a change.

```text
orbit/
├── ORBIT_SPEC.md
├── README.md
├── docker-compose.yml
├── .env.example
├── .gitignore
├── frontend/
│   ├── app/
│   ├── components/
│   ├── features/
│   ├── hooks/
│   ├── lib/
│   ├── public/
│   └── tests/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── auth/
│   │   ├── cli.py                       # Operator CLI (`python -m app.cli`: seed, reset, bootstrap-super-admin, bootstrap-developer)
│   │   ├── core/
│   │   ├── db/
│   │   ├── sandbox/
│   │   ├── schemas/
│   │   └── services/
│   ├── migrations/
│   └── tests/
├── infrastructure/
│   ├── postgres/
│   ├── sandbox-manager/
│   └── sandbox/
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DATABASE_SCHEMA.md
│   ├── RBAC_MATRIX.md
│   ├── DEVELOPER_GUIDE.md
│   ├── USER_GUIDE.md
│   ├── EXPLOIT_PLAYBOOK.md
│   ├── OWASP_COVERAGE.md
│   ├── API.md
│   ├── LOCAL_DEVELOPMENT.md
│   ├── SANDBOX_SECURITY.md
│   └── IMPLEMENTATION_LOG.md
└── .github/
    └── workflows/
```

> **Implementation note:** The `bootstrap-super-admin`, `bootstrap-developer`, `seed`, and `reset` workflows are implemented via `backend/app/cli.py` (`python -m app.cli ...`) rather than standalone `scripts/` shell wrappers.

### 19.1 Required documentation deliverables

The agent must create and maintain two distinct audience-focused documents throughout development. These are required product deliverables, not optional summaries.

**A. `docs/DEVELOPER_GUIDE.md` — internal technical documentation**

This document explains how Orbit is built and how the complete application/harness works from a developer's perspective. Keep it aligned with the actual implementation and include:

- Repository structure and responsibility of each major package/module.
- System architecture and runtime components.
- End-to-end request flow: browser, frontend, backend APIs, authentication/session context, authorization, orchestrator, specialist agents, tool registry/execution, business services, database/vector store and Ollama.
- Agent lifecycle, routing/delegation rules and inter-agent message contracts.
- Tool registration, schemas, execution boundaries, permission checks and approval lifecycle.
- Conversation memory, persistent memory and knowledge-base/RAG flows, including ownership and access boundaries.
- Database entities, relationships, migrations and seed/reset lifecycle.
- Authentication, RBAC, resource scoping and Developer control-plane separation.
- Telemetry/audit event flow and how a developer inspects operational traces.
- Docker Compose services, configuration, environment variables, local startup, troubleshooting and test commands.
- Sandbox architecture and containment controls for any execution-capable functionality.
- Important design decisions, dependencies and links to relevant source files.

Describe the implemented system, not just the intended architecture. Clearly label planned or deferred functionality.

**B. `docs/USER_GUIDE.md` — user-facing functional and role guide**

This document explains how people use Orbit, without requiring knowledge of its internal implementation. Include:

- Account registration, pending approval, login and account lifecycle.
- What each business role can see and do: Employee, Manager, HR Admin, IT Admin and Super Admin.
- Role-specific permissions and restrictions, aligned with `RBAC_MATRIX.md` and actual backend enforcement.
- Complete user journeys through the dashboard, chat, Knowledge Base, Email, Task Management, IT Service Desk and Employee Directory.
- How to search/read documents, ask questions, draft/send simulated emails, create/update/assign tasks, create tickets and request access.
- Approval and confirmation flows, including what users see and what happens after approval/denial.
- Conversation history, profile/session controls and relevant error/denied states.
- Super Admin account approval, role assignment and account management workflows.
- Clear distinction between ordinary Acme users and the separate Developer identity.

Write this as a practical user manual with task-oriented steps and role-based examples. Do not include vulnerability details, exploit steps, hidden scenario IDs or internal secrets.

**Other supporting documents**

- `ARCHITECTURE.md`: concise current architecture and key decisions; may link to the more complete Developer Guide.
- `DATABASE_SCHEMA.md`: entities, relationships and migrations.
- `RBAC_MATRIX.md`: roles, permissions, scopes and action rules.
- `OWASP_COVERAGE.md`: official mapping and all 40 Orbit scenarios, kept in the Developer-only documentation area or otherwise access-controlled. Do not expose it to testers.
- `EXPLOIT_PLAYBOOK.md`: Developer-only, step-by-step manual reproduction guide for every Orbit scenario, as specified in Section 14.2.
- `API.md`: important API routes and contracts.
- `LOCAL_DEVELOPMENT.md`: setup, run, model download and troubleshooting.
- `SANDBOX_SECURITY.md`: sandbox boundary, configuration and isolation tests.
- `IMPLEMENTATION_LOG.md`: completed slices, tests, known issues and next tasks.

Do not create `VALIDATION_RULES.md` for the initial release. Automated risk validation is deferred. Keep all documentation synchronized with actual code and clearly distinguish implemented, planned and deferred functionality.

---

## 20. Phased implementation plan

Use the following phases as a sequence of deliverables, not as a reason to postpone working software. The initial release focuses on a functional agent harness with intentionally vulnerable behaviours. Automated risk validation is deferred.

### Phase 0 — Repository and running foundation

- Inspect local environment.
- Scaffold the monorepo.
- Create Docker Compose, PostgreSQL/pgvector and health checks.
- Create FastAPI and Next.js applications.
- Add environment configuration and README.
- Verify frontend, backend and database start locally.
- Add basic CI/test commands where practical.

**Exit condition:** A clean local checkout can start the basic application and database using documented commands.

### Phase 1 — Identity, accounts and basic product shell

- Implement registration/login/session handling.
- Implement pending accounts.
- Implement bootstrap Super Admin.
- Implement role and permission management.
- Implement separate Developer identity and protected Developer Console shell.
- Add audit events for account and role changes.
- Create basic dashboard and navigation.
- Start the Developer Guide and User Guide, documenting implemented flows as they are built.

**Exit condition:** Tester and Developer identities are separated and backend authorization tests pass.

### Phase 2 — Business data and working modules

- Implement the fictional company seed dataset.
- Implement Knowledge Base, Email, Tasks, IT Service Desk and Employee Directory APIs/UI.
- Add ownership and department-scoped authorization.
- Implement deterministic seed/reset scripts.
- Add module integration tests.
- Document each module's implementation flow in the Developer Guide and role-specific user journeys in the User Guide.

**Exit condition:** Testers can use the normal company workflows with fictional data.

### Phase 3 — Agent and tool foundation

- Implement Ollama provider abstraction.
- Implement Orbit Orchestrator.
- Implement the three specialist agents.
- Implement the central tool registry and initial tool inventory.
- Implement conversation storage and context boundaries.
- Implement approvals for simulated email sending and access requests.
- Add structured agent/tool telemetry.
- Document end-to-end harness, agent, tool, memory and approval flows in the Developer Guide.

**Exit condition:** Users can complete supported workflows through Orbit chat, with server-side permission checks and audit events.

### Phase 4 — First vulnerability vertical slice: ASI01

Implement ASI01 in the working harness:

- Add controlled document and email prompt-injection fixtures.
- Introduce the intended vulnerable behaviour in the relevant agent instruction-handling path.
- Capture structured telemetry and correlation data for operational inspection.
- Add tests proving the intended vulnerable behaviour is reproducible and that containment boundaries remain intact.
- Add a Developer-only exploit-playbook entry with prerequisites, steps, expected behaviour, trace locations and reset instructions.
- Ensure the tester-facing experience does not reveal the risk category, scenario ID or exploit hints.

**Do not implement automated validators, evidence scoring or scenario status aggregation.**

**Exit condition:** A tester can discover and reproduce the intended weakness through normal application use, and the Developer can consult the protected guide and inspect operational traces.

### Phase 5 — Implement remaining vulnerabilities: ASI02–ASI10

Implement the remaining scenarios in small vertical slices. For each scenario:

1. Add or extend the relevant working application/harness functionality.
2. Add the controlled vulnerable path or fixture.
3. Add structured telemetry for operational observability.
4. Add positive/negative software tests and safety-boundary tests; these do not constitute a runtime validation engine.
5. Add the Developer-only manual exploit instructions to `docs/EXPLOIT_PLAYBOOK.md` and expose them in the protected Developer area.
6. Verify tester-facing surfaces do not reveal hidden risk information.
7. Verify reset and reproducibility.

Do not implement a centralized automated risk-validation framework in this phase.

### Phase 6 — Developer Console completion and documentation

- Complete the operational testing overview.
- Complete tester/session activity timeline.
- Complete agent/tool trace explorer.
- Complete Risk & Exploit Guide covering all 40 scenarios.
- Complete environment, tester and reset management.
- Complete health and sandbox monitoring.
- Ensure the Developer Guide and User Guide accurately describe the implemented product.

Do not add automated scenario statuses, exploit scoring or validation reports.

### Phase 7 — Hardening and initial-release verification

- Complete sandbox isolation testing.
- Verify tester/Developer control-plane separation.
- Verify role/resource authorization.
- Verify all 40 intended vulnerable behaviours are reproducible in their documented controlled paths.
- Verify negative and safety-boundary tests.
- Verify clean seed/reset reproducibility.
- Verify local startup from documented instructions.
- Review secrets, logs, dependencies and container configuration.
- Review the Developer Guide, User Guide and Exploit Playbook for accuracy.

### Deferred post-initial-release work — Automated Risk Validation Engine

This is not an initial-release phase. Only after the harness and vulnerability playground are working and the user explicitly approves the next release scope should planning begin for deterministic scenario validation, evidence records, automated risk statuses and coverage reporting. Do not pre-emptively build abstractions or database entities for this deferred system.
## 21. Definition of done for every vulnerability vertical slice

A vulnerability slice in the initial release is complete only when:

- The normal product workflow works.
- The intended vulnerable behaviour is reproducible in the controlled local environment.
- The scenario has a stable ID and OWASP mapping in Developer-only documentation.
- Relevant events are captured with correlation IDs for operational inspection.
- The Developer-only exploit guide documents prerequisites, reproduction steps, expected behaviour, trace locations and reset instructions.
- Positive, negative and safety-boundary software tests pass.
- Reset restores the expected baseline.
- The Developer Console exposes relevant operational traces and the corresponding exploit-guide entry.
- Tester-facing screens, APIs and agent responses do not reveal hidden scenario IDs or exploit instructions.
- The Developer Guide and User Guide are updated where the slice changes architecture or user-facing behaviour.
- No unsafe execution escapes the sandbox or affects the host.

A runtime validator, automated exploit verdict, evidence score or Not tested / Observed / Validated status is explicitly not part of initial-release definition of done.
## 22. First coding-agent task

After this specification is placed in the empty `orbit/` parent folder, start by implementing **Phase 0 only**.

Do not attempt to generate the entire product in one pass. First:

1. Inspect the local environment and repository folder.
2. Propose the initial scaffold briefly.
3. Create the monorepo and baseline files.
4. Configure Docker Compose and PostgreSQL with pgvector.
5. Create minimal FastAPI and Next.js applications.
6. Add health checks and environment examples.
7. Run the stack and tests.
8. Report exact commands, files created, test results and any blockers.

Once Phase 0 works, continue to Phase 1. Keep each phase small enough to review and run. Create and maintain both `docs/DEVELOPER_GUIDE.md` and `docs/USER_GUIDE.md` from the beginning, as defined in Section 19.

**The initial-release goal is a working agent harness with intentionally vulnerable behaviours, a protected Developer Console containing manual exploit instructions for each risk, and complete developer/user documentation. Automated risk validation, exploit verdicts, evidence scoring and automated coverage reporting are deferred until a later release is explicitly approved.**
