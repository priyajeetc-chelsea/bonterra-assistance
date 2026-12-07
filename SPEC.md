# Emergency Assistance Funding — Specification

Everything above "Users, goals and request lifecycle" is the initial specification, unchanged. Sections marked revision 2 were added after implementation to make existing behavior explicit. See the [revision log](#revision-log).

Community Bridge staff need to manage emergency assistance through MCP. The exercise uses synthetic records, USD, one fund per request, and full simulated payments. Frontend, real payments, deployed infrastructure, production authentication, custom agents, MCP prompts/resources, intake, grant applications, and post-submission edits or reversals are out of scope.

| ID | Requirement and acceptance criteria |
| --- | --- |
| R1 | Discover nine tools over local stdio with validated inputs and declared structured outputs. All roles can list their nonprofit's participants, funds and requests, retrieve a request and view a fund summary. A foreign request or fund ID is indistinguishable from a missing ID. |
| R2 | A case worker submits for an existing local participant and fund. A valid $300 request is Pending and leaves a $10,000 fund entirely available. Reject zero, negatives, fractional cents, quoted numbers, booleans, blank purpose, unknown fields, and foreign references. |
| R3 | A manager can approve or reject only Pending requests. Approval reserves the full amount. Approval of $300 against $10,000 yields $300 committed, $0 paid and $9,700 available. Rejection has no funding effect. A $10,000.01 approval fails and stays Pending. Competing $6,000 approvals on a $10,000 fund yield one Approved and one Pending. |
| R4 | Finance can record one simulated full payment from Approved to Paid. Paying the example yields $0 committed, $300 paid and $9,700 available. Pending or Rejected cannot be paid. |
| R5 | A create retry with the same actor and idempotency key returns the current original request if normalized inputs match. Reusing the key for changed inputs is a conflict. Repeating approval on Approved, rejection on Rejected, or payment on Paid returns the existing state without another write. Every other wrong-state mutation fails. Any invalid or unauthorized action leaves business state unchanged. |
| R6 | Server startup resolves a trusted fixture identity to its stored role and nonprofit. Missing and unknown identities fail startup. Case workers create, managers decide, finance records payments, and all three read. Role checks precede business lookups on writes. Tool arguments and stored text are data only. |
| R7 | Persist data in local SQLite. A separate repeatable reset seeds two nonprofits with participants, funds and one identity per role each. Startup neither creates nor resets data. Diagnostics go to stderr and stdout carries only MCP traffic. |
| R8 | Provide pinned dependencies, exact commands, a reproducible client demo and automated tests. The demo discovers tools, creates, approves and pays with the corresponding identities, then reads the final balance. Test through MCP and verify competing approvals with separate connections. |

## Model and business rules

A nonprofit owns staff, participants, funds and requests. Each request has a generated UUID, nonprofit ID, creator, participant, fund, immutable purpose and amount, status, and the creator's idempotency key. Composite foreign keys enforce shared ownership and a unique constraint protects the creator's key within a nonprofit. Staff IDs are unique. Money is stored as SQLite integers in USD cents, from 1 to 1 trillion per request or allocation. A fund's committed total is the sum of Approved requests, paid is the sum of Paid requests, and available is allocation minus both. Status represents the single simulated payment effect. A write transaction begins with `BEGIN IMMEDIATE` before reading current status or balances, so SQLite serializes the check and reservation across connections. Reads use a single snapshot per operation.

Fixture selection uses `ASSISTANCE_STAFF_ID`. `ASSISTANCE_DB` selects the database path for seed and server. The launching operator and local database are trusted. For hosted HTTP, register the MCP server as an OAuth protected resource and publish its resource metadata. Use the existing provider for authorization. Validate token signature or introspection result, issuer, resource audience, expiry and scopes on requests. Resolve the verified subject plus issuer to active server-side nonprofit membership and business roles. Scope each database operation by that membership and apply the same role checks. Use TLS and avoid logging bearer tokens or participant records.

## Implementation plan

1. Save this spec and the tool contracts before coding. Gate on explicit state transitions, failure cases and retry semantics.
2. Define contracts, storage and fixtures. Gate on ownership constraints, repeatable reset and exact integer arithmetic.
3. Implement role-scoped workflows on that storage. Gate on state, funding, retries, tenant isolation and competing writes.
4. Expose workflows through the MCP SDK and exercise separate fixture sessions. Gate on tool discovery, validation, output schemas, stdout cleanliness and end-to-end totals.
5. Run tests and demo from a clean setup. Package the code, instructions, actual results and traceability.

For AI-assisted changes, assign one bounded deliverable at a time with the requirement IDs, allowed files and acceptance cases. Review diffs against the spec and run verification independently of any claimed results. Inspect authorization and transaction boundaries directly.

## Open questions and working assumptions

Confirm whether staff need payment references, audit history or point-in-time reporting. For this exercise, current request status and per-fund totals suffice. Confirm whether staff can have multiple roles or switch nonprofits. Here, each configured identity has one role and one nonprofit. Confirm retry guarantees with production clients and whether list pagination is needed. Here, create keys persist with requests, later actions retry by request ID, and fixture lists are small.

## Users, goals and request lifecycle (revision 2)

| User | Goal | Can do (own nonprofit only) |
| --- | --- | --- |
| Case worker | Ask for help for an existing participant | Read everything, create requests |
| Program manager | Decide which requests the fund can support | Read everything, approve or reject Pending requests |
| Finance staff | Record that money went out | Read everything, record payment for Approved requests |

The goals are to replace the spreadsheets, keep committed, paid and available totals accurate, and prevent overspending, duplicate financial effects and cross-nonprofit access.

| Current status | Action (role) | Result | Funding effect |
| --- | --- | --- | --- |
| none | create (case worker) | Pending | None |
| Pending | approve (manager), amount ≤ available | Approved | committed += amount, available −= amount |
| Pending | approve (manager), amount > available | `INSUFFICIENT_FUNDS`, stays Pending | None |
| Pending | reject (manager) | Rejected | None |
| Approved | record payment (finance) | Paid | committed −= amount, paid += amount, available unchanged |
| Approved / Rejected / Paid | repeat of the action that produced it | Current request, no write | None |
| any other pair | approve, reject or pay | `INVALID_TRANSITION`, unchanged | None |

Each write tool checks in this order: (1) input schema, (2) caller role, (3) records within the caller's nonprofit, (4) idempotency key or current status, (5) available funding (approval only), then (6) the write. Steps 3–6 run inside one `BEGIN IMMEDIATE` transaction. Any failure rolls back, so business state stays unchanged.

## Revision log

| Rev | When | Change | Reason |
| --- | --- | --- | --- |
| 0 | 2026-12-01 13:53 UTC | This specification and [SCHEMAS.md](SCHEMAS.md) saved before coding | Spec-first deliverable |
| 1 | 2026-12-01, verification | Added an MCP rejection test and a direct write-lock test. Business behavior unchanged. | The first race test could pass even without the early lock, because the two threads sometimes ran one after the other |
| 2 | 2026-12-01, after implementation | Documentation only: users and goals, lifecycle table, check order, roles and errors for each tool, test-level traceability. No code changed. | Make existing behavior explicit for reviewers |
