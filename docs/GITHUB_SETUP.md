# Running free on GitHub Actions

Everything runs on GitHub's scheduler. There is no server to pay for. The state (SQLite database, captions, reports) is committed back to the repo, and videos are kept as 7-day run artifacts.

| Workflow | When (PKT) | What |
|---|---|---|
| Daily content | 07:41 every day | Research, two posts, two videos, then an issue "Approve today's posts" |
| Approve posts | when you comment on that issue | `POST IT` approves every unblocked post; `POST IT 1` / `POST IT 2` approves one. Only the repo owner's comments count |
| Publish approved posts | 12:31 and 20:31 | Publishes approved posts whose time has come. Nothing else is ever published |
| Weekly report | Monday 07:36 | Metrics + report as an issue |

## One-time setup
1. Create an empty **private** repo named `lawn-agency` on github.com (no README).
2. Install the Claude GitHub App on it (claude.ai/connect-github), so Claude can push the code.
3. Repo → Settings → Secrets and variables → Actions → New secret:
   - `ANTHROPIC_API_KEY` (required for live research; without it the daily run uses the last saved research)
   - Optional, for publishing: `META_PAGE_ACCESS_TOKEN`, `META_IG_USER_ID`, `META_FB_PAGE_ID`, `MEDIA_PUBLIC_BASE_URL`,
     `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`
4. Actions tab → "Daily content" → Run workflow, once, to test.

## Cost (estimates, checked 2026-12-21)
| Item | Basis | Monthly |
|---|---|---|
| GitHub Actions | ~10 runner-minutes/day on Linux 2-core at $0.006/min = ~$1.80, inside the $12 free allowance | $0 |
| Artifact storage | 2 videos/day x ~7 MB x 7 days ≈ 100 MB of the 500 MB free | $0 |
| Claude Haiku 5.5 | ~200k tokens/day at $0.10 / $0.50 per million (prompts kept under 100k) | ~$1 |
| Web searches | ~13/day at $10 per 1,000 | ~$4 |
| ElevenLabs | only when you approve a voiceover; Starter plan you already have | $0 extra |
| **Total** | | **about $4–6** |

Switch to better writing at any time: repo → Settings → Variables → `CLAUDE_MODEL` = `claude-sonnet-5-5` (about $25–35/month).
