#!/bin/sh
# Turns docs/technical-notes.html into docs/technical-notes.pdf.
cd "$(dirname "$0")/.." && ROOT=$(pwd -W 2>/dev/null || pwd)
MSYS_NO_PATHCONV=1 exec docker run --rm --init --memory 1g -v "$ROOT/docs:/docs" crm-voice-guide-agent python -c "
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    page = p.chromium.launch().new_page()
    page.goto('file:///docs/technical-notes.html')
    page.pdf(path='/tmp/notes.pdf', prefer_css_page_size=True, print_background=True, tagged=True)
open('/docs/technical-notes.pdf', 'wb').write(open('/tmp/notes.pdf', 'rb').read())
"
