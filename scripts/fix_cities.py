"""Geçmiş kayıtların illerini güncel kaynak listesine göre düzeltir.

data/sources.json'da bir sitenin ili değiştirildiğinde bir kez çalıştırın:
  python scripts/fix_cities.py            # neyin değişeceğini gösterir
  python scripts/fix_cities.py --write    # eşleşmeleri, il sayımlarını ve yerel veritabanını düzeltir

Günlük il sayımları arşiv dosyalarından yeniden hesaplanır. Arşivi eksik olan ya da toplamı tutmayan
günlere dokunulmaz. Eksik günler önce şununla indirilebilir: python scripts/fix_cities.py --pull
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from radar import archive  # noqa: E402
from radar.paths import DB_FILE, MATCHES_DIR  # noqa: E402
from radar.sources import apply_current_cities  # noqa: E402


def fix_matches(write: bool) -> Counter:
    changed: Counter = Counter()
    for folder in sorted(p for p in MATCHES_DIR.iterdir() if p.is_dir()) if MATCHES_DIR.exists() else []:
        for kind in ("re", "sem"):
            items = archive.load_matches(folder.name, kind)
            before = [m.get("c", "") for m in items]
            if not apply_current_cities(items):
                continue
            for old, m in zip(before, items):
                if old != m["c"]:
                    changed[(m["s"], old, m["c"])] += 1
            if write:
                archive.replace_matches(folder.name, {m["d"] for m in items}, items, kind=kind)
    return changed


def fix_stats(write: bool) -> tuple[int, list[str]]:
    fixed, skipped = 0, []
    for day, entry in archive.load_stats().items():
        records = [r for r in archive.read_day(date.fromisoformat(day)) if not r.get("b")]
        if len(records) != entry.get("n"):
            skipped.append(day)
            continue
        cities = dict(sorted(Counter(r["c"] for r in records if r.get("c")).items()))
        if cities != entry.get("c"):
            fixed += 1
            if write:
                archive.save_stats_day(day, {**entry, "c": cities})
    return fixed, skipped


def fix_database(write: bool) -> Counter:
    changed: Counter = Counter()
    if not DB_FILE.exists():
        return changed
    db = sqlite3.connect(DB_FILE)
    try:
        rows = [{"s": s, "c": c or "", "old": c, "n": n} for s, c, n in
                db.execute("SELECT source, city, COUNT(*) FROM articles GROUP BY source, city")]
        apply_current_cities(rows)
        for r in rows:
            if r["c"] != (r["old"] or "") and " / " not in (r["old"] or ""):
                changed[(r["s"], r["old"], r["c"])] += r["n"]
                if write:
                    db.execute("UPDATE articles SET city = ? WHERE source = ? AND city IS ?", (r["c"], r["s"], r["old"]))
        db.commit()
    finally:
        db.close()
    return changed


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--pull", action="store_true", help="eksik arşiv günlerini GitHub'dan indir")
    args = ap.parse_args()
    if args.pull:
        archive.pull_days([date.fromisoformat(d) for d in archive.load_stats()])

    def show(title: str, changed: Counter) -> None:
        print(f"{title}: {sum(changed.values())} kayıt")
        for (src, old, new), n in changed.most_common():
            print(f"  {src}: {old or 'il yok'} -> {new or 'ulusal (ile sayılmaz)'} ({n})")

    show("Konu eşleşmeleri", fix_matches(args.write))
    fixed, skipped = fix_stats(args.write)
    print(f"İl sayımları: {fixed} gün" + (f" | arşivi eksik ya da tutmayan, dokunulmayan: {', '.join(skipped)}" if skipped else ""))
    show("Yerel veritabanı", fix_database(args.write))
    print("Yazıldı." if args.write else "Deneme çalıştırması. Yazmak için --write ekleyin.")


if __name__ == "__main__":
    main()
