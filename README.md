# Emergency Assistance Funding

A local Python MCP server for Community Bridge. A case worker submits a request, a manager approves or rejects it, and finance records a full simulated payment. Approval reserves money. Payment moves it from committed to paid and leaves the available balance unchanged.

## Setup and run

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). The lockfile pins the MCP SDK, Pydantic and transitive dependencies. If `uv` is not on `PATH`, run `python -m pip install --user uv` and use `python -m uv` in place of `uv`.

```sh
git clone https://github.com/priyajeetc-chelsea/bonterra-assistance.git
cd bonterra-assistance
uv sync --locked --python 3.12
uv run --locked python -m assistance.seed --reset
uv run --locked python -m unittest discover -v
uv run --locked python -m assistance.demo
```

The reset command replaces fixtures and clears requests in the exercise database. Use a dedicated local file. The default is `assistance.sqlite3` in the current directory. Set `ASSISTANCE_DB` to the same absolute path for seeding and every server session to change it. The demo uses its own temporary database.

An MCP client launches one server session per staff identity. Set `ASSISTANCE_STAFF_ID` before each launch. From the project folder:

```sh
ASSISTANCE_STAFF_ID=bridge-case_worker uv run --locked python -m assistance.server        # macOS / Linux / Git Bash
$env:ASSISTANCE_STAFF_ID="bridge-case_worker"; uv run --locked python -m assistance.server  # PowerShell
```

For a client that reads an `mcpServers` configuration, replace the paths with absolute ones:

```json
{
  "mcpServers": {
    "assistance-case-worker": {
      "command": "uv",
      "args": ["run", "--locked", "--directory", "/path/to/bonterra-assistance", "python", "-m", "assistance.server"],
      "env": {
        "ASSISTANCE_STAFF_ID": "bridge-case_worker",
        "ASSISTANCE_DB": "/path/to/bonterra-assistance/assistance.sqlite3"
      }
    }
  }
}
```

Add one entry per identity to switch roles, for example `assistance-manager` with `bridge-program_manager`.

Fixture IDs are `bridge-case_worker`, `bridge-program_manager` and `bridge-finance` for Community Bridge. Use the `harbor-` prefix with the same role suffixes for Harbor Neighbors.

| Demo stage | Committed | Paid | Available |
| --- | ---: | ---: | ---: |
| $300 request submitted | $0 | $0 | $10,000 |
| Approved | $300 | $0 | $9,700 |
| Paid | $0 | $300 | $9,700 |

## Specification and verification

The initial specification and tool contracts were saved at 13:53 UTC on December 1, 2026, before implementation. Business behavior stayed as specified. Verification added an MCP rejection case and a direct lock check after the first contention test proved sensitive to thread scheduling. Later documentation-only changes are listed in the [revision log](SPEC.md#revision-log). [Specification and plan](SPEC.md) · [Tool contracts](SCHEMAS.md)

| ID | Implementation | Automated evidence |
| --- | --- | --- |
| R1 | Tool registry [server.py:40-109](assistance/server.py#L40-L109), scoped reads [workflow.py:28-58](assistance/workflow.py#L28-L58) | [`test_discovery_and_demo_over_stdio`](tests/test_mcp.py#L37), [`test_role_checks_and_all_roles_can_read`](tests/test_mcp.py#L72), [`test_cross_nonprofit_isolation_on_reads_and_writes`](tests/test_mcp.py#L113), [`test_invalid_mcp_inputs_leave_state_unchanged`](tests/test_mcp.py#L149) |
| R2 | `CreateRequest` [contracts.py:49-54](assistance/contracts.py#L49-L54), `create_request` [workflow.py:60-96](assistance/workflow.py#L60-L96) | [`test_invalid_mcp_inputs_leave_state_unchanged`](tests/test_mcp.py#L149), [`test_cross_nonprofit_isolation_on_reads_and_writes`](tests/test_mcp.py#L113), [`test_discovery_and_demo_over_stdio`](tests/test_mcp.py#L37) |
| R3 | `_transition` and balance check [workflow.py:107-125](assistance/workflow.py#L107-L125), `_funding_summary` [workflow.py:145-160](assistance/workflow.py#L145-L160), `BEGIN IMMEDIATE` [storage.py:75-78](assistance/storage.py#L75-L78) | [`test_approval_payment_and_retries`](tests/test_workflow.py#L42), [`test_rejection_and_wrong_states_leave_funding_unchanged`](tests/test_workflow.py#L63), [`test_insufficient_funds_considers_committed_and_paid_then_accepts_exact_fit`](tests/test_workflow.py#L78), [`test_competing_approvals_cannot_overspend`](tests/test_workflow.py#L108), [`test_write_lock_is_held_during_approval_balance_check`](tests/test_workflow.py#L133), [`test_manager_rejects_request_and_finance_cannot_pay_it`](tests/test_mcp.py#L96) |
| R4 | `record_payment` [workflow.py:104-105](assistance/workflow.py#L104-L105), status totals [workflow.py:145-160](assistance/workflow.py#L145-L160) | [`test_approval_payment_and_retries`](tests/test_workflow.py#L42), [`test_rejection_and_wrong_states_leave_funding_unchanged`](tests/test_workflow.py#L63), [`test_manager_rejects_request_and_finance_cannot_pay_it`](tests/test_mcp.py#L96), [`test_discovery_and_demo_over_stdio`](tests/test_mcp.py#L37) |
| R5 | Create retry lookup [workflow.py:68-78](assistance/workflow.py#L68-L78), unique key [storage.py:45](assistance/storage.py#L45), same-state return [workflow.py:112-113](assistance/workflow.py#L112-L113) | [`test_approval_payment_and_retries`](tests/test_workflow.py#L42), [`test_create_key_conflict_leaves_original_intact`](tests/test_workflow.py#L100), payment retry in a new session in [`test_discovery_and_demo_over_stdio`](tests/test_mcp.py#L37), trimmed-purpose retry in [`test_invalid_mcp_inputs_leave_state_unchanged`](tests/test_mcp.py#L149) |
| R6 | Startup identity [server.py:120-133](assistance/server.py#L120-L133), `resolve_staff` [storage.py:81-88](assistance/storage.py#L81-L88), `_require_role` [workflow.py:24-26](assistance/workflow.py#L24-L26) | [`test_missing_and_unknown_identities_fail_with_clean_stdout`](tests/test_mcp.py#L189), role matrix and injected purpose in [`test_role_checks_and_all_roles_can_read`](tests/test_mcp.py#L72), forged `role`/`nonprofit_id` in [`test_invalid_mcp_inputs_leave_state_unchanged`](tests/test_mcp.py#L149), [`test_cross_nonprofit_isolation_on_reads_and_writes`](tests/test_mcp.py#L113) |
| R7 | Schema and read-write connection [storage.py:10-72](assistance/storage.py#L10-L72), `reset` [seed.py:28-42](assistance/seed.py#L28-L42), stdio and stderr logging [server.py:115-133](assistance/server.py#L115-L133) | [`test_reset_reseeds_both_nonprofits_and_removes_requests`](tests/test_workflow.py#L148), [`test_missing_database_is_not_created_at_startup`](tests/test_mcp.py#L200), clean stdout in [`test_missing_and_unknown_identities_fail_with_clean_stdout`](tests/test_mcp.py#L189), persistence across separate sessions in every MCP test |
| R8 | [Lockfile](uv.lock), [stdio client demo](assistance/demo.py) | Full suite, [`test_discovery_and_demo_over_stdio`](tests/test_mcp.py#L37), standalone demo |

On Linux with Python 3.12.14 and SQLite 3.53.1, all 14 tests passed and the demo produced the balances above. In 25 repeated races, one $6,000 approval succeeded and the other received `INSUFFICIENT_FUNDS`. The first negative control was inconclusive because the threads could run in sequence. A direct test showed that a second connection could acquire the lock at balance-read time when `BEGIN IMMEDIATE` was intentionally replaced with `BEGIN` in a temporary copy. The direct check passed with the submitted code. On Windows 11 with uv-managed Python 3.12.16 and SQLite 3.54.1, all 14 tests passed in 42 seconds and the demo produced the same balances. The race test passed 25 of 25 repeated runs. In a temporary copy with `BEGIN IMMEDIATE` replaced by `BEGIN`, the direct lock test failed as intended. macOS and hosted OAuth were untested.

## AI use, time and limits

Codex drafted the specification, implementation, tests and documentation. I scoped each step, reviewed the output against the brief and ran the checks myself. The prompt excerpts below are reconstructed from memory, because the original Codex history was not kept.

**1. Specification.** *"Here's the brief. Before any code, write a spec another engineer could build from without guessing. Be precise about the money: when does available go down, and what does payment do to it? Use the $300 example as an acceptance test."* Codex proposed one reservation at approval and a payment that only changes the status, with committed and paid totals calculated from request statuses. I checked this against the brief's example before implementation. The demo later produced the same $0/$0/$10,000 → $300/$0/$9,700 → $0/$300/$9,700 totals through three separate MCP sessions.

**2. Implementation.** *"Implement approval from the spec. Two managers approving at the same moment must not overspend a fund. Show me how SQLite guarantees that, not just the Python."* Codex took the write lock with `BEGIN IMMEDIATE` before reading the status or balance, and added a two-connection race test. I read the transaction boundary in [storage.py](assistance/storage.py#L75-L78) and [workflow.py](assistance/workflow.py#L107-L125) myself. In 25 repeated runs, one $6,000 approval succeeded, the other received `INSUFFICIENT_FUNDS`, and $4,000 remained.

**3. Verification, with a correction.** *"I don't trust the race test yet. Swap `BEGIN IMMEDIATE` for plain `BEGIN` in a temporary copy and tell me whether it fails."* It did not fail reliably, because the two threads often ran one after the other, so the test proved less than it appeared to. I asked for a test that must fail without the early lock. Codex added [`test_write_lock_is_held_during_approval_balance_check`](tests/test_workflow.py#L133), which checks that a second connection cannot take the write lock while the balance is being read. It failed on the modified copy and passed on the submission, on Linux and again on Windows.

Active time was approximately 2 hours, including specification, AI-assisted development, tests and packaging. The work stayed within the three-hour limit.

**Known limitations.**
- The local launcher and database are trusted.
- Each server session has one identity, resolved at startup. A role change needs a restart.
- One SQLite writer lock serializes all writes, across both nonprofits.
- Totals are recalculated on every read, and lists are unpaginated. Both suit the small fixture dataset.
- There is no audit history or payment reference.
- There are no schema migrations: a schema change requires a reset.
- macOS and hosted OAuth are untested.

**Next priorities.**
1. Authenticated nonprofit membership through the existing OAuth provider.
2. Audit history of status changes.
3. Payment references.
4. Pagination and schema migrations.
