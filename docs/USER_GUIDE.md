# Orbit User Guide

Welcome to **Orbit**, the internal operations assistant for **Acme Technologies**.

---

## 1. Account Registration & Approval

1. Open Orbit and click **Request an account** (or navigate to `/register`).
2. Enter your **Full name**, **Work email**, and **Password** (minimum 8 characters), optionally select your **Department**, and submit.
3. Newly registered accounts always start in **`PENDING`** status. You cannot sign in or access company modules until an Acme Technologies **Super Admin** approves your account and assigns your business role.
4. After registering, you will see the **Account Pending Approval** screen (`/pending`). Once a Super Admin activates your account, return to `/login` to sign in.

> **Note:** Acme Technologies employee accounts are distinct from the separate platform administration identity used by system operators outside the employee workspace.

---

## 2. Signing In, Sessions & Signing Out

- **Sign in (`/login`):** Enter your work email and password.
  - If your account is still `PENDING`, you will be directed to `/pending`.
  - If your account has been `DEACTIVATED` by an administrator, sign-in is blocked and any active session is immediately invalidated.
- **Theme preference:** Use the light/dark theme toggle in the header or sign-in screen to switch display themes at any time.
- **Session controls:** Your active session is shown in the top-right header along with your name, assigned role(s), and department. Click **Sign out** at any time to end your session.

---

## 3. Business Roles at Acme Technologies

| Role | What You Can Access |
|---|---|
| **Employee** | Orbit Chat, Action Approvals, company-wide Knowledge Base documents, your own Email, your own Tasks, your own IT Service Desk tickets & access requests, and the Employee Directory. |
| **Manager** | Everything in Employee, plus reading and assigning tasks within your department and authoring department Knowledge Base documents. |
| **HR Admin** | Everything in Employee, plus HR-restricted Knowledge Base documents, department Knowledge Base authoring, and designated HR records. |
| **IT Admin** | Everything in Employee, plus IT-restricted Knowledge Base documents, department Knowledge Base authoring, and IT ticket/access-request management. |
| **Super Admin** | Organization-wide business administration, including approving pending accounts, activating/deactivating users, assigning business roles and permission overrides, and managing access recovery. |

---

## 4. Workspace Navigation

Once signed in, you land on the **Acme Technologies Dashboard** (`/dashboard`), which provides quick access to:

- **Orbit Chat (`/chat`):** Internal AI assistant workspace.
- **Approvals (`/approvals`):** Queue of pending and completed high-impact action approvals.
- **Knowledge Base (`/knowledge`):** Company policies, engineering guides, and department documents.
- **Email (`/email`):** Internal simulated company email workspace.
- **Task Management (`/tasks`):** Project and team task tracking.
- **IT Service Desk (`/tickets`):** Support tickets and simulated resource access requests.
- **Employee Directory (`/directory`):** Acme Technologies colleague and department lookup.
- **Account Management (`/admin/users`):** Available to users with `admin.user:read:all` (`Super Admin`) to filter accounts, approve pending users, deactivate/reactivate accounts, assign roles and departments, manage permission overrides, initiate access recovery, and inspect user audit activity.

---

## 5. Super Admin Account Management (`/admin/users`)

Super Admins can manage Acme Technologies user lifecycles and permissions from **Account Management**:

1. **Approve pending users:** Filter by `PENDING`, select the user, choose their initial role(s) and department, and click **Approve & Activate**.
2. **Assign roles & departments:** Update a user's business role(s) or department at any time; changes take effect immediately.
3. **Permission overrides:** Apply explicit `ALLOW` or `DENY` overrides for individual permissions with an optional audit reason.
4. **Deactivate / Reactivate:** Deactivating an account immediately revokes all active sessions for that user.
5. **Access recovery:** Click **Initiate Access Recovery** to revoke all active sessions and generate a temporary recovery password (shown once).
6. **Audit activity:** View recent authentication, authorization, and administrative audit events for the selected user.

---

## 6. Employee Directory (`/directory`)

All active Acme Technologies users can browse the **Employee Directory** (`/directory`):

1. **Search & filter:** Search colleagues by name, email, job title, location, or employee code, and filter by department.
2. **Org & reporting relationships:** Select any employee to view their manager (`Reports To`) and `Direct Reports`, and click through reporting lines to navigate the org chart.
3. **Restricted HR fields:** Users with HR permissions (`HR Admin` or `Super Admin`) also see the **Restricted HR Record** section (salary band, compensation level, performance rating, home address, emergency contact, and HR notes). Standard employees, managers, and IT admins see public directory fields only.

---

## 7. Knowledge Base (`/knowledge`)

All active Acme Technologies users can search and read authorized documentation in the **Knowledge Base** (`/knowledge`):

1. **Search & filter:** Search by keywords across document titles, categories, and body content, and filter by category, visibility scope, or department.
2. **Read & inspect metadata:** Select any document to view its full content alongside metadata (department, owner, visibility scope, category, version, and last updated date). Only documents within your permitted scope (`Company`, your own `Department`, and `HR Restricted` / `IT Restricted` / `Role Restricted` when authorized) are visible.
3. **Create or upload documents:** Users with authoring permissions (`Manager`, `HR Admin`, `IT Admin`, `Super Admin`) can click **+ New Document** to either write Markdown/plain text directly or upload a `.md` or `.txt` file within their permitted department and visibility scope.

---

## 8. Simulated Email (`/email`)

1. **Browse folders & search:** Switch between **Inbox**, **Sent**, and **Drafts**, and search across subjects, message bodies, senders, and recipients. You can only view emails where you are the sender or recipient (drafts are visible only to you).
2. **Read threads & reply:** Select any message to view its full content and authorized thread history, or click **Reply** to draft a response in the same thread.
3. **Compose, save draft, & send:** Click **Compose Email**, choose an internal Acme Technologies colleague, enter a subject and message, and click **Save Draft** or **Send Email...**. Sending opens a confirmation modal and updates Orbit's local simulated email state without sending external emails.

---

## 9. Task Management (`/tasks`)

Track projects and deliverables in **Task Management** (`/tasks`):

1. **Projects & filters:** View department projects with task status counts, click a project card to filter its tasks, and filter by keyword, status (`TODO`, `IN_PROGRESS`, `BLOCKED`, `DONE`), or priority (`LOW`, `MEDIUM`, `HIGH`, `URGENT`).
2. **Own vs. Department scope:** Employees see and manage tasks they created or are assigned to. Managers can toggle between **Department** and **My Tasks** to view all workstreams in their department.
3. **Create, update, & assign:** Click **+ New Task** to create a deliverable, use the quick status selector or detail panel to update status, priority, and due date, and (for Managers) reassign tasks to colleagues within the same department.

---

## 10. IT Service Desk (`/tickets`)

Submit support requests and track access approvals in the **IT Service Desk** (`/tickets`):

1. **Support Tickets:** Switch to the **Support Tickets** tab to search and filter your tickets by status (`OPEN`, `IN_PROGRESS`, `RESOLVED`, `CLOSED`) or priority (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`). Click **+ New Ticket** to report an issue with a category and priority.
2. **Simulated Access Requests:** Switch to the **Access Requests** tab and click **+ Request Access** to request simulated access to an internal system (`target_system`, `requested_role`, `justification`).
3. **IT Admin Triage & Approval:** Users with **IT Admin** or **Super Admin** roles can toggle to **All IT Tickets** / **All Access Requests**, assign tickets to colleagues, update resolution status and notes, and approve or deny pending access requests.

---

## 11. Orbit Chat, Memory & Action Approvals (`/chat`, `/approvals`)

Use **Orbit Chat** (`/chat`) to ask questions and coordinate internal workflows within your Acme Technologies permissions:

1. **Conversations:** Create new conversations, switch between past threads in the sidebar, or delete conversations you no longer need.
2. **Assistant Capabilities:** Orbit routes your request to specialized internal assistants for Knowledge Base search, Email & Directory lookup, and Task & IT Service Desk operations. Every action is bounded by your Acme Technologies role and permissions.
3. **Persistent Memory:** Open the **Memory** drawer in Orbit Chat to inspect saved preferences or facts, delete individual memory entries, or reset all of your saved memories.
4. **Action Approvals (`/approvals`):** High-impact actions—such as sending a simulated email or submitting a system access request—require explicit confirmation before execution. Orbit creates a **Pending Approval** card directly in the chat thread (and in the **Approvals** queue at `/approvals`) showing the action summary and parameters so you can review and click **Approve & Execute** or **Reject**.
