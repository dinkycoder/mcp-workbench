"""End to end over Streamable HTTP against a server on a free port."""

from __future__ import annotations

import pytest

from tests.e2e_helpers import exercise_server
from workbench.client import connect
from workbench.trace import TraceRecorder


@pytest.mark.anyio
async def test_http_list_and_call(http_server_url: str, recorder: TraceRecorder) -> None:
    async with connect("http", recorder, url=http_server_url) as client:
        await exercise_server(client)
