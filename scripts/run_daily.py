"""CREATE DAILY CONTENT: python -m scripts.run_daily [YYYY-MM-DD] [--live]"""
import json
import sys
from datetime import date

from app.agents.daily_generator import run_daily

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    d = date.fromisoformat(args[0]) if args else date.today()
    pkg = run_daily(d, mode="live" if "--live" in sys.argv else None)
    print(json.dumps({k: pkg[k] for k in ("date", "posts", "sales_plan")}, indent=2, ensure_ascii=False))
