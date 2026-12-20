"""End to end over stdio: the client launches the server as a subprocess."""

from __future__ import annotations

import pytest

from tests.e2e_helpers import exercise_server
from workbench.client import connect
from workbench.trace import TraceRecorder


@pytest.mark.anyio
async def test_stdio_list_and_call(recorder: TraceRecorder) -> None:
    async with connect("stdio", recorder) as client:
        await exercise_server(client)
