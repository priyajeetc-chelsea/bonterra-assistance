"""Demonstrate the stdio tools using an isolated, freshly seeded database."""

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .seed import reset


@asynccontextmanager
async def fixture_client(db_path: Path, staff_id: str) -> AsyncIterator[ClientSession]:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "assistance.server"],
        env={"ASSISTANCE_DB": str(db_path.resolve()), "ASSISTANCE_STAFF_ID": staff_id},
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            yield client


async def call(client: ClientSession, name: str, **arguments: object) -> dict:
    result = await client.call_tool(name, arguments)
    if result.isError or result.structuredContent is None:
        raise RuntimeError(f"{name} failed: {result.content}")
    return result.structuredContent


async def run_demo(db_path: Path) -> dict:
    async with fixture_client(db_path, "bridge-case_worker") as client:
        discovery = await client.list_tools()
        participants = await call(client, "list_participants")
        funds = await call(client, "list_funds")
        participant = participants["participants"][0]
        fund = next(item for item in funds["funds"] if item["fund_id"] == "bridge-emergency")
        pending = await call(
            client, "create_request", participant_id=participant["participant_id"],
            fund_id=fund["fund_id"], amount_cents=30_000, purpose="Utility bill",
            idempotency_key="demo-utility-300",
        )
        after_submission = await call(client, "get_funding_summary", fund_id=fund["fund_id"])

    request_id = pending["request_id"]
    async with fixture_client(db_path, "bridge-program_manager") as client:
        approved = await call(client, "approve_request", request_id=request_id)
        after_approval = await call(client, "get_funding_summary", fund_id=fund["fund_id"])

    async with fixture_client(db_path, "bridge-finance") as client:
        paid = await call(client, "record_payment", request_id=request_id)
        retrieved = await call(client, "get_request", request_id=request_id)
        final_funding = await call(client, "get_funding_summary", fund_id=fund["fund_id"])

    return {
        "discovered_tools": [
            {"name": tool.name, "has_input_schema": bool(tool.inputSchema),
             "has_output_schema": bool(tool.outputSchema)}
            for tool in discovery.tools
        ],
        "pending": pending,
        "after_submission": after_submission,
        "approved": approved,
        "after_approval": after_approval,
        "paid": paid,
        "retrieved": retrieved,
        "final_funding": final_funding,
    }


def main() -> None:
    with TemporaryDirectory() as directory:
        path = Path(directory, "demo.sqlite3")
        reset(path)
        print(json.dumps(asyncio.run(run_demo(path)), indent=2))


if __name__ == "__main__":
    main()
