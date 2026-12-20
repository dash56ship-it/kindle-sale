"""検索条件の組み合わせを試して、何件取れるか比べる（調査用）"""
import json
import time

import requests

from test_one_book import MARKETPLACE, env, get_token

URL = "https://creatorsapi.amazon/catalog/v1/searchItems"
token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
tag = env("PARTNER_TAG")

CASES = [
    {"keywords": "コミック"},
    {"keywords": "コミック", "browseNodeId": "2293143051"},
    {"keywords": "コミック", "browseNodeId": "2278488051"},
    {"keywords": "コミック", "minSavingPercent": 30},
    {"keywords": "コミック", "maxPrice": 110},
    {"keywords": "ジャンプコミックスDIGITAL"},
    {"keywords": "ジャンプコミックスDIGITAL", "minSavingPercent": 50},
    {"keywords": "ジャンプコミックスDIGITAL", "browseNodeId": "2293143051"},
    {"keywords": "ジャンプコミックスDIGITAL", "sortBy": "Price:LowToHigh"},
    {"keywords": "ジャンプコミックスDIGITAL", "itemPage": 10},
]

for c in CASES:
    body = {"searchIndex": "KindleStore", "itemCount": 10, "marketplace": MARKETPLACE,
            "partnerTag": tag, "resources": ["itemInfo.title", "offersV2.listings.price"], **c}
    r = requests.post(URL, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                    "x-marketplace": MARKETPLACE}, json=body, timeout=30)
    d = r.json()
    items = (d.get("searchResult") or {}).get("items") or []
    total = (d.get("searchResult") or {}).get("totalResultCount")
    prices = []
    for it in items:
        ls = ((it.get("offersV2") or {}).get("listings")) or []
        p = (((ls[0].get("price") or {}).get("money") or {}).get("amount")) if ls else None
        prices.append(p)
    print(f"{json.dumps(c, ensure_ascii=False)} -> status {r.status_code}, 総数 {total}, {len(items)}件, 値段 {prices}")
    if r.status_code != 200 or not items:
        print("   ", json.dumps(d, ensure_ascii=False)[:300])
    time.sleep(1.2)
