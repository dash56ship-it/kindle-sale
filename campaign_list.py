"""campaigns.txt（今やっているキャンペーンの一覧）を読み込む。collect.py と build.py で共通に使う"""
import os
from datetime import date, datetime, timedelta, timezone

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "campaigns.txt")


def load_campaigns():
    """今日やっているキャンペーンだけ返す（終了日を過ぎたものは返さない）"""
    today = datetime.now(timezone(timedelta(hours=9))).date()
    out = []
    try:
        with open(PATH, encoding="utf-8") as f:
            for line in f:
                if not line.strip() or line.startswith("#"):
                    continue
                parts = [p.strip() for p in line.split("|")] + ["", "", ""]
                name, key, end_s, node = parts[0], parts[1], parts[2], parts[3]
                if not name or not key:
                    continue
                end = date.fromisoformat(end_s) if end_s else None
                if end and end < today:
                    continue
                out.append({"name": name, "key": key, "node": node,
                            "end": f"{end.month}/{end.day}" if end else ""})
    except FileNotFoundError:
        pass
    return out
