"""Entry point: one job is one visitor, one browser and one conversation."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

from livekit import rtc
from livekit.agents import (
    AgentServer,
    AgentSession,
    CloseEvent,
    ConversationItemAddedEvent,
    ErrorEvent,
    JobContext,
    UserStateChangedEvent,
    cli,
    inference,
    room_io,
)
from livekit.plugins import anthropic
from livekit.plugins.anthropic import llm as anthropic_llm
from playwright.async_api import Browser, Playwright, async_playwright

from crm import Crm
from guide import CrmGuide, GuideState
from languages import Language, from_metadata
from limits import JOIN_SECONDS, MAX_TURNS, SESSION_SECONDS, WARNING_SECONDS, accept_text
from tasks import spawn
from view import LiveView

logger = logging.getLogger("crm-guide")

CRM_URL = os.environ.get("CRM_URL", "https://demo.us.espocrm.com")
CRM_USERNAME = os.environ.get("CRM_USERNAME", "")
CRM_PASSWORD = os.environ.get("CRM_PASSWORD", "")
MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("CLAUDE_EFFORT", "low")
STT_MODEL = os.environ.get("STT_MODEL", "deepgram/nova-3")
TTS_MODEL = os.environ.get("TTS_MODEL", "cartesia/sonic-3.6")
WIDTH, HEIGHT = 1280, 800
Notify = Callable[[dict[str, Any]], Awaitable[None]]

# livekit-plugins-anthropic 1.9.6 knows that Claude 4.6 rejects a conversation ending with an
# assistant message, but not that the newer models do too. Without this, a reply that follows
# the guide's own words (the time warning, for example) fails with a 400.
anthropic_llm._NO_PREFILL_PATTERNS += ("claude-opus-5", "claude-sonnet-5", "claude-haiku-5")

# Chromium belongs to the job, so a visit needs about 500 MB more than a voice-only agent. One warm
# process is enough: the next one starts while the visitor hears the greeting.
# Starting a browser is a short burst of CPU that must not turn the next visitor away, so the agent
# calls itself full later than the default of 0.7. The page already limits visitors at once.
server = AgentServer(num_idle_processes=1, job_memory_warn_mb=1500, load_threshold=0.9)


def build_llm() -> anthropic.LLM:
    return anthropic.LLM(
        model=MODEL,
        effort=EFFORT,  # type: ignore[arg-type]
        caching="ephemeral",
        # Thinking counts towards the limit, so the plugin's default of 1024 could cut a reply off.
        max_tokens=4096,
    )


def build_session(state: GuideState, language: Language) -> AgentSession[GuideState]:
    return AgentSession(
        llm=build_llm(),
        stt=inference.STT(model=STT_MODEL, language=language.code),
        tts=inference.TTS(model=TTS_MODEL, language=language.code),
        userdata=state,
        max_tool_steps=8,
    )


def track_visitor(session: AgentSession[GuideState]) -> None:
    """Tell the tools when the visitor speaks: for the save gate and for pausing the typing."""

    @session.on("conversation_item_added")
    def _on_item(event: ConversationItemAddedEvent) -> None:
        if getattr(event.item, "role", None) == "user":
            session.userdata.gate.user_spoke()

    @session.on("user_state_changed")
    def _on_state(event: UserStateChangedEvent) -> None:
        if event.old_state == "speaking":
            session.userdata.visitor_quiet_since = time.monotonic()


async def on_text(session: AgentSession[GuideState], event: room_io.TextInputEvent) -> None:
    if accept_text(event.text) is None:
        logger.warning("ignored a message of %d characters", len(event.text))
        return
    await room_io.TextInputOptions().text_input_cb(session, event)


@server.rtc_session(agent_name="crm-guide")
async def visit(ctx: JobContext) -> None:
    await ctx.connect()

    async def notify(event: dict[str, Any]) -> None:
        try:
            await ctx.room.local_participant.publish_data(json.dumps(event), topic="guide")
        except rtc.PublishDataError:
            logger.info("nobody is left to tell about %r", event["type"])

    try:
        await start_visit(ctx, notify)
    except Exception:
        # Without this the visitor would keep looking at a page that never answers.
        logger.exception("the session could not start")
        message = "The guide could not open EspoCRM. Please try again in a minute."
        await _end(ctx, notify, message)


async def start_visit(ctx: JobContext, notify: Notify) -> None:
    began = time.monotonic()

    def reached(step: str) -> None:
        logger.info("%s after %.1fs", step, time.monotonic() - began)

    playwright = await async_playwright().start()
    browser = await playwright.chromium.launch(args=["--disable-dev-shm-usage"])
    view: LiveView | None = None
    timer: asyncio.Task[None] | None = None

    async def clean_up() -> None:
        if timer:
            timer.cancel()
        await close_all(view, browser, playwright)

    ctx.add_shutdown_callback(clean_up)
    page = await browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
    reached("browser started")

    # The room is opened before the visitor arrives. If nobody comes, nothing may cost money.
    async with asyncio.timeout(JOIN_SECONDS):
        await ctx.wait_for_participant()
    reached("visitor joined")

    view = LiveView(page, WIDTH, HEIGHT)
    crm = Crm(page, CRM_URL)
    state = GuideState(crm=crm, notify=notify)
    language = from_metadata(ctx.job.metadata)
    session = build_session(state, language)
    track_visitor(session)

    @session.on("conversation_item_added")
    def _on_turn(_: ConversationItemAddedEvent) -> None:
        if state.gate.user_turns >= MAX_TURNS and not state.ending:
            state.ending = True
            spawn(_end(ctx, notify, "This session has reached its limit."))

    @session.on("close")
    def _on_close(_: CloseEvent) -> None:
        # The visitor left. The room would stay open a little longer, with the guide and its browser
        # in it, and the same ticket would open the door again.
        if not state.ending:
            state.ending = True
            spawn(_leave(ctx, "the visitor left"))

    @session.on("error")
    def _on_error(event: ErrorEvent) -> None:
        logger.error("session error from %s: %s", type(event.source).__name__, event.error)
        if not getattr(event.error, "recoverable", False):
            message = "A speech or AI service stopped answering. Please start a new session."
            spawn(notify({"type": "error", "message": message}))

    # The greeting covers the seconds EspoCRM needs to open. Until then the lock keeps the tools
    # waiting, so a visitor who answers at once is not met by a half-loaded page.
    async with state.lock:
        # The page promises that voices are used to run the demo, so nothing is recorded.
        await asyncio.gather(
            session.start(
                agent=CrmGuide(language),
                room=ctx.room,
                record=False,
                room_options=room_io.RoomOptions(
                    text_input=room_io.TextInputOptions(text_input_cb=on_text)
                ),
            ),
            view.start(ctx.room),
        )
        reached("session started")
        if state.ending:
            return  # The visitor left while everything was starting.
        await notify({"type": "started", "seconds": SESSION_SECONDS})
        session.say(language.greeting)
        timer = asyncio.create_task(_end_on_time(ctx, session), name="session-timer")
        await crm.sign_in(CRM_USERNAME, CRM_PASSWORD)
        reached("CRM ready")


async def close_all(view: LiveView | None, browser: Browser, playwright: Playwright) -> None:
    try:
        if view:
            await view.aclose()
    finally:
        try:
            await browser.close()
        finally:
            await playwright.stop()


async def _end_on_time(ctx: JobContext, session: AgentSession[GuideState]) -> None:
    await asyncio.sleep(SESSION_SECONDS - WARNING_SECONDS)
    session.generate_reply(
        instructions="Tell the visitor in one sentence that this demo ends in about 45 seconds."
    )
    await asyncio.sleep(WARNING_SECONDS)
    session.userdata.ending = True
    await _end(ctx, session.userdata.notify, "The time for this session is up.")


async def _end(ctx: JobContext, notify: Notify, message: str) -> None:
    await notify({"type": "error", "message": message})
    await asyncio.sleep(1)
    await _leave(ctx, message)


def warm_up() -> None:
    """Start and close Chromium once, next to the agent.

    The first start reads a few hundred megabytes from disk. After the agent has been asleep that
    wait would fall on the first visitor, so it begins as soon as the agent does.
    """
    code = (
        "from playwright.sync_api import sync_playwright as p\n"
        "with p() as playwright: playwright.chromium.launch().close()"
    )
    subprocess.Popen([sys.executable, "-c", code], stderr=subprocess.DEVNULL)


async def _leave(ctx: JobContext, reason: str) -> None:
    await ctx.delete_room()
    ctx.shutdown(reason)


if __name__ == "__main__":
    if sys.argv[1:2] == ["start"]:
        warm_up()
    cli.run_app(server)
