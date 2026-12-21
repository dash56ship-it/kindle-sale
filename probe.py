"""調査用: 本についている分類名を表示する"""
import os

import requests

from test_one_book import API_URL, MARKETPLACE, env, get_token

asins = os.environ.get("ASINS", "").split()
token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
res = requests.post(API_URL, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                      "x-marketplace": MARKETPLACE}, json={
    "itemIds": asins[:10], "itemIdType": "ASIN", "marketplace": MARKETPLACE, "partnerTag": env("PARTNER_TAG"),
    "resources": ["itemInfo.title", "browseNodeInfo.browseNodes", "browseNodeInfo.browseNodes.ancestor"]}, timeout=30)
for it in (res.json().get("itemsResult") or {}).get("items") or []:
    print("■", ((it.get("itemInfo") or {}).get("title") or {}).get("displayValue"))
    for n in (it.get("browseNodeInfo") or {}).get("browseNodes") or []:
        chain, a = [n.get("displayName")], n.get("ancestor")
        while a:
            chain.append(a.get("displayName"))
            a = a.get("ancestor")
        if any(w in "".join(map(str, chain)) for w in ["マンガ", "コミック"]):
            print("   ", " < ".join(map(str, chain)))
