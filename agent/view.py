"""Streams the agent's browser tab into the room as a screen-share video track.

EspoCRM forbids being framed (X-Frame-Options: DENY), so the page cannot be embedded in ours.
Chromium runs next to the agent and the visitor sees its picture instead. Chrome's screencast
sends a frame only when something on the page changed, which keeps an idle page almost free.
"""

from __future__ import annotations

import asyncio
import base64
import io
import logging

from livekit import rtc
from PIL import Image
from playwright.async_api import CDPSession, Page

from tasks import spawn

logger = logging.getLogger("crm-guide.view")

TRACK_NAME = "browser"
MIN_FRAME_GAP = 1 / 12
REPEAT_AFTER = 1.0


class LiveView:
    def __init__(self, page: Page, width: int, height: int) -> None:
        self._page = page
        self._size = (width, height)
        self._source = rtc.VideoSource(width, height, is_screencast=True)
        self._cdp: CDPSession | None = None
        self._latest: rtc.VideoFrame | None = None
        self._changed = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    async def start(self, room: rtc.Room) -> None:
        track = rtc.LocalVideoTrack.create_video_track(TRACK_NAME, self._source)
        await room.local_participant.publish_track(
            track,
            rtc.TrackPublishOptions(
                source=rtc.TrackSource.SOURCE_SCREENSHARE,
                simulcast=False,
                video_encoding=rtc.VideoEncoding(max_framerate=12, max_bitrate=3_000_000),
            ),
        )
        self._cdp = await self._page.context.new_cdp_session(self._page)
        self._cdp.on("Page.screencastFrame", self._on_frame)
        width, height = self._size
        await self._cdp.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 80, "maxWidth": width, "maxHeight": height},
        )
        self._task = asyncio.create_task(self._pump(), name="live-view")

    async def aclose(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        await self._source.aclose()

    def _on_frame(self, event: dict) -> None:
        spawn(self._handle_frame(event))

    async def _handle_frame(self, event: dict) -> None:
        try:
            self._latest = await asyncio.to_thread(_decode, event["data"], self._size)
            self._changed.set()
            assert self._cdp is not None
            await self._cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})
        except Exception:
            # The tab closes while frames are in flight at the end of every session.
            logger.debug("dropped a screencast frame", exc_info=True)

    async def _pump(self) -> None:
        """Send new frames at a capped rate, and repeat the last one so late joiners see it."""
        while True:
            try:
                await asyncio.wait_for(self._changed.wait(), REPEAT_AFTER)
            except TimeoutError:
                pass
            self._changed.clear()
            if self._latest is not None:
                self._source.capture_frame(self._latest)
            await asyncio.sleep(MIN_FRAME_GAP)


def _decode(data: str, size: tuple[int, int]) -> rtc.VideoFrame:
    image = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGBA")
    if image.size != size:
        image = image.resize(size)
    frame = rtc.VideoFrame(*size, rtc.VideoBufferType.RGBA, image.tobytes())
    # Converted here, in the worker thread, so that the audio loop never waits for a picture.
    return frame.convert(rtc.VideoBufferType.I420)
