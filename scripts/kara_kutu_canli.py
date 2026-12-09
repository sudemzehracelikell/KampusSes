"""
KampüsSes kara kutu testleri TC-15 – TC-20 (canlı uygulamada çalışır). Yalnızca Python standart kütüphanesi.

Kullanım:
  python scripts/kara_kutu_canli.py https://kampusses-api.onrender.com/api

Her vaka GEÇTİ / KALDI yazar, sonunda özet tablo basar; biri kalırsa çıkış kodu 1 olur.
Her çalıştırma kendi test kullanıcılarını (kbtest...@istun.edu.tr) ve birkaç test bildirimini canlı veritabanına ekler.
Not: Ücretsiz Render servisi uykudaysa ilk istek ~1 dakika sürer.
"""
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

PASSWORD = "KaraKutu.Test.2026"  # pragma: allowlist secret
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
stamp = int(time.time())
results = []


def call(method, url, body=None, token=None, raw_body=None, content_type="application/json"):
    data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else None)
    headers = {"Content-Type": content_type} if data is not None else {}
    if token:
        headers["Authorization"] = f"Token {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            text = resp.read().decode()
            return resp.status, (json.loads(text) if text.startswith(("{", "[")) else text)
    except urllib.error.HTTPError as err:
        text = err.read().decode()
        try:
            return err.code, json.loads(text)
        except ValueError:
            return err.code, text


def multipart(filename, content):
    boundary = uuid.uuid4().hex
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def record(code, title, ok, detail):
    results.append((code, title, ok, detail))
    print(f"[{'GEÇTİ' if ok else 'KALDI'}] {code} {title} — {detail}")


def register_and_login(api, tag, **extra):
    email = f"kbtest{stamp}{tag}@istun.edu.tr"
    body = {"username": f"kbtest{stamp}{tag}", "email": email, "password": PASSWORD, **extra}
    call("POST", f"{api}/auth/register/", body)
    status, data = call("POST", f"{api}/auth/login/", {"email": email, "password": PASSWORD})
    return email, (data.get("token") if isinstance(data, dict) else None)


def main():
    api = sys.argv[1].rstrip("/")
    _, cats = call("GET", f"{api}/categories/")
    items = cats.get("results", cats) if isinstance(cats, dict) else cats
    category = items[0]["id"]
    report_body = {
        "title": "Kara kutu test bildirimi", "description": "Otomatik kara kutu testi için oluşturuldu.",
        "location": "Test Blok", "category": category,
    }

    # TC-15: Kayıtta rol alanı gönderilerek yetki yükseltme (T3, FR-01, FR-16)
    email, token = register_and_login(api, "a", role="ADMIN")
    status, me = call("GET", f"{api}/auth/me/", token=token)
    role = me.get("role") if isinstance(me, dict) else None
    record("TC-15", "Kayıtta rol alanıyla Admin olunamaz", status == 200 and role not in ("ADMIN", "Admin"), f"rol={role}")
    status, _ = call("GET", f"{api}/users/", token=token)
    record("TC-15b", "Öğrenci kullanıcı listesine erişemez", status == 403, f"HTTP {status}")

    # TC-16: Çıkıştan sonra token geçersiz olur (S3, FR-02)
    _, token_b = register_and_login(api, "b")
    before, _ = call("GET", f"{api}/auth/me/", token=token_b)
    out, _ = call("POST", f"{api}/auth/logout/", token=token_b)
    after, _ = call("GET", f"{api}/auth/me/", token=token_b)
    record("TC-16", "Çıkıştan sonra token geçersiz", (before, out, after) == (200, 204, 401), f"önce={before} çıkış={out} sonra={after}")

    # TC-17: Başka kullanıcının bildirimini değiştirme / geri çekme (T1, FR-03, FR-06)
    _, owner = register_and_login(api, "c")
    _, other = register_and_login(api, "d")
    status, created = call("POST", f"{api}/reports/", report_body, token=owner)
    rid = created.get("id") if isinstance(created, dict) else None
    edit, _ = call("PATCH", f"{api}/reports/{rid}/", {"title": "Başkası değiştirdi"}, token=other)
    withdraw, _ = call("DELETE", f"{api}/reports/{rid}/", token=other)
    own_edit, _ = call("PATCH", f"{api}/reports/{rid}/", {"title": "Sahibi değiştirdi"}, token=owner)
    record("TC-17", "Başkasının bildirimi değiştirilemez, sahibi değiştirebilir", status == 201 and edit == 403 and withdraw == 403 and own_edit == 200,
           f"oluştur={status} başkası-düzenle={edit} başkası-geri-çek={withdraw} sahibi-düzenle={own_edit}")

    # TC-18: Yorum sınırları ve betik içeren yorum (FR-10, NFR-11, E4)
    url = f"{api}/reports/{rid}/comments/"
    empty, _ = call("POST", url, {"text": "   "}, token=other)
    too_long, _ = call("POST", url, {"text": "a" * 1001}, token=other)
    exact, _ = call("POST", url, {"text": "a" * 1000}, token=other)
    script = "<script>alert(1)</script>"
    status, body = call("POST", url, {"text": script}, token=other)
    stored = body.get("text") if isinstance(body, dict) else None
    record("TC-18", "Yorum: boş 400, 1001 karakter 400, 1000 karakter 201; betik düz metin olarak saklanır",
           (empty, too_long, exact) == (400, 400, 201) and status == 201 and stored == script,
           f"boş={empty} 1001={too_long} 1000={exact} betik={status}")

    # TC-19: Dosya yükleme kuralları (NFR-12, T5)
    media_url = f"{api}/reports/{rid}/media/"
    body, ctype = multipart("foto.png", PNG)
    ok_png, _ = call("POST", media_url, token=owner, raw_body=body, content_type=ctype)
    body, ctype = multipart("virus.exe", b"MZ" + b"\x00" * 20)
    exe, _ = call("POST", media_url, token=owner, raw_body=body, content_type=ctype)
    body, ctype = multipart("sahte.png", b"bu bir metin dosyasidir, resim degil")
    fake, _ = call("POST", media_url, token=owner, raw_body=body, content_type=ctype)
    record("TC-19", "Dosya: gerçek PNG 201, .exe 400, sahte uzantılı PNG 400", (ok_png, exe, fake) == (201, 400, 400), f"png={ok_png} exe={exe} sahte={fake}")

    # TC-20: Giriş hatası hesabın var olup olmadığını belli etmez (I3, FR-02)
    s1, b1 = call("POST", f"{api}/auth/login/", {"email": email, "password": "Yanlis.Parola.1"})
    s2, b2 = call("POST", f"{api}/auth/login/", {"email": f"yok{stamp}@istun.edu.tr", "password": "Yanlis.Parola.1"})
    record("TC-20", "Yanlış parola ile olmayan hesap aynı yanıtı verir", s1 == s2 and b1 == b2 and s1 in (400, 401), f"var={s1} yok={s2} aynı-mesaj={b1 == b2}")

    print("\n| Vaka | Sonuç | Ayrıntı |\n|---|---|---|")
    for code, title, ok, detail in results:
        print(f"| {code} {title} | {'GEÇTİ' if ok else 'KALDI'} | {detail} |")
    failed = [r for r in results if not r[2]]
    print(f"\nSONUÇ: {len(results) - len(failed)}/{len(results)} kontrol geçti.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
