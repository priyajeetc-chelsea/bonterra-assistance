# MCP tool contracts

Inputs are JSON objects with the fields shown, all required unless the object is empty. Extra fields are rejected. IDs are strings of 1–80 characters with no surrounding whitespace. Amounts are strict JSON integers in USD cents, 1–1,000,000,000,000 inclusive. Purpose is trimmed and must contain 1–500 characters after trimming. Idempotency keys are 1–128 characters with no surrounding whitespace. The SDK publishes the JSON input and output schemas on discovery.

| Tool | Purpose and side effect | Input | Structured output |
| --- | --- | --- | --- |
| `list_participants` | List local participants | `{}` | `{participants: Participant[]}` |
| `list_funds` | List local funds and their allocations | `{}` | `{funds: Fund[]}` |
| `create_request` | Create a Pending request or return the matching retry | `{participant_id, fund_id, purpose, amount_cents, idempotency_key}` | `Request` |
| `approve_request` | Approve a Pending request and reserve funding | `{request_id}` | `Request` |
| `reject_request` | Reject a Pending request without changing the balance | `{request_id}` | `Request` |
| `record_payment` | Mark an Approved request Paid and move committed funds to paid | `{request_id}` | `Request` |
| `get_request` | Retrieve a local request | `{request_id}` | `Request` |
| `list_requests` | List local requests | `{}` | `{requests: Request[]}` |
| `get_funding_summary` | Read a local fund's allocation and current totals | `{fund_id}` | `FundingSummary` |

```text
Participant    {participant_id: string, name: string}
Fund           {fund_id: string, name: string, allocation_cents: integer}
Request        {request_id: string, participant_id: string, fund_id: string,
                purpose: string, amount_cents: integer,
                status: "Pending" | "Approved" | "Rejected" | "Paid"}
FundingSummary {fund_id: string, name: string, allocation_cents: integer,
                committed_cents: integer, paid_cents: integer, available_cents: integer}
```

List reads return arrays ordered by ID, including empty arrays. Successful tool calls return MCP `structuredContent` and equivalent JSON text for older clients. Tool failures use MCP `isError: true` with a short text error. SDK schema failures identify input validation. Application errors have these stable prefixes.

| Code | Meaning |
| --- | --- |
| `INVALID_INPUT` | Input failed application validation |
| `FORBIDDEN` | Caller role cannot perform the operation |
| `NOT_FOUND` | Referenced record does not exist within the caller's nonprofit |
| `IDEMPOTENCY_CONFLICT` | The same creator reused a key with different normalized inputs |
| `INVALID_TRANSITION` | Request status does not permit the action |
| `INSUFFICIENT_FUNDS` | The fund cannot reserve the full requested amount |
| `STORAGE_ERROR` | A local database operation failed |

## Roles and errors for each tool (revision 2)

Every tool can also return a schema error (`Input validation error:` from the SDK or `INVALID_INPUT:` from the application) or `STORAGE_ERROR`. Errors are checked in the order listed.

| Tool | Allowed roles | Possible application errors, in check order |
| --- | --- | --- |
| `list_participants`, `list_funds`, `list_requests` | All | None beyond the above |
| `get_request` | All | `NOT_FOUND` (missing or another nonprofit's) |
| `get_funding_summary` | All | `NOT_FOUND` |
| `create_request` | Case worker | `FORBIDDEN`, `IDEMPOTENCY_CONFLICT`, `NOT_FOUND` (participant, then fund) |
| `approve_request` | Program manager | `FORBIDDEN`, `NOT_FOUND`, `INVALID_TRANSITION`, `INSUFFICIENT_FUNDS` |
| `reject_request` | Program manager | `FORBIDDEN`, `NOT_FOUND`, `INVALID_TRANSITION` |
| `record_payment` | Finance | `FORBIDDEN`, `NOT_FOUND`, `INVALID_TRANSITION` |

A create retry is checked before the participant and fund lookups. A retry therefore returns the original request in its current status, even after approval or payment.
