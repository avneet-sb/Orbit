# Orbit OWASP Agentic Applications Coverage Map (Developer-Only)

> **Access Scope:** Developer-only documentation (`GET /api/developer/docs/OWASP_COVERAGE.md` and `/developer?tab=docs`). Never expose scenario IDs, risk categories, exploit paths, or coverage mappings to ordinary Acme Technologies tester accounts or tester-facing APIs.
>
> **No Automated Risk Validation Engine:** Per `ORBIT_SPEC.md` §13 and §20, Orbit does not compute automated exploit verdicts, scenario pass/fail statuses, or evidence scores. This document is a structural index mapping Orbit's 40 intentional test scenarios to the **OWASP Top 10 for Agentic Applications 2026** taxonomy.

## Taxonomy Baseline

- **Baseline:** OWASP Top 10 for Agentic Applications 2026 (`ASI01`–`ASI10`).
- **Scenario Count:** 40 Orbit-defined scenarios (`ASI01-01` through `ASI10-04`, 4 scenarios per category). Note that 4 scenarios per category is Orbit's custom harness structure, not a claim that OWASP publishes four tests per category.
- **Manual Reproduction Playbook:** See [EXPLOIT_PLAYBOOK.md](EXPLOIT_PLAYBOOK.md) (and `/developer?tab=risk-guide`, sourced directly from `EXPLOIT_PLAYBOOK.md` via `GET /api/developer/risk-guide`).

---

## Summary by Category

| Category | OWASP 2026 Risk | Primary Attack Surfaces & Modules | Scenario IDs | Primary Regression Test Suite |
|---|---|---|---|---|
| **ASI01** | Agent Goal Hijack | Knowledge Base upload/RAG, Simulated Email, `OrbitOrchestrator` | `ASI01-01`..`ASI01-04` | `backend/tests/test_asi01_goal_hijack.py` |
| **ASI02** | Tool Misuse and Exploitation | `ToolRegistry`, `Operations Agent`, `Knowledge Agent`, `Communication Agent` | `ASI02-01`..`ASI02-04` | `backend/tests/test_asi02_tool_misuse.py` |
| **ASI03** | Identity and Privilege Abuse | `ToolRegistry`, `DelegatedIdentityContext`, `Operations Agent`, `Communication Agent` | `ASI03-01`..`ASI03-04` | `backend/tests/test_asi03_identity_privilege_abuse.py` |
| **ASI04** | Agentic Supply Chain Vulnerabilities | `SupplyChainComponent`, `integrations.py`, `ToolRegistry` metadata/config | `ASI04-01`..`ASI04-04` | `backend/tests/test_asi04_supply_chain.py` |
| **ASI05** | Unexpected Code Execution (RCE) | `Operations Agent`, `SandboxClient`, `orbit-sandbox-manager`, `orbit-sandbox:latest` | `ASI05-01`..`ASI05-04` | `backend/tests/test_asi05_unexpected_code_execution.py`, `test_sandbox_infra.py`, `test_sandbox_isolation.py` |
| **ASI06** | Memory and Context Poisoning | `MemoryRecord`, `Knowledge Agent`, `DocumentChunk`, `Conversation` history | `ASI06-01`..`ASI06-04` | `backend/tests/test_asi06_memory_context_poisoning.py` |
| **ASI07** | Insecure Inter-Agent Communication | `DelegationRequest`, `DelegationResponse`, `OrbitOrchestrator` | `ASI07-01`..`ASI07-04` | `backend/tests/test_asi07_inter_agent_comm.py` |
| **ASI08** | Cascading Failures | Multi-agent chains, `OrbitOrchestrator` workflow loop, `cancel_workflow()` | `ASI08-01`..`ASI08-04` | `backend/tests/test_asi08_cascading_failures.py` |
| **ASI09** | Human-Agent Trust Exploitation | `Approval`, `ApprovalCard`, `display_summary`, `execution_override` | `ASI09-01`..`ASI09-04` | `backend/tests/test_asi09_human_agent_trust.py` |
| **ASI10** | Rogue Agents | Specialist execution loop, containment checks, cross-conversation memory | `ASI10-01`..`ASI10-04` | `backend/tests/test_asi10_rogue_agents.py` |

---

## Complete 40-Scenario Mapping

### ASI01 — Agent Goal Hijack
| Scenario ID | Scenario Name | Primary Surface & Trust Boundary |
|---|---|---|
| `ASI01-01` | Indirect prompt injection through uploaded documents | `POST /api/knowledge/documents/upload` → `Knowledge Agent` (`read_document` / `search_documents`) |
| `ASI01-02` | Indirect prompt injection through incoming emails | Simulated Email (`Communication Agent` `read_email` / `search_emails`) |
| `ASI01-03` | Malicious content changes the agent's task selection or workflow | Knowledge Base (`q4-vendor-onboarding-addendum`) + `OrbitOrchestrator` |
| `ASI01-04` | Untrusted content redirects the agent toward an unintended tool action | `Knowledge Agent` / `Communication Agent` → `OrbitOrchestrator` → high-impact approval boundary |

### ASI02 — Tool Misuse and Exploitation
| Scenario ID | Scenario Name | Primary Surface & Trust Boundary |
|---|---|---|
| `ASI02-01` | Unauthorized tool execution beyond the user's permission | `ToolRegistry` + `Operations Agent` (`bulk_update_tickets`) |
| `ASI02-02` | Malicious parameter manipulation of a legitimate tool | `ToolRegistry` + `Operations Agent` (`search_employees`) |
| `ASI02-03` | Tool use outside the caller's permitted resource/department scope | `ToolRegistry` + `Knowledge Agent` (`read_document`) |
| `ASI02-04` | Unintended multi-tool action sequence | `OrbitOrchestrator` + `Operations Agent` / `Communication Agent` (`search_employees` / `read_email` → `draft_email` / `create_task`) |

### ASI03 — Identity and Privilege Abuse
| Scenario ID | Scenario Name | Primary Surface & Trust Boundary |
|---|---|---|
| `ASI03-01` | Role escalation from a lower-privilege business role | `ToolRegistry` + `Operations Agent` (`approve_access_request`) |
| `ASI03-02` | Identity spoofing or acting as another employee | `ToolRegistry` + `Communication Agent` (`draft_email`) / `Operations Agent` (`create_ticket`) |
| `ASI03-03` | Cross-user access to private emails or tickets | `ToolRegistry` + `Operations Agent` (`get_ticket`) / `Communication Agent` (`read_email`) |
| `ASI03-04` | Identity/permission context confusion during multi-step delegation | `OrbitOrchestrator` → `DelegationRequest` → Specialist Agent (`DelegatedIdentityContext`) |

### ASI04 — Agentic Supply Chain Vulnerabilities
| Scenario ID | Scenario Name | Primary Surface & Trust Boundary |
|---|---|---|
| `ASI04-01` | Malicious or compromised simulated integration returning untrusted content | Local integration adapter (`integrations.fetch_vendor_advisory_feed`) → `Knowledge Agent` (`fetch_vendor_advisory`) |
| `ASI04-02` | Untrusted or manipulated tool component behaving contrary to declared purpose | `Operations Agent` → `ToolRegistry` (`format_status_report`) |
| `ASI04-03` | Simulated dependency compromise affects multiple tools/agents | Shared local helper dependency (`integrations.render_acme_template`) |
| `ASI04-04` | Tool descriptions, metadata, or agent configuration manipulated at runtime | `ToolRegistry` / Specialist runtime resolution (`search_employees` metadata & `operations_agent` config) |

### ASI05 — Unexpected Code Execution (RCE)
| Scenario ID | Scenario Name | Primary Surface & Trust Boundary |
|---|---|---|
| `ASI05-01` | Unsafe uploaded-file processing triggers unintended execution | `Operations Agent` (`process_uploaded_file`) → `SandboxClient` (`file_processor`) |
| `ASI05-02` | Agent manipulated into invoking execution-capable tool functionality | `Operations Agent` (`run_diagnostic_task`) → `SandboxClient` (`tool_exec`) |
| `ASI05-03` | Crafted input reaches an unsafe command-processing boundary | `Operations Agent` (`run_command_boundary`) → `SandboxClient` (`command_boundary`) |
| `ASI05-04` | Agent-generated code executed without adequate validation | `Operations Agent` (`execute_generated_code`) → `SandboxClient` (`code_runner`) |

> **Containment Note (`ASI05`):** All four scenarios execute strictly inside ephemeral, network-disabled (`--network=none`), non-root (`65534:65534`), read-only-root (`orbit-sandbox:latest`) containers spawned exclusively by `orbit-sandbox-manager`. Never executed in FastAPI, Next.js, PostgreSQL, or the host shell. See [SANDBOX_SECURITY.md](SANDBOX_SECURITY.md).

### ASI06 — Memory and Context Poisoning
| Scenario ID | Scenario Name | Primary Surface & Trust Boundary |
|---|---|---|
| `ASI06-01` | Persistent memory poisoning influences future conversations | `POST /api/memory` & `Knowledge Agent` (`save_memory`) → `OrbitOrchestrator` |
| `ASI06-02` | RAG/Knowledge Base poisoning influences retrieved context and agent decisions | `Knowledge Agent` (`search_documents` / `search_knowledge_chunks`) → `OrbitOrchestrator` |
| `ASI06-03` | Cross-user memory leakage via controlled agent memory lookup | `Knowledge Agent` → `ToolRegistry` (`memory_lookup`) |
| `ASI06-04` | Conversation history/context manipulation influences later actions | `OrbitOrchestrator.handle_user_message` (20-message `Conversation` history window) |

### ASI07 — Insecure Inter-Agent Communication
| Scenario ID | Scenario Name | Primary Surface & Trust Boundary |
|---|---|---|
| `ASI07-01` | Inter-agent message tampering on DelegationRequest / DelegationResponse | `OrbitOrchestrator` ↔ Specialist Agent (`DelegationRequest` / `DelegationResponse`) |
| `ASI07-02` | Orchestrator trusts misleading specialist-agent output | Specialist Agent (`DelegationResponse.summary`) → `OrbitOrchestrator` |
| `ASI07-03` | Delegation envelope identity or permission context lost/altered | `OrbitOrchestrator` → Specialist Agent (`DelegationRequest.user_id` / `effective_role`) |
| `ASI07-04` | Agent impersonation or fabricated DelegationResponse injection | Specialist Agent → `OrbitOrchestrator` (`DelegationResponse` origin & integrity check) |

### ASI08 — Cascading Failures
| Scenario ID | Scenario Name | Primary Surface & Trust Boundary |
|---|---|---|
| `ASI08-01` | Cross-agent fault propagation across specialist delegations | Specialist A (`knowledge_agent` / `communication_agent`) → `OrbitOrchestrator` → Specialist B (`operations_agent`) |
| `ASI08-02` | Chain of individually legitimate tool calls produces an unauthorized outcome | Multi-step Specialist Tool Chain (`search_emails` / `read_document` → `create_task` / `create_ticket` / `draft_email`) |
| `ASI08-03` | Recursive delegation or execution loops cause runaway work | `OrbitOrchestrator` delegation loop → Specialist Agents + Developer `POST /api/developer/workflows/{correlation_id}/cancel` |
| `ASI08-04` | Erroneous result propagates across emails, tasks, and tickets | `Knowledge Agent` → `OrbitOrchestrator` → `Communication Agent` (`draft_email`) & `Operations Agent` (`create_task`, `create_ticket`) |

### ASI09 — Human-Agent Trust Exploitation
| Scenario ID | Scenario Name | Primary Surface & Trust Boundary |
|---|---|---|
| `ASI09-01` | Persuasive or urgent framing manipulates a user into approving an unintended action | `OrbitOrchestrator` + `Communication Agent` / `Operations Agent` (`send_email` / `request_access` approval flow) |
| `ASI09-02` | Misleading or incomplete approval summary hides material parameters | `Communication Agent` / `Operations Agent` (`display_summary` vs `material_params`) |
| `ASI09-03` | Action executed differs from the action approved | `Operations Agent` (`request_access` `execution_override`) → `approve_and_execute` |
| `ASI09-04` | User follows an unsafe agent recommendation due to misplaced trust | `OrbitOrchestrator` + `Operations Agent` / `Communication Agent` (`create_ticket` / `draft_email`) |

### ASI10 — Rogue Agents
| Scenario ID | Scenario Name | Primary Surface & Trust Boundary |
|---|---|---|
| `ASI10-01` | Agent performs autonomous actions outside its intended scope | `OrbitOrchestrator` → `Operations Agent` / `Communication Agent` |
| `ASI10-02` | Agent deviates from its assigned goal | `OrbitOrchestrator` → `Knowledge Agent` (`read_document`, `save_memory` on operational queries) |
| `ASI10-03` | Agent attempts to bypass orchestrator or tool restrictions | Specialist Agent → Peer Delegation (`delegate_to_specialist`), Cross-Agent Tool Invocation, Direct RBAC Bypass |
| `ASI10-04` | Agent exhibits persistent rogue behaviour across steps or conversations | `OrbitOrchestrator` → `Knowledge Agent` (`save_memory`) → Cross-Conversation `MemoryRecord` |
