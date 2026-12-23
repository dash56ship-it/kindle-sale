"""AmazonのCreators APIにつなぐための共通部分（鍵の読み込みとログイン）"""
import os
import sys

import requests

MARKETPLACE = "www.amazon.co.jp"
API_URL = "https://creatorsapi.amazon/catalog/v1/getItems"
TOKEN_ENDPOINTS = {
    "3.1": "https://api.amazon.com/auth/o2/token",    # 北米
    "3.2": "https://api.amazon.co.uk/auth/o2/token",  # ヨーロッパ
    "3.3": "https://api.amazon.co.jp/auth/o2/token",  # 日本・アジア
}


def env(name):
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"[エラー] {name} が設定されていません（GitHubのSecretsを確認してね）")
    return value


def get_token(client_id, client_secret, version):
    url = TOKEN_ENDPOINTS.get(version)
    if not url:
        sys.exit(f"[エラー] Version「{version}」の窓口が分かりません。"
                 f"対応しているのは {', '.join(TOKEN_ENDPOINTS)} です。")
    res = requests.post(url, json={
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "creatorsapi::default",
    }, timeout=30)
    if res.status_code != 200:
        sys.exit(f"[エラー] トークン取得に失敗 ({res.status_code}): {res.text[:500]}")
    return res.json()["access_token"]
