# AI Social Media & Organic Sales Agency

Status on 2026-12-21: all six agents plus the engagement and weekly analytics agents are built. 16 of 16 automated tests pass. Nothing has been published, uploaded or sent to customers, and no ElevenLabs credits have been spent.

## 1. Architecture

```mermaid
flowchart TD
    subgraph Schedule["Daily schedule (Asia/Karachi)"]
      S1[08:00 Trend research] --> S2[08:30 Competitors] --> S3[09:00 Customers] --> S4[09:30-10:00 Strategy + scripts] --> S5[11:00 Creative] --> S6[12:00 Approval package]
    end
    A1["Agent 1 Trend Researcher<br/>Claude + web search"]:::done
    A2["Agent 2 Competitor Intelligence"]:::done
    A3["Agent 3 Customer Psychology"]:::done
    A4["Agent 4 Content Strategist<br/>exactly 2 posts"]:::done
    G["Guardrails<br/>prices, stock, discounts,<br/>delivery promises, sample data"]:::done
    A5["Agent 5 Video Producer<br/>ElevenLabs + FFmpeg"]:::done
    D["Approval dashboard<br/>edit / request changes / POST IT"]:::done
    A6["Agent 6 Publisher<br/>Windsor.ai or Meta / YouTube / Pinterest APIs"]:::done
    A7["Analytics Agent<br/>weekly report"]:::done
    E["Engagement Agent<br/>comment triage + draft replies"]:::done
    DB[("PostgreSQL<br/>products, reports, posts,<br/>publications, inquiries,<br/>orders, metrics, audit log")]
    FS[("Content/YYYY-MM-DD/Post-N<br/>video, thumbnail, caption, hashtags")]
    A1 & A2 & A3 --> A4 --> G --> A5 --> D
    D -- "owner types POST IT" --> A6 --> A7
    A6 --> E
    A1 & A4 & A6 & A7 & E --- DB
    A5 --- FS
    classDef done fill:#d8f3dc,stroke:#2d6a4f
    classDef partial fill:#fff1c9,stroke:#b08900
    classDef todo fill:#eee,stroke:#999
```

All agents are built. Live publishing, comment reading and metrics need platform credentials (section 4); until then they return a clear 'not configured' error.

**Safety by design**
- Approval needs the exact phrase `POST IT`, a dashboard token, and zero blockers.
- Product posts are blocked automatically when the product is sample data, has no real photos, has no product link, is out of stock, or when the copy quotes a price that differs from the catalogue.
- Copy is scanned for discounts, delivery-time promises, unverifiable claims and engagement numbers.
- One publication row per post per platform (unique key), so a retry can never double-post.
- Re-running a day never overwrites an approved or published post.
- `AUTO_PUBLISH_ENABLED=false` until you authorise routine publishing.
- Secrets come only from environment variables. Every agent writes its own log file and every approval/edit goes to the audit log.

## 2. Agents: inputs and outputs

| Agent | Input | Output | Status |
|---|---|---|---|
| 1 Trend Researcher | date, brand settings; web search (live) or saved evidence (offline) | Daily Fashion Trend Report: 5 trends (each with source URL, date, evidence, verified flag, relevance, content opportunity, video concept), 5 colours, 5 prints, collections, outfits, hooks, formats, customer questions, seasonal interests, predictions, unavailable data | Built |
| 2 Competitor Intelligence | config/competitors.json (Khaadi, Sapphire, Gul Ahmed placeholders), public pages | Competitor report: observations by area with why it works, insights, gaps + our move, unavailable metrics | Built |
| 3 Customer Psychology | public evidence + our inquiries table | 3 personas, motivations, cited objections, content answers, 7-day inquiry summary | Built |
| 4 Content Strategist | reports from 1-3, brand, in-stock catalogue | Exactly 2 briefs (discovery + product), each with title, objective, audience, concept, hook, script, voiceover, scenes, on-screen text, caption, hashtags, CTA, time, platforms, expected action; plus organic sales plan | Built |
| 5 Video Producer | brief, product photos, logo, voice approval | `video.mp4` (1080x1920 H.264/AAC, ~35 s, Ken Burns motion, transitions, animated subtitles, logo end card, original synthesised music), `thumbnail.png`, `caption.txt`, `hashtags.txt`, `production.json` with ElevenLabs credit estimate. Voiceover only when approved | Built |
| 6 Publisher | approved post | Instagram Reels + Facebook Reels (Graph API v25.0), YouTube Shorts (Data API v3), Pinterest pin; per-platform captions; links only on confirmed success | Built (tested against mocked APIs) |
| Engagement | public comments | category, high-intent flag, drafted reply; sends only owner-approved public replies | Built |
| Analytics | publications, metrics, inquiries, orders | Weekly report (dashboard + markdown): totals, best/lowest post, top product, hook, time, question, posts driving inquiries and sales, 5 recommendations | Built |

## 3. Database schema (app/models.py)

| Table | Purpose | Key columns |
|---|---|---|
| products | verified catalogue | sku (unique), pieces, components, colors, price_pkr (null = unverified), stock, photos, product_url, is_sample, verified_by_owner |
| agent_runs | progress + cost per agent per day | agent, run_date, mode, status, error, input/output tokens |
| reports | trend / competitor / customer / weekly reports | kind + report_date unique, payload JSON |
| posts | the two daily posts | post_date + slot unique, full brief JSON, caption, hashtags, status, blockers, revision, approved_by/at |
| publications | one per post per platform | post_id + platform unique, platform_post_id, permalink, status, error |
| inquiries | comments / DMs | category, high_intent, draft_reply, reply_status |
| orders | real sales, to tie content to revenue | channel, product_sku, attributed_post_id, status (confirmed/delivered/returned), is_repeat |
| metric_snapshots | performance per publication | views, reach, likes, comments, shares, saves, avg watch, profile visits, link clicks (null = unavailable) |
| audit_logs | every approval, edit, run, publish attempt | actor, action, target, detail |

## 4. Integrations: what is real today

| Service | Use | Status checked 2026-12-21 | What it needs |
|---|---|---|---|
| Claude API (`claude-opus-5-5`) | research, strategy, scripts, comment triage | Code ready; needs `ANTHROPIC_API_KEY` | Claude Console account. Web search costs $10 per 1,000 searches plus tokens |
| Windsor.ai (social) | publish Reels/posts, read analytics | **Connected here:** Facebook Page "Noor Libaas" and Instagram `noorlibaas.official`. Supports Reels, video posts, comment replies. Not tested with a write yet | Your go-ahead per post. YouTube is **not** connected in Windsor |
| Meta Graph API (direct) | alternative to Windsor for IG/FB | Not set up | Professional IG account, Meta app with `instagram_content_publish` (Advanced access via App Review), Page Publishing Authorization if the Page needs it. Video must be at a public URL. 100 API posts per 24 h limit |
| YouTube Data API | Shorts upload | Not set up | Google Cloud project + OAuth consent. `videos.insert` has its own default bucket of 100 calls/day |
| Pinterest API | pins | Not set up | Business account + app approval |
| ElevenLabs | voiceovers | **Connected here:** Starter plan, 40,000 characters/month, 0 used, resets 21 Jan 2027 | Your OK before each generation |
| Canva | graphic templates | Connector available | Optional |
| Google Trends | trend signal | No official public API; use the web pages via search or a paid data provider | — |

## 5. Estimated monthly operating cost (USD)

Estimates, not quotes. Based on 2 posts/day, 30 days.

| Item | Basis | Estimate |
|---|---|---|
| Claude API, research agents (1-3) | ~3 runs/day x ~120k input + 8k output tokens on Opus 5.5 ($4 / $20 per M) + ~30 web searches/day | $40-70 |
| Claude API, strategy + comment triage | ~20-40k tokens/day | $5-15 |
| ElevenLabs | ~450 characters per 30 s voiceover x 60/month ≈ 27,000 characters | $0 extra on your current Starter plan (40,000/month); retakes eat the headroom |
| Server (FastAPI, worker, Redis) | small VPS | $10-25 |
| PostgreSQL | managed small tier, or same VPS | $0-15 |
| Video storage with public URLs | Cloudflare R2 / S3, ~5 GB | $1-3 |
| Windsor.ai | depends on your Windsor plan | check your plan |
| Meta / YouTube / Pinterest APIs | free | $0 |
| **Total** | | **about $60-130 per month + Windsor plan** |

Switching research agents to Claude Sonnet 5.5 ($2 / $10 per M) would roughly halve the Claude line.

## 6. Timeline

| Step | Work | Status |
|---|---|---|
| 1 | All agents, schema, dashboard, guardrails, video render, publisher adapters, schedule | Done |
| 2 | Load real catalogue, logo, colours; pick ElevenLabs voice; first approved voiceover | Needs your assets |
| 3 | Deploy to a server with API keys; first live research run at 08:00 PKT | Needs a server + keys |
| 4 | First POST IT posts through Windsor.ai (IG + FB) or Meta API; connect YouTube | Needs your approval |
| 5 | Two weeks of data, first real weekly report, tune times and formats | After launch |

## 7. Folder structure

```
lawn-agency/
  app/
    agents/  trend_researcher.py  competitor_analyst.py  customer_researcher.py
             content_strategist.py  video_producer.py  social_publisher.py
             engagement_agent.py  analytics_agent.py  daily_generator.py  guardrails.py  common.py  base.py
    creative/thumbnail.py        # 1080x1920 covers
    dashboard/main.py + templates/  # approvals, catalogue, audit log
    security/secrets.py audit.py
    llm.py  models.py  config.py
  config/brand_settings.json  publishing_schedule.json  competitors.json
  data/research_evidence/trends_2026-12-21.json  competitors_2026-12-21.json   # cited sources
  data/sample_products/sample_catalogue.json  # SAMPLE ONLY
  Content/2026-12-21/Post-1, Post-2, approval_package.json
  scripts/run_daily.py  scripts/cli.py   # daily / publish-due / engagement / metrics / weekly
  deploy/crontab                         # 08:00 PKT daily, Monday 08:00 weekly
  tests/test_workflow.py  tests/test_agents.py
```
