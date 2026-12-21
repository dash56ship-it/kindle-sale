"""調査用: キャンペーンの分類名とIDを探す"""
import os
import time
from collections import Counter

import requests

from test_one_book import MARKETPLACE, env, get_token

SEARCH = "https://creatorsapi.amazon/catalog/v1/searchItems"
WORDS = [w for w in os.environ.get("ASINS", "読み納め 冬のビッグセール 冬電書 88円").split()]
token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
H = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "x-marketplace": MARKETPLACE}
found = Counter()
ids = {}
samples = {}
for kw in ["講談社コミックス", "週刊少年マガジンコミックス", "モーニングコミックス", "アフタヌーンコミックス", "デザートコミックス"]:
    for page in range(1, 6):
        body = {"keywords": kw, "searchIndex": "KindleStore", "itemCount": 10, "itemPage": page,
                "minPrice": 8800, "maxPrice": 8800, "sortBy": "Featured",
                "marketplace": MARKETPLACE, "partnerTag": env("PARTNER_TAG"),
                "resources": ["itemInfo.title", "offersV2.listings.price", "browseNodeInfo.browseNodes"]}
        r = requests.post(SEARCH, headers=H, json=body, timeout=30)
        time.sleep(1.2)
        items = ((r.json().get("searchResult") or {}).get("items")) or []
        if not items:
            break
        for it in items:
            for n in (it.get("browseNodeInfo") or {}).get("browseNodes") or []:
                name = n.get("displayName") or ""
                if any(w in name for w in WORDS) or "講談社" in name or "冬" in name:
                    found[name] += 1
                    ids[name] = n.get("id")
                    samples.setdefault(name, ((it.get("itemInfo") or {}).get("title") or {}).get("displayValue"))
print("見つかった分類:")
for name, c in found.most_common(40):
    print(f"  {c:>3}  {ids[name]}  {name}   例: {samples[name][:30]}")
