"""Kaynak listesi (data/sources.json) — okuma, yazma, özetleme."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from functools import lru_cache

from .paths import SOURCES_FILE, read_json, today_tr, write_json


# Ülke geneline yayın yapan; "yerel medya" taramasına girmemesi gereken siteler
NATIONAL = set("""
hurriyet.com.tr milliyet.com.tr sabah.com.tr sozcu.com.tr cumhuriyet.com.tr haberturk.com ntv.com.tr
cnnturk.com trthaber.com aa.com.tr iha.com.tr dha.com.tr ensonhaber.com yenisafak.com star.com.tr
aksam.com.tr takvim.com.tr posta.com.tr karar.com birgun.net evrensel.net t24.com.tr diken.com.tr
gazeteduvar.com.tr odatv.com haber7.com mynet.com internethaber.com haberler.com sondakika.com
milligazete.com.tr yeniakit.com.tr turkiyegazetesi.com.tr dunya.com ekonomim.com bloomberght.com
fanatik.com.tr fotomac.com.tr ahaber.com.tr tgrthaber.com halktv.com.tr tele1.com.tr nefes.com.tr
korkusuz.com.tr turkgun.com dirilispostasi.com dogruhaber.com.tr yenicaggazetesi.com.tr aydinlik.com.tr
ortadogugazetesi.com gazetevatan.com onedio.com medyascope.tv bianet.org artigercek.com kisadalga.net
yenibirlik.com.tr gunes.com gazetepencere.com patronlardunyasi.com ekonomigazetesi.com benguturk.com
haberglobal.com.tr ulusal.com.tr sokgazetesi.com.tr yeniasya.com.tr analizgazetesi.com.tr tv100.com
haksozhaber.net herkesduysun.com
""".split())


@dataclass
class Source:
    domain: str                 # www. öneki olmadan alan adı (kimlik olarak kullanılır)
    city: str                   # standart il adı
    scope: str = "yerel"        # yerel | ulusal (ulusal olanlar varsayılan taramaya girmez)
    origin: list[str] = field(default_factory=list)   # seed | bik-ilan | bik-bekleme | bik-reklam | manuel
    bik: str = ""               # BİK kategorisi / yayın içeriği
    base: str = ""              # çalışan kök adres (https://www.ornek.com)
    feed: str = ""              # doğrulanmış RSS/Atom adresi
    method: str = ""            # rss | html | "" (henüz keşfedilmedi)
    status: str = ""            # ok | bos | erisilemedi | ""
    reason: str = ""            # erisilemedi nedeni ("erişim reddedildi (403)", "zaman aşımı"…)
    checked: str = ""           # son doğrulama tarihi
    review: str = ""            # elle kontrol notu (data/kontrol_listesi.csv), taramayı etkilemez
    active: bool = True

    @property
    def usable(self) -> bool:
        return self.active and self.method in ("rss", "html")


def load_sources(*, usable_only: bool = False, scope: str | None = "yerel") -> list[Source]:
    raw = read_json(SOURCES_FILE, {}) or {}
    out = []
    for d in raw.get("sources", []):
        s = Source(**{k: v for k, v in d.items() if k in Source.__dataclass_fields__})
        if scope and s.scope != scope:
            continue
        if usable_only and not s.usable:
            continue
        out.append(s)
    return out


@lru_cache(maxsize=1)
def _city_map(mtime: float) -> dict[str, str]:
    out = {d: "" for d in NATIONAL}
    out.update({s.domain: ("" if s.scope == "ulusal" else s.city) for s in load_sources(scope=None)})
    return out


def apply_current_cities(records: list[dict]) -> int:
    """Kayıtların il alanını (`c`) güncel kaynak listesine göre yerinde düzeltir, değişen sayısını döndürür.

    Bir sitenin ili sonradan düzeltildiğinde eski arşiv kayıtları da doğru ile sayılsın diye kullanılır.
    Ulusal siteler hiçbir ile sayılmaz (il boş kalır). Listede artık olmayan sitelerin kaydı değişmez."""
    try:
        cities = _city_map(SOURCES_FILE.stat().st_mtime)
    except OSError:
        return 0
    n = 0
    for r in records:
        city = cities.get(r.get("s", ""))
        if city is not None and r.get("c", "") != city:
            r["c"] = city
            n += 1
    return n


def save_sources(sources: list[Source], note: str = "") -> None:
    sources = sorted(sources, key=lambda s: (s.city, s.domain))
    rows = []
    for s in sources:
        d = asdict(s)
        rows.append({k: v for k, v in d.items() if v not in ("", [], None) or k in ("domain", "city")})
    write_json(
        SOURCES_FILE,
        {
            "updated": today_tr().isoformat(),
            "note": note or "scripts/update_sources.py tarafından üretilir. Elle kaynak eklemek için data/extra_sources.csv kullanın.",
            "count": len(rows),
            "sources": rows,
        },
    )


def coverage(sources: list[Source]) -> dict[str, dict]:
    """İl başına toplam ve kullanılabilir kaynak sayısı."""
    out: dict[str, dict] = {}
    for s in sources:
        c = out.setdefault(s.city, {"total": 0, "usable": 0, "rss": 0})
        c["total"] += 1
        if s.usable:
            c["usable"] += 1
            if s.method == "rss":
                c["rss"] += 1
    return out
