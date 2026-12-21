"""調査用: キャンペーンの分類で検索できるか試す"""
import json
import time

import requests

from test_one_book import API_URL, MARKETPLACE, env, get_token

SEARCH = "https://creatorsapi.amazon/catalog/v1/searchItems"
token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
tag = env("PARTNER_TAG")
H = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "x-marketplace": MARKETPLACE}

# 1) ある本の分類（ID付き）を全部見る
r = requests.post(API_URL, headers=H, json={"itemIds": ["B00VJWEB8U", "B0G6JYD3N6"], "itemIdType": "ASIN",
    "marketplace": MARKETPLACE, "partnerTag": tag,
    "resources": ["itemInfo.title", "browseNodeInfo.browseNodes", "browseNodeInfo.browseNodes.ancestor"]}, timeout=30)
nodes = {}
for it in (r.json().get("itemsResult") or {}).get("items") or []:
    for n in (it.get("browseNodeInfo") or {}).get("browseNodes") or []:
        nodes[n.get("id")] = n.get("displayName")
        anc = n.get("ancestor")
        while anc:
            nodes[anc.get("id")] = anc.get("displayName")
            anc = anc.get("ancestor")
print("分類の数:", len(nodes))
for k, v in list(nodes.items())[:200]:
    print(f"  {k}  {v}")
time.sleep(1.2)

# 2) 分類IDで検索できるか（キーワードあり／なし）
def search(**kw):
    body = {"searchIndex": "KindleStore", "itemCount": 10, "marketplace": MARKETPLACE, "partnerTag": tag,
            "resources": ["itemInfo.title", "offersV2.listings.price", "offersV2.listings.loyaltyPoints",
                          "browseNodeInfo.browseNodes"], **kw}
    r = requests.post(SEARCH, headers=H, json=body, timeout=30)
    d = r.json()
    items = (d.get("searchResult") or {}).get("items") or []
    out = []
    for it in items:
        l = ((it.get("offersV2") or {}).get("listings") or [{}])[0]
        p = ((l.get("price") or {}).get("money") or {}).get("amount")
        pt = (l.get("loyaltyPoints") or {}).get("points")
        has = any(n.get("id") == kw.get("browseNodeId") for n in (it.get("browseNodeInfo") or {}).get("browseNodes") or [])
        out.append(f"{p}円/{pt}pt{'✓' if has else ''} {((it.get('itemInfo') or {}).get('title') or {}).get('displayValue','')[:20]}")
    print(f"\n{json.dumps(kw, ensure_ascii=False)} -> {r.status_code} 総数{(d.get('searchResult') or {}).get('totalResultCount')}")
    print("   ", out if items else json.dumps(d, ensure_ascii=False)[:300])
    time.sleep(1.2)

camp = [k for k, v in nodes.items() if v and ("冬の読書応援" in v or "ポイント" in v or "還元" in v)][:3]
for nid in camp:
    print("\n### 分類:", nid, nodes[nid])
    search(browseNodeId=nid)
    search(browseNodeId=nid, keywords="コミック")
search(keywords="コミック", minPrice=50000)
search(keywords="ポイント還元")
