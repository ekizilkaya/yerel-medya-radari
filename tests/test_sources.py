"""Kaynak listesi ve tarayıcı testleri (ağa çıkmaz). Çalıştırma: python tests/test_sources.py"""

import asyncio
import csv
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import httpx  # noqa: E402

from radar.cities import CITY_NAMES, canon_city  # noqa: E402
from radar.paths import DATA  # noqa: E402
from radar.scraper import discover, extract_headlines, fetch_source  # noqa: E402
from radar.sources import Source, apply_current_cities  # noqa: E402
from update_sources import drop_removed, read_review  # noqa: E402

RSS = ("<?xml version='1.0'?><rss version='2.0'><channel>" + "".join(
    f"<item><title>Belediye meclisi {i}. kez toplandı</title><link>https://ornek.com/haber/{i}</link></item>"
    for i in range(5)) + "</channel></rss>").encode("utf-8")


def _run(handler, job):
    async def go():
        calls = []

        def wrapped(req):
            calls.append(str(req.url))
            return handler(req)

        async with httpx.AsyncClient(transport=httpx.MockTransport(wrapped)) as client:
            return await job(client), calls
    return asyncio.run(go())


def _seed_rows():
    with open(DATA / "seed_sources.csv", encoding="utf-8") as f:
        return list(csv.reader(l for l in f if l.strip() and not l.startswith("#")))


def test_seed_list_is_clean():
    rows = _seed_rows()
    assert all(len(r) == 2 for r in rows)
    assert {canon_city(c) for c, _ in rows} == set(CITY_NAMES)
    assert not [d for d, n in Counter(d for _, d in rows).items() if n > 1]
    assert not [c for c, _ in rows if re.search("[ÄÅÃ]", c)]


def test_review_sites_are_marked_not_removed():
    review, seed = read_review(DATA / "kontrol_listesi.csv"), {d for _, d in _seed_rows()}
    assert all(review.values())
    assert "gazetetrakya.com" in review and "gazetetrakya.com" in seed


def test_denied_home_uses_rss():
    def handler(req):
        return httpx.Response(200, content=RSS) if req.url.path == "/feed" else httpx.Response(403)
    src = Source("ornek.com", "Bolu")
    (_, n), _ = _run(handler, lambda c: discover(c, src))
    assert (n, src.status, src.method, src.feed, src.reason) == (5, "ok", "rss", "https://ornek.com/feed", "")


def test_denied_everywhere_is_marked_and_not_hammered():
    src = Source("ornek.com", "Bolu", feed="https://ornek.com/eski-rss", method="rss", status="ok")
    (_, n), calls = _run(lambda req: httpx.Response(403), lambda c: discover(c, src))
    assert (n, src.status, src.reason, src.usable) == (0, "erisilemedi", "erişim reddedildi (403)", False)
    assert len(calls) == 6          # 3 ana sayfa biçimi + art arda 3 RSS reddi


def test_daily_scan_separates_denied_from_error():
    src = Source("ornek.com", "Bolu", base="https://ornek.com", feed="https://ornek.com/rss", method="rss")
    (res, _) = _run(lambda req: httpx.Response(403), lambda c: fetch_source(c, src))
    assert res == ([], "erisilemedi")
    (res, _) = _run(lambda req: httpx.Response(500), lambda c: fetch_source(c, src))
    assert res == ([], "hata")


def test_hidden_ads_are_ignored_but_lazy_content_is_kept():
    html = """<body>
      <div style="position:absolute; left:-9999px"><a href="/en-iyi-firsat-sayfalari-2027">Kaçırılmayacak büyük fırsat sayfaları listesi</a></div>
      <p style="display: none"><a href="/canli-bahis-giris-adresleri">Canlı bahis siteleri için adres listesi burada</a></p>
      <main style="opacity:0"><a href="/haber/yasa-disi-bahis-operasyonu">Yasa dışı bahis operasyonunda 12 kişi yakalandı</a></main>
      <div style="font-size:0.9em; left:-10px"><a href="/haber/adiyamanda-yeni-okul-acildi">Adıyaman'da yeni okul törenle hizmete açıldı</a></div>
    </body>""".encode("utf-8")
    assert [x["title"] for x in extract_headlines(html, "https://ornek.com")] == \
        ["Yasa dışı bahis operasyonunda 12 kişi yakalandı", "Adıyaman'da yeni okul törenle hizmete açıldı"]


def test_old_records_follow_current_city():
    recs = [{"s": "medyagazete.com", "c": "Kilis"}, {"s": "haksozhaber.net", "c": "Şırnak"},
            {"s": "listede-olmayan-site.com", "c": "Van"}, {"s": "adanapost.com", "c": "Adana"}]
    assert apply_current_cities(recs) == 2
    assert [r["c"] for r in recs] == ["Osmaniye", "", "Van", "Adana"]


def test_removed_csv_rows_leave_sources():
    existing = {"silinen.com": Source("silinen.com", "Iğdır", origin=["seed"]),
                "bikte-var.com": Source("bikte-var.com", "Ankara", origin=["seed", "bik-ilan"]),
                "duran.com": Source("duran.com", "Van", origin=["seed"]),
                "yalniz-bik.com": Source("yalniz-bik.com", "Van", origin=["bik-reklam"])}
    assert drop_removed(existing, {"seed": {"duran.com"}, "manuel": set()}) == ["silinen.com"]
    assert {d: s.origin for d, s in existing.items()} == {
        "bikte-var.com": ["bik-ilan"], "duran.com": ["seed"], "yalniz-bik.com": ["bik-reklam"]}


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for name, fn in tests:
        fn()
        print("ok  ", name)
    print(len(tests), "test geçti")
