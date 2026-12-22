"""調査用: 分類「[マンガ] 200円以下タイトル」の中をレーベルで探すと、何が拾えるか"""
import os
import time

import requests

from test_one_book import MARKETPLACE, env, get_token

SEARCH = "https://creatorsapi.amazon/catalog/v1/searchItems"
NODE = "8129874051"
KW = os.environ.get("ASINS", "ジャンプコミックスDIGITAL") or "ジャンプコミックスDIGITAL"
token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
H = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "x-marketplace": MARKETPLACE}
for mode in ["分類あり", "分類なし（今のやり方：おすすめ順）"]:
    titles = []
    for page in range(1, 11):
        body = {"keywords": KW, "searchIndex": "KindleStore", "itemCount": 10, "itemPage": page,
                "minPrice": 100, "maxPrice": 33000, "sortBy": "Featured",
                "marketplace": MARKETPLACE, "partnerTag": env("PARTNER_TAG"),
                "resources": ["itemInfo.title", "offersV2.listings.price"]}
        if mode == "分類あり":
            body["browseNodeId"] = NODE
        r = requests.post(SEARCH, headers=H, json=body, timeout=30)
        time.sleep(1.2)
        items = ((r.json().get("searchResult") or {}).get("items")) or []
        if not items:
            break
        for it in items:
            t = ((it.get("itemInfo") or {}).get("title") or {}).get("displayValue", "")
            p = (((((it.get("offersV2") or {}).get("listings") or [{}])[0]).get("price") or {}).get("money") or {}).get("amount")
            titles.append((p, t))
    hit = [t for p, t in titles if "プラチナエンド" in t or "ショーハショーテン" in t]
    prices = sorted(p for p, _ in titles if p is not None)
    print(f"\n### {mode}: {len(titles)}冊  値段の分布 最小{prices[:1]} 中央{prices[len(prices)//2:len(prices)//2+1]} 最大{prices[-1:]}")
    print("   100円の本:", sum(1 for p in prices if p == 100), "冊 / 2作品のヒット:", len(hit), hit[:4])
