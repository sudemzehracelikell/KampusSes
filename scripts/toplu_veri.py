"""
NFR-07 için toplu veri yükleme: API üzerinden N bildirim (varsayılan 2000) ve rastgele destekler ekler.
Yalnızca Python standart kütüphanesi.

Kullanım:
  py scripts/toplu_veri.py https://kampusses-api.onrender.com/api 2000
Demo öğrenci hesapları (ayse@, mehmet@ ... Kampus.2026) gerekir. Başlıklar "[toplu]" ile başlar.
Not: Ücretsiz Render'da 2000 kayıt birkaç dakika sürebilir; Ctrl+C ile durdurabilirsiniz.
"""
import json
import random
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

PAROLA = "Kampus.2026"  # pragma: allowlist secret
KONUMLAR = ["A Blok", "B Blok", "C Blok", "Kütüphane", "Yemekhane", "Spor Salonu", "Yurt", "Otopark"]
SORUNLAR = ["Wi-Fi kopuyor", "Aydınlatma çalışmıyor", "Asansör arızalı", "Isıtma yetersiz", "Musluk akıtıyor",
            "Projeksiyon açılmıyor", "Priz çalışmıyor", "Kapı kilidi bozuk", "Temizlik yapılmamış", "Klima gürültülü"]


def call(api, method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"} if data else {}
    if token:
        h["Authorization"] = f"Token {token}"
    req = urllib.request.Request(api + path, data=data, headers=h, method=method)
    for deneme in range(3):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                t = r.read().decode()
                return r.status, (json.loads(t) if t.startswith(("{", "[")) else t)
        except urllib.error.HTTPError as e:
            return e.code, None
        except Exception:  # noqa: BLE001
            time.sleep(2)
    return 0, None


def main():
    api = sys.argv[1].rstrip("/")
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
    tokens = []
    for kim in ("ayse", "mehmet"):
        s, d = call(api, "POST", "/auth/login/", {"email": f"{kim}@kampusses.local", "password": PAROLA})
        if s == 200:
            tokens.append(d["token"])
    if not tokens:
        sys.exit("Demo öğrenci girişi yapılamadı (SEED_DEMO=true mu?)")
    _, cats = call(api, "GET", "/categories/")
    cats = cats.get("results", cats) if isinstance(cats, dict) else cats
    bas = time.time()
    olusan = []

    def olustur(i):
        r = random.Random(i)
        govde = {
            "title": f"[toplu] {r.choice(SORUNLAR)} #{i}",
            "description": "NFR-07 yük testi için otomatik oluşturulan bildirim.",
            "category": r.choice(cats)["id"],
            "location": f"{r.choice(KONUMLAR)} kat {r.randint(1, 5)} oda {i}",
        }
        s, d = call(api, "POST", "/reports/", govde, r.choice(tokens))
        if s == 201:
            olusan.append(d["id"])
            if i % 50 == 0:
                print(f"  {len(olusan)}/{n}  ({time.time() - bas:.0f} sn)")
        return s

    with ThreadPoolExecutor(8) as ex:
        kodlar = list(ex.map(olustur, range(n)))
    # destekler: bildirimlerin %10'una rastgele
    def destekle(rid):
        call(api, "POST", f"/reports/{rid}/support/", token=random.choice(tokens))

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(destekle, random.sample(olusan, k=min(len(olusan), n // 10))))
    _, liste = call(api, "GET", "/reports/")
    print(f"\nOluşturulan: {kodlar.count(201)}/{n}, süre {time.time() - bas:.0f} sn")
    print(f"Sistemdeki toplam bildirim: {liste.get('count') if isinstance(liste, dict) else '?'}")


if __name__ == "__main__":
    main()
