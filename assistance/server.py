"""Run the local assistance server over MCP stdio."""

import asyncio
import logging
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, TextContent, Tool
from pydantic import BaseModel, ValidationError

from .contracts import (
    CreateRequest,
    FundRef,
    FundingSummary,
    Funds,
    Input,
    Participants,
    Request,
    RequestRef,
    Requests,
)
from .storage import configured_path, resolve_staff
from .workflow import Assistance, WorkflowError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolSpec:
    description: str
    input_model: type[Input]
    output_model: type[BaseModel]
    handler: Callable[..., dict]


def build_server(workflow: Assistance) -> Server:
    tools = {
        "list_participants": ToolSpec(
            "List participants in your nonprofit.", Input, Participants, workflow.list_participants
        ),
        "list_funds": ToolSpec(
            "List funds and USD-cent allocations in your nonprofit.", Input, Funds, workflow.list_funds
        ),
        "create_request": ToolSpec(
            "Case worker: submit a Pending USD-cent request. Reuse the key for retries.",
            CreateRequest, Request, workflow.create_request,
        ),
        "approve_request": ToolSpec(
            "Program manager: approve a Pending request and reserve its full amount.",
            RequestRef, Request, workflow.approve_request,
        ),
        "reject_request": ToolSpec(
            "Program manager: reject a Pending request and leave funding unchanged.",
            RequestRef, Request, workflow.reject_request,
        ),
        "record_payment": ToolSpec(
            "Finance: record a full simulated payment for an Approved request once.",
            RequestRef, Request, workflow.record_payment,
        ),
        "get_request": ToolSpec(
            "Retrieve a request and its current status in your nonprofit.",
            RequestRef, Request, workflow.get_request,
        ),
        "list_requests": ToolSpec(
            "List requests and statuses in your nonprofit.", Input, Requests, workflow.list_requests
        ),
        "get_funding_summary": ToolSpec(
            "Read allocation, committed, paid and available funding in USD cents.",
            FundRef, FundingSummary, workflow.get_funding_summary,
        ),
    }
    server = Server("emergency-assistance")

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return [
            Tool(name=name, description=spec.description,
                 inputSchema=spec.input_model.model_json_schema(),
                 outputSchema=spec.output_model.model_json_schema())
            for name, spec in tools.items()
        ]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> dict | CallToolResult:
        spec = tools.get(name)
        if spec is None:
            return tool_error("INVALID_INPUT: Unknown tool.")
        try:
            inputs = spec.input_model.model_validate(arguments)
        except ValidationError as exc:
            issue = exc.errors(include_input=False, include_url=False)[0]
            field = ".".join(str(part) for part in issue["loc"]) or "arguments"
            return tool_error(f"INVALID_INPUT: {field}: {issue['msg']}")

        try:
            result = await asyncio.to_thread(spec.handler, **inputs.model_dump())
        except WorkflowError as exc:
            return tool_error(str(exc))
        except sqlite3.Error as exc:
            logger.error("Database operation failed (%s)", type(exc).__name__)
            return tool_error("STORAGE_ERROR: The database operation failed. Retry if appropriate.")
        return spec.output_model.model_validate(result).model_dump(mode="json")

    return server


def tool_error(message: str) -> CallToolResult:
    return CallToolResult(isError=True, content=[TextContent(type="text", text=message)])


async def serve(server: Server) -> None:
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    staff_id = os.environ.get("ASSISTANCE_STAFF_ID")
    if not staff_id:
        raise SystemExit("ASSISTANCE_STAFF_ID must select a fixture staff identity.")
    path = configured_path()
    try:
        staff = resolve_staff(path, staff_id)
    except sqlite3.Error:
        raise SystemExit("Cannot read the fixture database. Run the seed command first.") from None
    if staff is None:
        raise SystemExit("ASSISTANCE_STAFF_ID does not match a fixture staff identity.")

    asyncio.run(serve(build_server(Assistance(path, staff))))


if __name__ == "__main__":
    main()
