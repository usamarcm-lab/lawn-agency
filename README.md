# Lawn Agency: AI social media system

See `docs/ARCHITECTURE.md` for the design and `docs/GITHUB_SETUP.md` to run it free on GitHub Actions (about $4–6/month in API costs).

## Run it
```bash
pip install -r requirements.txt
cp .env.example .env          # fill in keys; AGENT_MODE=offline needs none
python -m scripts.cli daily --date 2026-12-21   # CREATE DAILY CONTENT (offline: research files, rule-based drafts, real MP4s)
python -m scripts.cli daily --live              # live research with Claude + web search (needs ANTHROPIC_API_KEY)
python -m scripts.cli daily --voiceover-approved  # also spends ElevenLabs credits (~450 per video); only after the owner agrees
python -m scripts.cli weekly                    # CREATE WEEKLY REPORT
crontab deploy/crontab                          # schedule daily 08:00 PKT and Monday 08:00 PKT
uvicorn app.dashboard.main:app --port 8000      # approval dashboard at http://localhost:8000
pytest -q                                       # 16 tests (~3 min, renders videos)
```
Offline mode builds the trend report only from the saved, cited evidence file and drafts posts with rules, so it costs nothing. Live mode researches the web each morning.

Nothing in this project publishes on its own. Approval needs `POST IT` in the dashboard and a post with no blockers.
