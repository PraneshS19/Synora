"""Propagate client disconnects to owned inference requests without killing servers."""

import asyncio
import threading
from collections.abc import Callable
from typing import TypeVar

from fastapi import HTTPException, Request

Result = TypeVar("Result")


async def run_cancellable(request: Request, operation: Callable[[threading.Event], Result]) -> Result:
    cancelled = threading.Event()
    task = asyncio.create_task(asyncio.to_thread(operation, cancelled))

    def consume_result(completed):
        if not completed.cancelled():
            completed.exception()

    try:
        while not task.done():
            if await request.is_disconnected():
                cancelled.set()
                task.add_done_callback(consume_result)
                raise HTTPException(status_code=499, detail="Request cancelled.")
            await asyncio.sleep(0.05)
        return await task
    except asyncio.CancelledError:
        cancelled.set()
        task.add_done_callback(consume_result)
        raise
