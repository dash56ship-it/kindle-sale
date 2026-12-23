"""priority.txt（先に見せるレーベル・推しの作者）を読み込む。collect.py と build.py で共通に使う"""
import os
import re
import unicodedata

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "priority.txt")


def norm(s):
    return re.sub(r"[\s・･]", "", unicodedata.normalize("NFKC", s or "")).lower()


def load():
    out, section = {"メイン": [], "推し": []}, None
    with open(PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("["):
                section = line.strip("[]")
            elif section in out:
                out[section].append(norm(line))
    return out


RULES = load()
LABEL = re.compile(r"[（(]([^（()）]*)[)）]")


def is_favorite(item):
    text = norm(item.get("title")) + "|" + "|".join(norm(a) for a in item.get("authors") or [])
    return any(w in text for w in RULES["推し"])


def is_main(item):
    """タイトルのカッコの中（レーベル名）で判定する。作品名に同じ言葉があっても反応しない"""
    labels = "|".join(norm(x) for x in LABEL.findall(item.get("title") or ""))
    return any(w in labels for w in RULES["メイン"])


def rank(item):
    """0 … 先に見せる / 1 … 後ろに回す"""
    return 0 if is_main(item) or is_favorite(item) else 1
