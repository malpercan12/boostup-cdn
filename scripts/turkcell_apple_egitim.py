#!/usr/bin/env python3
"""Turkcell Pasaj - Apple Egitim (ogrenci/ogretmen) indirimli bilgisayarlar.

Kaynak: Turkcell Apple XML feed'i (g:apple_price = "Ogrenci ve Ogretmene" fiyati).
Cikti : turkcell/pasaj-apple-egitim.json -> Insider App Template 3534 (A/B varyantlari) okur.
Kullanim: python3 scripts/turkcell_apple_egitim.py [FEED_URL] [CIKTI_JSON]
Secim : stokta, satici Turkcell Satis A.S., Dizustu/Masaustu Bilgisayarlar,
        0 < apple_price < sale_price; renk varyantlari tekillestirilir (en yuksek indirim, esitse en cok stok);
        en fazla 10.
Siralama: PRODUCT_ORDER doluysa yalnizca o Model Id'ler, listedeki sirayla yayinlanir (stokta olmayan atlanir).
        PRODUCT_ORDER bossa TL indirime gore azalan; aile basina en fazla 2 (neo/air/pro/imac/mini/studio).
"""
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

FEED = "https://www.turkcell.com.tr/datafeed/CUSTOMFEED/appletemmuzfeed.xml"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "turkcell", "pasaj-apple-egitim.json")
SELLER = "Turkcell Satış A.Ş."
CATS = ("Dizüstü Bilgisayarlar", "Masaüstü Bilgisayarlar")
MAX_ITEMS, MAX_PER_FAMILY = 10, 2
# Pasaj ekibinin (Sude, 30.12.2026) ilettigi urunler ve gosterim sirasi: g:id'nin ilk kismi = Model Id.
PRODUCT_ORDER = (
    "1179810",  # MacBook Neo A18 Pro 13 8GB 256GB
    "1179809",  # MacBook Neo A18 Pro 13 Touch ID 8GB 512GB
    "1179808",  # MacBook Air 13 M5 10C CPU 8C GPU 16GB 512GB
    "1181649",  # Mac Mini M6 12C CPU 12C GPU 16GB 256GB
    "1179806",  # MacBook Air 13 M5 10C CPU 10C GPU 16GB 1TB
    "1179783",  # MacBook Air 15 M5 10C CPU 10C GPU 16GB 512GB
    "1179807",  # MacBook Air 13 M5 10C CPU 10C GPU 24GB 1TB
)
REFRESH_HOURS = 6  # urunler/fiyatlar ayniysa dosya en gec bu surede bir tazelenir (gereksiz commit olmasin)


def g(item, tag):
    # Namespace'ten bagimsiz: g: on eki http/https veya hic tanimlanmamis olabilir.
    for el in item:
        if el.tag.rsplit("}", 1)[-1].split(":")[-1] == tag:
            return (el.text or "").strip()
    return ""


def money(v):
    m = re.search(r"[\d.]+", v or "")
    try:
        return float(m.group(0)) if m else 0.0
    except ValueError:
        return 0.0


def family(title):
    t = title.lower()
    for k in ("neo", "air", "imac", "mini", "studio", "pro"):  # "Mac Mini M5 Pro" -> mini
        if k in t:
            return k
    return "other"


def unchanged(out_path, products):
    try:
        with open(out_path, encoding="utf-8") as f:
            old = json.load(f)
        at = datetime.strptime(old.get("generatedAt", ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - at).total_seconds()
        return old.get("products") == products and 0 <= age < REFRESH_HOURS * 3600
    except (OSError, ValueError, TypeError):
        return False


def main():
    feed = sys.argv[1] if len(sys.argv) > 1 else FEED
    out_path = sys.argv[2] if len(sys.argv) > 2 else OUT
    req = urllib.request.Request(feed, headers={"User-Agent": "Mozilla/5.0 (boostup-cdn feed bot)"})
    raw = urllib.request.urlopen(req, timeout=60).read()
    root = ET.fromstring(raw)
    best = {}
    for it in root.iter("item"):
        title = g(it, "title")
        ptype = g(it, "product_type")
        if not title or not any(c in ptype for c in CATS):
            continue
        if g(it, "availability") != "in stock" or money(g(it, "stock_amount")) <= 0:
            continue
        if g(it, "seller") != SELLER:
            continue
        price, edu = money(g(it, "sale_price")) or money(g(it, "price")), money(g(it, "apple_price"))
        if not (0 < edu < price):
            continue
        link, img = g(it, "link"), g(it, "image_link")
        if not link.startswith("https://") or not img.startswith("https://"):
            continue
        color = g(it, "color")
        model = title[: -len(color)].strip() if color and title.endswith(color) else title
        p = {"id": g(it, "id"), "name": title, "img": img, "url": link,
             "price": int(round(price)), "edu": int(round(edu)), "disc": int(round(price - edu)),
             "pct": int(round((price - edu) / price * 100)), "family": family(title),
             "stock": money(g(it, "stock_amount"))}
        cur = best.get(model)
        if cur is None or (p["disc"], p["stock"]) > (cur["disc"], cur["stock"]):
            best[model] = p
    keys = ("id", "name", "img", "url", "price", "edu", "disc", "pct")
    out, per = [], {}
    if PRODUCT_ORDER:
        by_model = {}
        for p in best.values():
            by_model.setdefault(p["id"].split("-")[0], p)
        for mid in PRODUCT_ORDER:
            if mid in by_model:
                out.append({k: by_model[mid][k] for k in keys})
            else:
                print("Listede ama su an gosterilemiyor (stok/egitim fiyati yok):", mid, file=sys.stderr)
        out = out[:MAX_ITEMS]
    else:
        for p in sorted(best.values(), key=lambda x: (-x["disc"], -x["pct"], x["price"])):
            if per.get(p["family"], 0) >= MAX_PER_FAMILY:
                continue
            per[p["family"]] = per.get(p["family"], 0) + 1
            out.append({k: p[k] for k in keys})
            if len(out) >= MAX_ITEMS:
                break
    if not out:
        print("Uygun urun yok; mevcut dosya korunuyor.", file=sys.stderr)
        return 1
    if unchanged(out_path, out):
        print("Urun/fiyat degisikligi yok; dosya ayni birakildi.")
        return 0
    data = {"generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "turkcell-apple-xml:g:apple_price", "count": len(out), "products": out}
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("Yazildi:", out_path, len(out), "urun")
    return 0


if __name__ == "__main__":
    sys.exit(main())
