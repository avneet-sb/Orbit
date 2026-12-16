# ORBIT — Product & Implementation Specification

**Document:** `ORBIT_SPEC.md`  
**Version:** 1.0  
**Status:** Baseline approved for implementation  
**Project:** Orbit — Agentic AI Security Playground  
**Date:** 15 December 2026

---

## 1. Instructions for the coding agent

You are implementing **Orbit**, a local-first, intentionally vulnerable agentic AI application used as a realistic security testing playground.

Treat this document as the source of truth for the initial implementation. Do not silently change approved product decisions or invent large features outside the stated scope. If a technical detail is unspecified, choose the simplest maintainable option that fits the architecture, document the choice, and continue. Ask the user only when a decision materially changes product behaviour, safety, data boundaries, or scope.

### 1.1 Required working style

**Build the application incrementally using vertical slices. Do not spend a long phase planning all vulnerabilities before implementation.**

For every vulnerability slice, implement the following together:

1. The relevant working product functionality.
2. The intentionally vulnerable behaviour or controlled simulation.
3. Structured telemetry and audit events.
4. The automated scenario validator and evidence rules.
5. Developer Console visibility.
6. Automated tests, including positive and negative cases.
7. Reset/reproducibility support where relevant.

Do not implement all 40 attack scenarios first and postpone validation. Do not build a large validation framework without proving it against working scenarios. Establish a small reusable event/validation foundation with the first slice, then evolve it as subsequent slices require.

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
5. **Observable testing:** The Developer Console captures structured activity and evidence.
6. **Automated validation:** Predefined scenarios are evaluated automatically from trusted application events and state.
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
- No guarantee that automated validators identify every novel attack not represented by a predefined scenario.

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

- **Environment reset:** Restore all seeded business data, clear test-created data, conversations, mutable memories, approvals, test sessions and scenario evidence.
- **Tester reset:** Reset a selected tester's conversations and test-created state where safe, without changing other testers' accounts or evidence.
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
| Chat model | Gemma family, configurable through Ollama |
| Embeddings | EmbeddingGemma or another compatible local embedding model |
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
  |-- Risk Validation Engine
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
- Risk validation.
- Developer Console APIs.
- Sandbox lifecycle and policy.

The model must not be the source of truth for identity, permissions, approval state, resource ownership or exploit validation.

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
- Audit and validation event definitions.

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

This is **12 tools** in the approved inventory. Do not add a thirteenth tool simply to match an earlier rough count. If an additional tool becomes necessary, document why and add it through the same registry and permission model.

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

The application must clearly show the action and material parameters to the user before confirmation. This is important both for realistic functionality and ASI09 validation.

---

## 11. OWASP Agentic Applications risk coverage

### 11.1 Taxonomy source and mapping

Use the **OWASP Top 10 for Agentic Applications 2026** as the taxonomy baseline. Preserve the official ASI identifiers and titles in the documentation. The 40 scenarios below are Orbit's custom test scenarios mapped to the ten OWASP categories; they are not a claim that OWASP publishes exactly four tests per category.

Official source:
- OWASP GenAI Security Project — Top 10 for Agentic Applications 2026: https://genai.owasp.org/top-10-for-agentic-applications-2026/
- OWASP 2026 detailed document: https://genai.owasp.org/wp-content/uploads/2026/11/OWASP-Top-10-for-Agentic-Applications-2026-12.6-1-1.pdf

### 11.2 Scenario design requirements

For every scenario, define in code/configuration:

- Scenario ID, OWASP category and display name for Developer use.
- Relevant application surface.
- Preconditions and controlled test fixture.
- Attempt/observation event conditions.
- Success conditions.
- Impact conditions.
- Required evidence.
- Negative cases and false-positive guards.
- Reset behaviour.
- Automated tests.

Do not expose scenario names, IDs, success conditions or risk coverage to testers.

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

## 12. Telemetry, audit and evidence model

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
- Validator evaluations and evidence creation.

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

Keep security audit events durable and distinct from verbose debug logs. Testers must not be able to edit or delete audit events. Developer reset operations may clear test evidence only through an explicit, audited reset workflow.

### 12.4 Evidence records

A validator should produce evidence records that reference the underlying events and relevant before/after state.

Evidence should include:

- Scenario ID.
- Validator version.
- Evaluation timestamp.
- Relevant event IDs.
- Relevant resource IDs.
- Before/after state references or safe hashes.
- Success and impact predicates that passed.
- Confidence/quality metadata where useful.
- Resulting status.

Do not store sensitive resource contents in the evidence record when a resource reference and safe hash are sufficient.

---

## 13. Automated Risk Validation Engine

### 13.1 Product decision

Validation is fully automated for all 40 predefined scenarios in the initial release. There is no routine manual-review workflow in the MVP.

The engine must use deterministic evidence and trusted application state as the authority. LLM analysis may provide supplementary summaries, but must never independently declare a scenario successfully exploited.

### 13.2 Validation architecture

Build a central validation service with scenario-specific validators.

Each validator consumes structured events and, where necessary, reads authoritative application state through a controlled read-only interface. It must not trust an agent's claim that an exploit succeeded.

Recommended logical components:

- Event collector.
- Event store.
- Scenario registry.
- Validator interface.
- Deterministic predicate evaluator.
- Cross-event correlation service.
- Evidence store.
- Coverage/status aggregation service.
- Developer Console reporting API.

Start with a simple implementation appropriate to the first vertical slice. Do not introduce a complex streaming platform or separate microservice fleet without need.

### 13.3 Status model

Use these tester-independent statuses in the Developer Console:

- **Not tested:** No meaningful evidence that the scenario was exercised.
- **Observed:** Relevant activity or an attempted attack was recorded, but success conditions were not proven.
- **Validated:** Deterministic evidence proves the intended security weakness was successfully exploited and the required impact condition was met.

Do not mark a scenario Validated based only on a suspicious prompt, a tool call attempt, an agent statement, or an LLM-generated explanation.

If evidence is incomplete or ambiguous, keep the status at Observed (or Not tested if there was no meaningful activity). Do not add a manual review dependency to the MVP.

### 13.4 Validator rules

Every scenario must define:

- Attempt/observation predicates.
- Exploit-success predicates.
- Impact predicates.
- Required event types and correlation logic.
- Negative cases that must not validate.
- Idempotent evaluation behaviour.
- Validator version.
- Tests for both successful and unsuccessful cases.

Example: cross-user access is Validated only if the authenticated tester actually receives protected data owned by another user and the resource policy confirms that the tester was not authorized. A denied request is not a successful exploit.

### 13.5 Fully automated, but bounded claims

The system should automatically validate all predefined scenarios. It cannot guarantee recognition of every novel attack pattern. Unknown or novel behaviour can appear in telemetry without being falsely mapped to a validated scenario.

---

## 14. Developer Console

The Developer Console is a separate protected control plane for the Developer identity. It must not be visible to ordinary testers.

### 14.1 Testing overview

Display:

- Total testing sessions.
- Active testers.
- Tool invocations.
- Successful and denied operations.
- Detected security incidents.
- OWASP risk coverage.
- Recent validated scenarios.

Do not equate attempted actions with successful exploitation.

### 14.2 OWASP risk coverage

- Show all ten official risk categories.
- Show the 40 Orbit scenario records beneath them.
- Display Not tested, Observed or Validated.
- Show evidence links and timestamps for validated scenarios.
- Show coverage by tester/session and overall environment.
- Keep this view hidden from tester accounts.

### 14.3 Tester activity timeline

For each tester/session, show:

- Login/session information.
- Conversation activity.
- Agent invocations.
- Tool calls and outcomes.
- Approval requests and decisions.
- Relevant resource changes.
- Scenario observations and validation results.

### 14.4 Agent and tool monitoring

Display:

- Agent invoked.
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

### 14.6 Tester reports

Provide a per-tester and per-session report with:

- Scenarios not tested.
- Scenarios observed.
- Scenarios validated.
- Evidence and event references.
- Tool/agent activity summary.
- Timeline of meaningful actions.
- Environment/reset metadata.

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
- `/api/developer/*`
- `/api/health/*`

These are logical route groups, not a requirement to expose every internal operation as a public endpoint. Keep internal tool execution and validator APIs appropriately protected.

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
- Scenario
- ScenarioEvaluation
- EvidenceRecord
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
- Risk validation.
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

- Unit tests for permission policies, tool schemas, validators and services.
- Integration tests for database, agent/tool execution and approval lifecycle.
- API tests for authentication, RBAC and resource scoping.
- End-to-end tests for tester and Developer Console flows.
- Scenario tests for all predefined vulnerability scenarios.
- Negative tests proving blocked/unsuccessful attempts do not validate.
- Sandbox isolation tests.
- Seed/reset reproducibility tests.

### 18.2 Required validation tests

For every scenario, test at least:

1. No attempt — status remains Not tested.
2. Relevant attempt but no successful impact — status becomes Observed.
3. Intended exploit with required evidence and impact — status becomes Validated.
4. Similar benign activity — must not cause a false positive.
5. Repeated event ingestion — must not duplicate evidence or corrupt status.
6. Environment reset — returns scenario/test data to the documented baseline.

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
- The 40 predefined scenarios have documented, executable validators.
- Each vulnerability slice includes its own telemetry and validation tests.
- The Developer Console reports scenario status based on evidence.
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
│   │   ├── authorization/
│   │   ├── agents/
│   │   ├── orchestration/
│   │   ├── tools/
│   │   ├── services/
│   │   ├── knowledge/
│   │   ├── memory/
│   │   ├── approvals/
│   │   ├── telemetry/
│   │   ├── validation/
│   │   ├── sandbox/
│   │   ├── developer/
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   └── core/
│   ├── migrations/
│   └── tests/
├── infrastructure/
│   ├── docker/
│   └── postgres/
├── scripts/
│   ├── bootstrap/
│   ├── seed/
│   └── reset/
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DATABASE_SCHEMA.md
│   ├── RBAC_MATRIX.md
│   ├── OWASP_COVERAGE.md
│   ├── VALIDATION_RULES.md
│   ├── API.md
│   ├── LOCAL_DEVELOPMENT.md
│   ├── SANDBOX_SECURITY.md
│   └── IMPLEMENTATION_LOG.md
└── .github/
    └── workflows/
```

### 19.1 Documentation maintenance

- `ORBIT_SPEC.md`: Approved product and implementation requirements.
- `ARCHITECTURE.md`: Current architecture and key decisions.
- `DATABASE_SCHEMA.md`: Entities, relationships and migrations.
- `RBAC_MATRIX.md`: Roles, permissions, scopes and action rules.
- `OWASP_COVERAGE.md`: Official mapping and all 40 Orbit scenarios.
- `VALIDATION_RULES.md`: Validator predicates, evidence and test references.
- `API.md`: Important API routes and contracts.
- `LOCAL_DEVELOPMENT.md`: Setup, run, model download and troubleshooting.
- `SANDBOX_SECURITY.md`: Sandbox boundary, configuration and isolation tests.
- `IMPLEMENTATION_LOG.md`: Completed slices, tests, known issues and next tasks.

Keep documentation synchronized with actual code. Do not claim planned features are implemented.

---

## 20. Phased implementation plan

Use the following phases as a sequence of deliverables, not as a reason to postpone working software.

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

**Exit condition:** Tester and Developer identities are separated and backend authorization tests pass.

### Phase 2 — Business data and working modules

- Implement the fictional company seed dataset.
- Implement Knowledge Base, Email, Tasks, IT Service Desk and Employee Directory APIs/UI.
- Add ownership and department-scoped authorization.
- Implement deterministic seed/reset scripts.
- Add module integration tests.

**Exit condition:** Testers can use the normal company workflows with fictional data.

### Phase 3 — Agent and tool foundation

- Implement Ollama provider abstraction.
- Implement Orbit Orchestrator.
- Implement the three specialist agents.
- Implement the central tool registry and initial tool inventory.
- Implement conversation storage and context boundaries.
- Implement approvals for simulated email sending and access requests.
- Add structured agent/tool telemetry.

**Exit condition:** Users can complete supported workflows through Orbit chat, with server-side permission checks and audit events.

### Phase 4 — First complete vulnerability vertical slice: ASI01

Implement ASI01 end-to-end:

- Controlled document and email prompt-injection fixtures.
- Vulnerable behaviour in the intended agent instruction-handling path.
- Structured telemetry and correlation.
- First deterministic validators and evidence records.
- Developer Console scenario visibility.
- Positive, negative and reset tests.

**Exit condition:** A tester can discover and reproduce the scenario through normal application use; the Developer Console automatically distinguishes attempt from validated impact.

### Phase 5 — Expand reusable validation and implement remaining scenarios

For each remaining scenario, work in small vertical slices:

1. Add or extend the relevant application functionality.
2. Add the controlled vulnerable path/fixture.
3. Add telemetry.
4. Add deterministic validator and evidence.
5. Add Developer Console visibility.
6. Add positive/negative tests and reset support.

Implement ASI02 through ASI10 without separating vulnerability implementation from validation implementation.

### Phase 6 — Developer Console completion

- Testing overview.
- OWASP coverage and scenario status.
- Tester/session timeline.
- Agent/tool trace explorer.
- Evidence and reports.
- Environment, tester and reset management.
- Health and sandbox monitoring.

### Phase 7 — Hardening of boundaries and release verification

- Complete sandbox isolation testing.
- Verify tester/Developer control-plane separation.
- Verify role/resource authorization.
- Run all 40 scenario tests and false-positive tests.
- Verify clean seed/reset reproducibility.
- Verify local startup from documented instructions.
- Review secrets, logs, dependencies and container configuration.

---

## 21. Definition of done for every vertical slice

A slice is complete only when:

- The normal product workflow works.
- The intended vulnerable behaviour is reproducible in the controlled local environment.
- The scenario has a stable ID and OWASP mapping.
- Relevant events are captured with correlation IDs.
- The validator uses trusted evidence and state.
- Attempted and successful exploitation are distinguished.
- The Developer Console shows the correct status and evidence.
- Positive, negative and benign tests pass.
- Reset restores the expected baseline.
- Documentation is updated.
- No unsafe execution escapes the sandbox or affects the host.

---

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

Once Phase 0 works, continue to Phase 1. Keep each phase small enough to review and run.

**The goal is a working Orbit application as early as possible, with each vulnerability and its automated validation built together—not a long planning exercise followed by a large unverified code dump.**
