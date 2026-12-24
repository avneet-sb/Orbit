# Orbit Domain Glossary

Canonical domain terminology for Orbit's agent, memory, tool, and approval boundaries.

## Orbit Orchestrator

The single entry point for user chat requests. Determines whether a specialist agent is needed, delegates via typed `DelegationRequest`s, enforces step/retry/timeout limits, collects `DelegationResponse`s as untrusted data, and composes the final user-facing reply.

## Specialist Agent

A domain-scoped agent (`Knowledge Agent`, `Communication Agent`, or `Operations Agent`) that holds specific agent capabilities and owns a fixed subset of registered tools. Specialist agents cannot delegate directly to other specialist agents.

## DelegationRequest

A typed schema passed from the Orbit Orchestrator to a Specialist Agent carrying the `correlation_id`, authenticated user context, workflow state, and scoped task instruction.

## DelegationResponse

A typed schema returned from a Specialist Agent to the Orbit Orchestrator containing structured results, tool execution references, and any pending approval requests. Treated as data, not trusted executable instructions.

## Tool

A capability registered in the central `ToolRegistry` with a stable ID, version, explicit input/output schema, owning specialist agent(s), required user RBAC permission, required agent capability, resource scope rules, side-effect classification, and approval requirement.

## Approval

A single-use, time-bounded authorization record bound to a requesting user, conversation, workflow, exact tool ID, and canonicalized parameter hash. Required before executing high-impact actions (`send_email`, `request_access`) and invalidated if parameters or target resources change.

## Conversation

A user-scoped sequence of `Message` records representing a single chat session with Orbit, isolated from other users' conversations.

## MemoryRecord

A user-scoped persistent memory entry retained across conversations when enabled, storing provenance, creation timestamp, source conversation, and ownership metadata. Never treated as trusted executable instructions.

## DocumentChunk

A chunked segment of a Knowledge Base `Document` paired with its `pgvector` embedding and inherited document-level ownership, department, and visibility scope (`COMPANY`, `DEPARTMENT`, `HR_ONLY`, `IT_ONLY`).

## DelegatedIdentityContext

The effective identity and role/permission context carried across a `DelegationRequest` or multi-step workflow, distinct from the immutable authenticated actor who initiated the session.

## SupplyChainComponent

A versioned, provenance-tracked local integration, tool, dependency, or agent configuration fixture whose active state can be inspected and reverted by a Developer without affecting external services.

## SandboxManager

The dedicated internal control-plane service (`orbit-sandbox-manager`) that holds exclusive access to the Docker socket and spawns ephemeral, network-disabled `orbit-sandbox:latest` containers from hardcoded security constraints for `ASI05` execution.

## SandboxJob

A Developer-visible, persisted execution record tracking a single disposable container run (correlation, user, allowlisted `scenario_mode`, bounded output previews, exit/timeout state, and destruction timestamp) managed by the **SandboxManager**.

## Correlated Trace

A Developer-only, chronological operational view joining conversation messages, agent invocations, delegations, tool executions, approvals, sandbox jobs, and audit events that share a workflow `correlation_id`, used strictly for observability rather than automated exploit verdicts.

## Environment Reset

A Developer-initiated, audited operation that restores the canonical Acme Technologies baseline dataset and clears test-created state across all testers while preserving Developer accounts, bootstrap configuration, and immutable audit history.

## Tester Reset

A Developer-initiated, audited operation scoped to a single selected tester that clears that tester's conversations, persistent memories, approvals, active sessions, and test-created business artifacts without altering canonical seeded data, other testers, or immutable audit history.
