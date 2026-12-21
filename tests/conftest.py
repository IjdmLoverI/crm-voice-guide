import os
import uuid

import pytest
from playwright.async_api import async_playwright

from crm import Crm

BASE_URL = os.environ.get("CRM_URL", "http://espocrm")


@pytest.fixture
async def page():
    assert "demo" not in BASE_URL, "The tests write records: never point them at the public demo."
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        page = await browser.new_page(viewport={"width": 1280, "height": 800})
        yield page
        await browser.close()


@pytest.fixture
async def crm(page):
    crm = Crm(page, BASE_URL)
    await crm.sign_in("admin", "devadmin")
    return crm


@pytest.fixture
def surname():
    """A name no other test has used, so the CRM never reports an accidental duplicate."""
    return "Test" + uuid.uuid4().hex[:8]
