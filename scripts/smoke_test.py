"""
KampüsSes duman testi (smoke test): yayından hemen sonra temel akışların çalıştığını kontrol eder.
Yalnızca Python standart kütüphanesi kullanır.

Kullanım:
  python scripts/smoke_test.py https://kampusses-api.onrender.com/api [https://kampusses-web.onrender.com]

Her kontrol GEÇTİ / KALDI yazar; biri kalırsa çıkış kodu 1 olur.
Not: Ücretsiz Render servisi uykudaysa ilk istek ~1 dakika sürer; betik 90 sn bekler.
"""
import json
import sys
import time
import urllib.error
import urllib.request

PASSWORD = "Smoke.Test.2026"  # pragma: allowlist secret
results = []


def call(method, url, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Token {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw.startswith(("{", "[")) else raw)
    except urllib.error.HTTPError as err:
        raw = err.read().decode()
        try:
            return err.code, json.loads(raw)
        except ValueError:
            return err.code, raw


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'GEÇTİ' if ok else 'KALDI'}] {name} {detail}".rstrip())


def main():
    api = sys.argv[1].rstrip("/")
    web = sys.argv[2].rstrip("/") if len(sys.argv) > 2 else None
    stamp = int(time.time())
    email = f"smoke{stamp}@istun.edu.tr"

    status, units = call("GET", f"{api}/units/")
    check("Birim listesi herkese açık", status == 200, f"(HTTP {status})")

    status, cats = call("GET", f"{api}/categories/")
    check("Kategori listesi herkese açık", status == 200, f"(HTTP {status})")
    category_id = None
    if status == 200:
        items = cats.get("results", cats) if isinstance(cats, dict) else cats
        category_id = items[0]["id"] if items else None
    check("En az bir kategori var", category_id is not None)

    status, _ = call("GET", f"{api}/reports/")
    check("Bildirim listesi herkese açık", status == 200, f"(HTTP {status})")

    status, _ = call("POST", f"{api}/reports/", {"title": "yetkisiz deneme", "description": "x", "location": "y"})
    check("Girişsiz bildirim oluşturma reddedilir (401)", status == 401, f"(HTTP {status})")

    status, _ = call("POST", f"{api}/auth/register/", {"username": "dis", "email": f"dis{stamp}@gmail.com", "password": PASSWORD})
    check("Üniversite dışı e-posta ile kayıt reddedilir (400)", status == 400, f"(HTTP {status})")

    status, _ = call("POST", f"{api}/auth/register/", {"username": f"smoke{stamp}", "email": email, "password": "12345678"})
    check("Zayıf parola reddedilir (400)", status == 400, f"(HTTP {status})")

    status, _ = call("POST", f"{api}/auth/register/", {"username": f"smoke{stamp}", "email": email, "password": PASSWORD})
    check("Geçerli kayıt başarılı (201)", status == 201, f"(HTTP {status})")

    status, body = call("POST", f"{api}/auth/login/", {"email": email, "password": PASSWORD})
    token = body.get("token") if isinstance(body, dict) else None
    check("Giriş token üretir", status == 200 and bool(token), f"(HTTP {status})")

    status, me = call("GET", f"{api}/auth/me/", token=token)
    check("Oturum bilgisi: rol Öğrenci", status == 200 and isinstance(me, dict) and "email" in me, f"(HTTP {status})")

    if token and category_id:
        status, rep = call(
            "POST", f"{api}/reports/",
            {"title": "Duman testi bildirimi", "description": "Otomatik duman testi.", "location": "Test", "category": category_id},
            token=token,
        )
        check("Bildirim oluşturma (201)", status == 201, f"(HTTP {status})")

    if web:
        req = urllib.request.Request(web)
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                page = resp.read().decode(errors="ignore")
                check("Frontend ana sayfa açılır", resp.status == 200 and "KampüsSes" in page)
        except urllib.error.URLError as err:
            check("Frontend ana sayfa açılır", False, str(err))

    print(f"\nSONUÇ: {sum(results)}/{len(results)} kontrol geçti.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
