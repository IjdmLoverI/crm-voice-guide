"""What must happen even when something goes wrong at the end of a visit. Needs no EspoCRM."""

import asyncio
import gc
import weakref
from unittest.mock import AsyncMock

import pytest

from main import close_all
from tasks import spawn


async def test_a_background_task_survives_garbage_collection():
    finished = asyncio.Event()

    async def work():
        # Only the task itself holds this future, as with a reply nobody else is waiting for.
        future = asyncio.get_running_loop().create_future()
        asyncio.get_running_loop().call_later(0.05, lambda ref: ref() and ref().set_result(None), weakref.ref(future))
        await future
        finished.set()

    spawn(work())
    await asyncio.sleep(0)
    gc.collect()
    await asyncio.wait_for(finished.wait(), 1)


async def test_a_failed_background_task_is_logged(caplog):
    async def work():
        raise RuntimeError("no room")

    await asyncio.wait([spawn(work())])
    await asyncio.sleep(0)
    assert "a background task failed" in caplog.text


async def test_the_browser_closes_even_if_the_view_does_not():
    view, browser, playwright = AsyncMock(), AsyncMock(), AsyncMock()
    view.aclose.side_effect = RuntimeError("stream is gone")
    browser.close.side_effect = RuntimeError("already closed")
    with pytest.raises(RuntimeError):
        await close_all(view, browser, playwright)
    browser.close.assert_awaited_once()
    playwright.stop.assert_awaited_once()
