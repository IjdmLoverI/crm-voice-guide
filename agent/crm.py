"""Drives EspoCRM's contact form in a real browser tab.

Two rules hold everywhere in this file:

* An action is finished only when the page says so. Every value is read back from the page after
  it was entered, and a saved contact is reloaded from the server before it counts as saved.
* An action can be stopped at any moment. Long steps call a `checkpoint` between keystrokes and
  clicks; it raises `Interrupted` as soon as the visitor has said something new.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from playwright.async_api import Locator, Page, Request
from playwright.async_api import TimeoutError as PlaywrightTimeout

Checkpoint = Callable[[], Awaitable[None]]

OVERLAY = (Path(__file__).parent / "overlay.js").read_text(encoding="utf-8")
KEY_DELAY_MS = 45
MAX_TYPING_MS = 1600


class Interrupted(Exception):
    """The visitor spoke while an action was running."""


class CrmError(Exception):
    """The CRM did not do what was asked. The message is written for the model."""


async def _never() -> None:
    return None


@dataclass(frozen=True)
class Field:
    label: str
    cell: str
    selector: str


FIELDS: dict[str, Field] = {
    "first_name": Field("First name", "name", 'input[data-name="firstName"]'),
    "last_name": Field("Last name", "name", 'input[data-name="lastName"]'),
    "email": Field("Email", "emailAddress", "input.email-address"),
    "phone": Field("Phone", "phoneNumber", "input.phone-number"),
    "street": Field("Street", "address", 'textarea[data-name="addressStreet"]'),
    "city": Field("City", "address", 'input[data-name="addressCity"]'),
    "state": Field("State", "address", 'input[data-name="addressState"]'),
    "postal_code": Field("Postal code", "address", 'input[data-name="addressPostalCode"]'),
    "country": Field("Country", "address", 'input[data-name="addressCountry"]'),
    "description": Field("Description", "description", 'textarea[data-name="description"]'),
}


@dataclass
class Saved:
    url: str


@dataclass
class Rejected:
    problems: list[str]


@dataclass
class Duplicate:
    matches: list[str]


@dataclass
class Verification:
    url: str
    confirmed: dict[str, str] = field(default_factory=dict)
    wrong: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.wrong


class Crm:
    def __init__(self, page: Page, base_url: str) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")
        page.set_default_timeout(15_000)

    # --- moving around -------------------------------------------------------------------------

    async def sign_in(self, username: str = "", password: str = "") -> None:
        await self.page.add_init_script(OVERLAY)
        await self.page.goto(self.base_url + "/", wait_until="domcontentloaded", timeout=45_000)
        await self.page.locator("#btn-login").wait_for(timeout=45_000)
        if password:
            await self.page.fill("#field-userName", username)
            await self.page.fill("#field-password", password)
        await self.page.click("#btn-login")
        await self._menu("Contact").first.wait_for(timeout=45_000)

    async def open_contacts(self, checkpoint: Checkpoint = _never) -> None:
        await self._leave_form()
        await self._click(self._menu("Contact").first, checkpoint)
        await self._create_button().wait_for()

    async def open_new_contact(self, checkpoint: Checkpoint = _never) -> None:
        if not await self._create_button().is_visible():
            await self.open_contacts(checkpoint)
        await self._click(self._create_button(), checkpoint)
        await self._input("last_name").wait_for()

    async def edit_record(self, checkpoint: Checkpoint = _never) -> None:
        button = self.page.locator('.record button[data-name="edit"]').first
        if not await button.is_visible():
            raise CrmError("There is no saved contact on the screen to edit.")
        await self._click(button, checkpoint)
        await self._input("last_name").wait_for()

    async def discard(self, checkpoint: Checkpoint = _never) -> None:
        if not await self.is_editing():
            raise CrmError("There is no open form to discard.")
        await checkpoint()
        await self._leave_form()

    async def is_asking_about_duplicate(self) -> bool:
        return await self.page.locator('.modal.in button[data-name="save"]').is_visible()

    async def close_duplicate_warning(self) -> None:
        """Go back to the form behind the warning. The typed values stay."""
        await self.dismiss_duplicate()

    async def _leave_form(self) -> None:
        """Close an open form or dialog without saving."""
        await self.close_duplicate_warning()
        if not await self.is_editing():
            return
        cancel = self.page.locator(
            '.record button[data-name="cancel"], .record button[data-name="cancelEdit"]'
        )
        await cancel.locator("visible=true").first.click()
        await self._input("last_name").wait_for(state="hidden")

    # --- filling in the form -------------------------------------------------------------------

    async def is_editing(self) -> bool:
        return await self._input("last_name").is_visible()

    async def set_field(self, name: str, value: str, checkpoint: Checkpoint = _never) -> str:
        """Enter one value and return what the field holds afterwards, read from the page."""
        if name not in FIELDS:
            raise CrmError(f"The form has no field {name!r}. Known fields: {', '.join(FIELDS)}.")
        if not await self.is_editing():
            raise CrmError("No contact form is open.")

        value = " ".join(value.split()) if name != "description" else value.strip()
        target = self._input(name)
        before = await target.input_value()
        await checkpoint()
        await self._point_at(target)
        await target.click()
        try:
            if name == "phone":
                await self._paste_phone(target, value)
            else:
                await target.fill("")
                delay = min(KEY_DELAY_MS, MAX_TYPING_MS / max(len(value), 1))
                for char in value:
                    await checkpoint()
                    await target.press_sequentially(char, delay=delay)
            await checkpoint()
        except Interrupted:
            # Never leave half a word behind: the visitor could save it by accident.
            await target.fill(before)
            await target.blur()
            raise
        await target.blur()

        actual = await self.read_field(name)
        if not _same(name, actual, value):
            raise CrmError(
                f"The {FIELDS[name].label} field did not accept {value!r}. "
                f"It now holds {actual!r}."
            )
        return actual

    async def _paste_phone(self, target: Locator, value: str) -> None:
        """Enter a phone number in one go.

        The field silently swallows "+" and everything typed after it, key by key. Set as a whole,
        the same number is accepted and also switches the country code.
        """
        await target.fill("")
        if value:
            await target.fill(re.sub(r"[^\d+]", "", value))

    async def read_field(self, name: str) -> str:
        value = (await self._input(name).input_value()).strip()
        if name == "phone" and value and not value.startswith("+"):
            codes = self._cell(name).locator(".iti__selected-dial-code")
            code = (await codes.first.inner_text()).strip() if await codes.count() else ""
            value = f"{code} {value}".strip()
        return value

    async def read_form(self) -> dict[str, str]:
        """Every non-empty field as the page shows it now."""
        if not await self.is_editing():
            raise CrmError("No contact form is open.")
        values = {name: await self.read_field(name) for name in FIELDS}
        return {name: value for name, value in values.items() if value}

    # --- saving and checking -------------------------------------------------------------------

    async def save(self, checkpoint: Checkpoint = _never) -> Saved | Rejected | Duplicate:
        """Press Save and report what the CRM did. Stops only before the click, never after it."""
        if not await self.is_editing():
            raise CrmError("No contact form is open, so there is nothing to save.")
        button = self.page.locator('.record button[data-name="save"]').locator("visible=true").first
        return await self._submit(lambda: self._click(button, checkpoint))

    async def confirm_duplicate(self) -> Saved | Rejected | Duplicate:
        if not await self.is_asking_about_duplicate():
            raise CrmError("The CRM is not asking about a duplicate right now.")
        button = self.page.locator('.modal.in button[data-name="save"]')
        return await self._submit(lambda: self._click(button, _never))

    async def dismiss_duplicate(self) -> None:
        """Close the duplicate warning, if there is one, and go back to the filled-in form."""
        cancel = self.page.locator('.modal.in button[data-name="cancel"]')
        if await cancel.is_visible():
            await cancel.click()
            await cancel.wait_for(state="hidden")

    async def _submit(self, press: Callable[[], Awaitable[None]]) -> Saved | Rejected | Duplicate:
        # Error bubbles from an earlier attempt stay on the page for a while. Mark them, so that
        # only what this attempt produced counts.
        await self.page.evaluate(
            "() => document.querySelectorAll('.popover, .alert-danger')"
            ".forEach(e => e.setAttribute('data-guide-old', ''))"
        )
        writes = _Writes(self.page)
        try:
            await press()
            return await self._wait_for_outcome(writes)
        finally:
            writes.stop()

    async def _wait_for_outcome(self, writes: _Writes) -> Saved | Rejected | Duplicate:
        saved = self.page.locator('.record button[data-name="edit"]').locator("visible=true").first
        bubble = self.page.locator(".popover:not([data-guide-old])")
        alert = self.page.locator(".alert-danger:not([data-guide-old])")
        duplicate = self.page.locator('.modal.in button[data-name="save"]').first
        try:
            await saved.or_(bubble).or_(alert).or_(duplicate).first.wait_for(timeout=15_000)
        except PlaywrightTimeout:
            raise CrmError(
                "The CRM did not answer after Save was pressed. It is unknown whether the contact "
                "was saved, so do not say that it was."
            ) from None

        if await duplicate.is_visible():
            rows = await self.page.locator(".modal.in table tbody tr").all_inner_texts()
            return Duplicate([" ".join(row.split()) for row in rows if row.strip()])
        if await saved.is_visible():
            # After an edit the page looks saved before the server has the change. Leaving now would
            # cancel the request, so wait for the server's answer as well.
            await writes.settle()
            await self.page.wait_for_url(re.compile(r"#Contact/view/\w+"))
            return Saved(self.page.url)
        texts = await bubble.all_inner_texts() or await alert.all_inner_texts()
        return Rejected([" ".join(text.split()) for text in texts] or ["The CRM refused the form."])

    async def verify(self, expected: Mapping[str, str]) -> Verification:
        """Reload the record from the server and compare it with what was on the form."""
        result = Verification(url=self.page.url)
        await self.page.reload(wait_until="domcontentloaded")
        await self.page.locator('.record button[data-name="edit"]').first.wait_for(timeout=30_000)
        await self._point_at(self.page.locator('.cell[data-name="name"]').first)

        shown: dict[str, str] = {}
        for cell in {f.cell for f in FIELDS.values()}:
            text = self.page.locator(f'.cell[data-name="{cell}"] .field').first
            shown[cell] = (await text.inner_text()).strip() if await text.count() else ""

        full_name = " ".join(expected.get(n, "") for n in ("first_name", "last_name")).strip()
        for name, value in expected.items():
            text = shown[FIELDS[name].cell]
            if name in ("first_name", "last_name"):
                matches = _squash(text) == _squash(full_name)
            elif name == "phone":
                matches = _digits(text) == _digits(value)
            elif FIELDS[name].cell == "address":
                matches = _squash(value) in _squash(text)
            else:
                matches = _squash(text) == _squash(value)
            (result.confirmed if matches else result.wrong)[name] = value if matches else text
        return result

    # --- page helpers --------------------------------------------------------------------------

    def _menu(self, scope: str) -> Locator:
        return self.page.locator(f'#navbar a[href="#{scope}"]').locator("visible=true")

    def _create_button(self) -> Locator:
        return self.page.locator('.page-header a[href="#Contact/create"]').first

    def _cell(self, name: str) -> Locator:
        return self.page.locator(f'.record .cell[data-name="{FIELDS[name].cell}"]').first

    def _input(self, name: str) -> Locator:
        return self._cell(name).locator(FIELDS[name].selector).first

    async def _click(self, target: Locator, checkpoint: Checkpoint) -> None:
        await checkpoint()
        await self._point_at(target)
        await checkpoint()
        await target.click()

    async def _point_at(self, target: Locator) -> None:
        """Move the visible pointer to an element and outline it, so speech and screen agree."""
        await target.scroll_into_view_if_needed()
        await target.evaluate("element => window.__guide?.pointAt(element)")
        await self.page.wait_for_timeout(350)


class _Writes:
    """Follows the requests that change contacts, to know when the server has answered."""

    def __init__(self, page: Page) -> None:
        self._page = page
        self._open: set[Request] = set()
        self._failed: list[str] = []
        page.on("request", self._started)
        page.on("requestfinished", self._finished)
        page.on("requestfailed", self._broke)

    def stop(self) -> None:
        self._page.remove_listener("request", self._started)
        self._page.remove_listener("requestfinished", self._finished)
        self._page.remove_listener("requestfailed", self._broke)

    def _started(self, request: Request) -> None:
        if request.method in ("POST", "PUT", "PATCH") and "/api/v1/Contact" in request.url:
            self._open.add(request)

    def _finished(self, request: Request) -> None:
        self._open.discard(request)

    def _broke(self, request: Request) -> None:
        if request in self._open:
            self._open.discard(request)
            self._failed.append(request.failure or "the connection failed")

    async def settle(self) -> None:
        deadline = time.monotonic() + 15
        while self._open and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        if self._open or self._failed:
            raise CrmError(
                "The server did not confirm the change, so it is unknown whether it was saved. "
                "Do not say that it was."
            )


def _squash(text: str) -> str:
    return " ".join(text.split()).casefold()


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _same(name: str, actual: str, wanted: str) -> bool:
    if name != "phone":
        return _squash(actual) == _squash(wanted)
    got, want = _digits(actual), _digits(wanted)
    if not want:
        return not wanted.strip() and not got
    # "415 555 0132" is shown as "+1 415-555-0132": the CRM adds the selected country code.
    return got == want or (not wanted.strip().startswith("+") and got.endswith(want))
