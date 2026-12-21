# Hosting

Two parts: the agent runs on LiveKit Cloud, the page on Vercel.

## Agent

The image has Python, the agent and headless Chromium, and does not run as root. One visitor needs about 0.5 GB on top of 0.7 GB for the idle agent.

```bash
# .env.deploy holds one line, ANTHROPIC_API_KEY=... LiveKit adds its own keys.
sh dev/lk.sh cloud auth
LK_DIR=agent sh dev/lk.sh --yes agent create --region eu-central --secrets-file ../.env.deploy
LK_DIR=agent sh dev/lk.sh agent status     # CPU and memory against their limits
LK_DIR=agent sh dev/lk.sh --yes agent deploy    # later versions
```

On the free plan the agent goes to sleep when nobody is there, and the first visitor waits 10 to 20 seconds more. The page says so.

## Page

A Vercel project with the root directory `web` and these variables:

| Variable | Meaning | Default |
| --- | --- | --- |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | the LiveKit project | required |
| `DEMO_CODE` | visitors need `?code=...` with this value | open to everyone |
| `MAX_VISITORS` | visitors at once | 3 |
| `MAX_VISITS_PER_DAY` | visits per UTC day; 0 closes the demo | 15 |

## What keeps strangers from running up a bill

| Limit | Where |
| --- | --- |
| Only the full link opens the demo | `DEMO_CODE` |
| 15 visits a day, exact even for a burst of clicks | `web/lib/rooms.js` |
| 3 visitors at once (approximate: LiveKit's list lags a few seconds) | `web/lib/rooms.js` |
| A visitor's ticket works for two minutes and cannot call a second guide | `web/lib/rooms.js` |
| 6 minutes, 60 turns, 500 characters per message | `agent/limits.py` |
| Nobody joins within 45 seconds: the session ends before any AI is used | `agent/main.py` |
| Speech stops when the month's free allowance is used up | LiveKit's free plan |
| **The hard stop: a monthly spend limit on a separate Claude workspace** | [Claude Console](https://platform.claude.com/spending/spend-limits) |
