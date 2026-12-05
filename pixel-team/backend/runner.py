"""Owner API client for the separately confined project runner."""

from uuid import UUID

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

ACTION_ID = r"^[a-z][a-z0-9-]{0,31}$"
SOURCE_LIMIT = 16_000


class RunInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(pattern=ACTION_ID)
    request_id: UUID
    source: str | None = Field(default=None, max_length=SOURCE_LIMIT)


class RunnerClient:
    def __init__(self, socket, transport=None):
        self.socket = socket
        self.transport = transport

    @property
    def configured(self):
        return bool(self.socket or self.transport)

    async def request(self, method, project, suffix="", payload=None):
        if not self.configured:
            raise HTTPException(404, "Bu serverda runner ulanmagan")
        try:
            async with httpx.AsyncClient(
                base_url="http://runner",
                transport=self.transport or httpx.AsyncHTTPTransport(uds=self.socket),
                timeout=4,
                trust_env=False,
            ) as client:
                response = await client.request(
                    method,
                    f"/projects/{project}{suffix}",
                    **({"json": payload.model_dump(mode="json")} if payload else {}),
                )
        except httpx.HTTPError:
            raise HTTPException(503, "Runner hozir javob bermayapti") from None
        if response.status_code in {404, 409, 422}:
            detail = response.json().get("detail")
            raise HTTPException(response.status_code, detail)
        if not response.is_success:
            raise HTTPException(502, "Runner so‘rovni yakunlay olmadi")
        return response

    async def evidence(self, project, role):
        if not self.configured:
            return ""
        try:
            state = (await self.request("GET", project)).json()
        except HTTPException:
            return ""
        actions = ", ".join(a["id"] for a in state["actions"] if a["role"] == role)
        recent = "; ".join(
            f"{row['action']}: {row['status']}, exit {row['exit_code']}"
            for row in state["runs"][:4]
        )
        return f"Owner-approved runner actions for this role: {actions or 'none'}. Recent recorded runs: {recent or 'none'}."
