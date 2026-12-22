"""調査用: ジャンル（少年マンガなど）の分類IDを調べる"""
import os

import requests

from test_one_book import API_URL, MARKETPLACE, env, get_token

asins = os.environ.get("ASINS", "").split()
token = get_token(env("CREATORS_CLIENT_ID"), env("CREATORS_CLIENT_SECRET"), env("CREATORS_VERSION"))
res = requests.post(API_URL, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                      "x-marketplace": MARKETPLACE}, json={
    "itemIds": asins[:10], "itemIdType": "ASIN", "marketplace": MARKETPLACE, "partnerTag": env("PARTNER_TAG"),
    "resources": ["browseNodeInfo.browseNodes", "browseNodeInfo.browseNodes.ancestor"]}, timeout=30)
ids = {}
for it in (res.json().get("itemsResult") or {}).get("items") or []:
    for n in (it.get("browseNodeInfo") or {}).get("browseNodes") or []:
        a = n
        while a:
            if a.get("displayName") in ("少年マンガ", "青年マンガ", "少女マンガ", "女性マンガ", "マンガ"):
                ids[a["displayName"]] = a.get("id")
            a = a.get("ancestor")
print("ジャンルID:", ids)
