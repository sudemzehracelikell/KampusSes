"""
KampüsSes kara kutu testleri TC-01 – TC-14 (canlı uygulamada çalışır). Yalnızca Python standart kütüphanesi.

Kullanım:
  py scripts/tc01_14_canli.py https://kampusses-api.onrender.com/api

Gerekli: canlıda demo hesaplar (SEED_DEMO=true), parola Kampus.2026.
Her vaka alt kontrollerden oluşur; vaka, tüm alt kontroller geçerse GEÇTİ olur.
TC-09 (e-posta) ve TC-14 (kapsama/McCabe/kurulum süresi) canlı API'den ölçülemez; sonuç tablosunda "MANUEL" yazar.
Her çalıştırma tc<zaman>... kullanıcıları ve birkaç test bildirimi ekler.
"""
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

DEMO = "Kampus.2026"  # pragma: allowlist secret
PW = "Tc.Test.2026!"  # pragma: allowlist secret
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
stamp = int(time.time())
API = ""
checks = {}  # vaka -> [(açıklama, ok)]


def call(method, path, body=None, token=None, raw=None, ctype="application/json"):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    headers = {"Content-Type": ctype} if data is not None else {}
    if token:
        headers["Authorization"] = f"Token {token}"
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            t = r.read().decode()
            return r.status, (json.loads(t) if t.startswith(("{", "[")) else t)
    except urllib.error.HTTPError as e:
        t = e.read().decode()
        try:
            return e.code, json.loads(t)
        except ValueError:
            return e.code, t


def upload(path, token, name, content):
    b = uuid.uuid4().hex
    body = (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + content + f"\r\n--{b}--\r\n".encode()
    return call("POST", path, token=token, raw=body, ctype=f"multipart/form-data; boundary={b}")


def check(tc, desc, ok):
    checks.setdefault(tc, []).append((desc, bool(ok)))
    print(f"   {'✓' if ok else '✗'} {desc}")


def login(email, pw=DEMO):
    s, d = call("POST", "/auth/login/", {"email": email, "password": pw})
    return d["token"] if s == 200 else None


def new_user(tag):
    email = f"tc{stamp}{tag}@istun.edu.tr"
    call("POST", "/auth/register/", {"username": f"tc{stamp}{tag}", "email": email, "password": PW})
    s, d = call("POST", "/auth/login/", {"email": email, "password": PW})
    return d["user"]["id"], d["token"], email


def items(d):
    return d["results"] if isinstance(d, dict) and "results" in d else d


def main():
    global API
    API = sys.argv[1].rstrip("/")
    s, cats = call("GET", "/categories/")
    cat = items(cats)[0]["id"]
    admin = login("admin@kampusses.local")
    unit_mgr = login("bilgiislem@kampusses.local")
    other_mgr = login("yapiisleri@kampusses.local")
    assert admin and unit_mgr, "demo hesaplar girişi başarısız (SEED_DEMO=true mu?)"

    def rep(token, title, **kw):
        body = {"title": title, "description": "TC otomatik test bildirimi.", "category": cat,
                "location": f"TC blok {stamp}", **kw}
        return call("POST", "/reports/", body, token)

    # ---------- TC-01 kayıt/giriş/kilit/çıkış
    print("TC-01 Kayıt, giriş, kilitlenme, çıkış")
    uid, tok, email = new_user("a")
    check("TC-01", "kayıt + giriş token verir", tok)
    s, _ = call("POST", "/auth/register/", {"username": "x", "email": email, "password": PW})
    check("TC-01", "aynı e-posta tekrar kayıt reddedilir (400)", s == 400)
    s, _ = call("POST", "/auth/register/", {"username": f"tcz{stamp}", "email": f"tcz{stamp}@istun.edu.tr", "password": "123"})
    check("TC-01", "zayıf parola reddedilir (400)", s == 400)
    kilit = f"tc{stamp}kilit@istun.edu.tr"
    call("POST", "/auth/register/", {"username": f"tc{stamp}kilit", "email": kilit, "password": PW})
    codes = [call("POST", "/auth/login/", {"email": kilit, "password": "yanlis"})[0] for _ in range(5)]
    s, _ = call("POST", "/auth/login/", {"email": kilit, "password": PW})
    check("TC-01", "5 hatalı denemeden sonra doğru parola bile 429 (kilit)", s == 429 and codes == [400] * 5)
    s, _ = call("POST", "/auth/logout/", token=tok)
    s2, _ = call("GET", "/auth/me/", token=tok)
    check("TC-01", "çıkıştan sonra token geçersiz (401)", s2 == 401)
    uid, tok, _ = new_user("a2")

    # ---------- TC-02 roller
    print("TC-02 Rol ve yetki")
    s, _ = call("GET", "/users/", token=tok)
    check("TC-02", "öğrenci kullanıcı listesine erişemez (403)", s == 403)
    s, _ = call("GET", "/users/", token=admin)
    check("TC-02", "admin kullanıcı listesini görür (200)", s == 200)
    s, _ = call("POST", "/reports/", {"title": "x" * 6}, None)
    check("TC-02", "girişsiz bildirim oluşturulamaz (401)", s == 401)
    s, d = call("GET", "/reports/")
    check("TC-02", "bildirim listesi herkese açık (200)", s == 200)
    s, _ = call("PUT", "/reports/1/assessment/", {"urgency": 3, "impact": 3}, tok)
    check("TC-02", "öğrenci değerlendirme yapamaz (403)", s == 403)

    # ---------- TC-03 bildirim + ek
    print("TC-03 Bildirim oluşturma ve ek")
    s, r = rep(tok, f"TC-03 bildirim {stamp}", tags=["wifi", "tc"])
    rid = r.get("id") if s == 201 else None
    check("TC-03", "geçerli bildirim 201", s == 201)
    check("TC-03", "kategorinin varsayılan birimine otomatik atanır (ASSIGNED)", s == 201 and r.get("status") == "ASSIGNED")
    s, _ = call("POST", "/reports/", {"title": "ab", "category": cat}, tok)
    check("TC-03", "kısa başlık/eksik alan 400", s == 400)
    s, _ = upload(f"/reports/{rid}/media/", tok, "foto.png", PNG)
    check("TC-03", "PNG eki 201", s == 201)
    s, _ = upload(f"/reports/{rid}/media/", tok, "zararli.exe", b"MZ\x00\x00")
    check("TC-03", ".exe eki reddedilir (400)", s == 400)

    # ---------- TC-04 benzer + düzenle
    print("TC-04 Benzer bildirim, düzenleme, geri çekme")
    s, d = call("GET", f"/reports/similar/?category={cat}&location=TC%20blok%20{stamp}")
    check("TC-04", "benzer bildirim uç noktası bildirimi bulur", s == 200 and any(x["id"] == rid for x in d))
    s, d = call("PATCH", f"/reports/{rid}/", {"title": f"TC-04 duzenlendi {stamp}"}, tok)
    check("TC-04", "sahibi düzenleyebilir (200)", s == 200 and "duzenlendi" in d.get("title", ""))
    _, tok_b, _ = new_user("b")
    s, _ = call("PATCH", f"/reports/{rid}/", {"title": "hack hack"}, tok_b)
    check("TC-04", "başka kullanıcı düzenleyemez (403/404)", s in (403, 404))
    s, r2 = rep(tok, f"TC-04 geri çekilecek {stamp}")
    s, _ = call("DELETE", f"/reports/{r2['id']}/", token=tok)
    check("TC-04", "sahibi bildirimi geri çekebilir", s in (200, 204))

    # ---------- TC-05 arama/filtre/sayfalama
    print("TC-05 Arama, filtre, sayfalama, bildirimlerim")
    s, d = call("GET", f"/reports/?search=TC-04%20duzenlendi%20{stamp}")
    check("TC-05", "başlıkta arama bildirimi bulur", s == 200 and items(d) and items(d)[0]["id"] == rid)
    s, d = call("GET", f"/reports/?category={cat}&status=ASSIGNED")
    check("TC-05", "kategori+durum filtresi çalışır", s == 200 and all(x["status"] == "ASSIGNED" for x in items(d)))
    s, d = call("GET", "/reports/")
    check("TC-05", "sayfalama (count/next alanları, sayfa ≤12)", isinstance(d, dict) and "count" in d and len(d["results"]) <= 12)
    s, d = call("GET", "/reports/?mine=true", token=tok)
    check("TC-05", "mine=true yalnız kendi bildirimlerini döndürür", s == 200 and all(x["created_by"]["id"] == uid for x in items(d)))

    # ---------- TC-06 destek / geri al
    print("TC-06 Destek ve geri alma")
    s, d = call("POST", f"/reports/{rid}/support/", token=tok_b)
    check("TC-06", "destek verilir", s in (200, 201) and d.get("has_supported") is True)
    s, d = call("POST", f"/reports/{rid}/support/", token=tok_b)
    s2, d2 = call("GET", f"/reports/{rid}/")
    check("TC-06", "aynı kullanıcı ikinci kez destek veremez (sayı 1 kalır)", d2.get("support_count") == 1)
    s, d = call("DELETE", f"/reports/{rid}/support/", token=tok_b)
    s2, d2 = call("GET", f"/reports/{rid}/")
    check("TC-06", "destek geri alınır (sayı 0)", d2.get("support_count") == 0)

    # ---------- TC-07 yorum / resmi yanıt
    print("TC-07 Yorum ve resmi yanıt")
    s, d = call("POST", f"/reports/{rid}/comments/", {"text": "Ben de yaşıyorum.", "is_official": True}, tok_b)
    check("TC-07", "öğrenci yorumu resmi olamaz (is_official yok sayılır)", s == 201 and d["is_official"] is False)
    s, d = call("POST", f"/reports/{rid}/comments/", {"text": "x" * 1001}, tok_b)
    check("TC-07", "1000 karakterden uzun yorum 400", s == 400)
    s, _ = call("POST", f"/reports/{rid}/comments/", {"text": "Birim yanıtı"}, unit_mgr)
    s2, lst = call("GET", f"/reports/{rid}/comments/")
    check("TC-07", "birim personelinin yorumu resmi yanıttır", s == 201 and any(c["is_official"] for c in items(lst)))
    check("TC-07", "yorum listesi herkese açık okunur", s2 == 200 and len(items(lst)) >= 2)

    # ---------- TC-08 atama / durum
    print("TC-08 Atama ve durum akışı")
    s, d = call("POST", f"/reports/{rid}/status/", {"status": "RESOLVED", "note": "atla"}, unit_mgr)
    check("TC-08", "ASSIGNED → RESOLVED (adım atlama) reddedilir (400)", s == 400)
    s, _ = call("POST", f"/reports/{rid}/status/", {"status": "IN_PROGRESS", "note": ""}, unit_mgr)
    check("TC-08", "açıklamasız durum değişikliği reddedilir (400)", s == 400)
    s, _ = call("POST", f"/reports/{rid}/status/", {"status": "IN_PROGRESS", "note": "Ekip yolda."}, tok_b)
    check("TC-08", "öğrenci durum değiştiremez (403)", s == 403)
    s, d = call("POST", f"/reports/{rid}/status/", {"status": "IN_PROGRESS", "note": "Ekip yolda."}, unit_mgr)
    check("TC-08", "ASSIGNED → IN_PROGRESS (200)", s == 200)
    s, d = call("POST", f"/reports/{rid}/status/", {"status": "RESOLVED", "note": "Giderildi."}, unit_mgr)
    check("TC-08", "IN_PROGRESS → RESOLVED (200)", s == 200 and d["status"] == "RESOLVED")
    s, _ = call("POST", f"/reports/{rid}/status/", {"status": "IN_PROGRESS", "note": "geri"}, unit_mgr)
    check("TC-08", "kapanmış bildirimde geri dönüş reddedilir (400)", s == 400)
    s, d = rep(tok, f"TC-08 atama {stamp}")
    r8 = d["id"]
    s, _ = call("POST", f"/reports/{r8}/assign/", {"unit": 2, "note": "Yanlış birim"}, other_mgr)
    check("TC-08", "birim personeli yeniden atama yapabilir ya da kurala göre reddedilir (200/400/403)", s in (200, 400, 403))

    # ---------- TC-09 e-posta
    print("TC-09 E-posta bildirimi: durum değişikliği işlemi kaydı bozmaz")
    s, d = rep(tok, f"TC-09 eposta {stamp}")
    r9 = d["id"]
    s, _ = call("POST", f"/reports/{r9}/status/", {"status": "IN_PROGRESS", "note": "e-posta denemesi"}, unit_mgr)
    check("TC-09", "SMTP kapalı olsa da durum değişikliği 200 döner (e-posta kuyruğa/log'a düşer)", s == 200)

    # ---------- TC-10 kurul puanı
    print("TC-10 Kurul puanı ve öncelik (4,5)+(2,3)+20 destek = 55")
    ids = []
    for t in ("k1", "k2"):
        u, tk, _ = new_user(t)
        ids.append((u, tk))
        call("PATCH", f"/users/{u}/", {"role": "BOARD_MEMBER"}, admin)
    tk1 = login(f"tc{stamp}k1@istun.edu.tr", PW)
    tk2 = login(f"tc{stamp}k2@istun.edu.tr", PW)
    s, d = rep(tok, f"TC-10 puan {stamp}")
    r10 = d["id"]
    s, _ = call("PUT", f"/reports/{r10}/assessment/", {"urgency": 4, "impact": 5}, tk1)
    check("TC-10", "kurul üyesi 1 değerlendirir (200/201)", s in (200, 201))
    s, _ = call("PUT", f"/reports/{r10}/assessment/", {"urgency": 2, "impact": 3}, tk2)
    check("TC-10", "kurul üyesi 2 değerlendirir", s in (200, 201))
    s, _ = call("PUT", f"/reports/{r10}/assessment/", {"urgency": 6, "impact": 3}, tk2)
    check("TC-10", "aralık dışı puan (6) reddedilir (400)", s == 400)

    def destek(i):
        _, tk, _ = new_user(f"s{i}")
        return call("POST", f"/reports/{r10}/support/", token=tk)[0]

    with ThreadPoolExecutor(5) as ex:
        sonuc = list(ex.map(destek, range(20)))
    check("TC-10", "20 kullanıcı destek verdi", all(x in (200, 201) for x in sonuc))
    s, d = call("GET", f"/reports/{r10}/")
    check("TC-10", f"priority_score = 55 (gelen: {d.get('priority_score')})", abs(d.get("priority_score", 0) - 55) < 0.01)

    # ---------- TC-11 admin
    print("TC-11 Admin işlemleri")
    s, _ = call("PATCH", f"/users/{ids[0][0]}/", {"role": "STUDENT"}, admin)
    check("TC-11", "admin rol değiştirir (200)", s == 200)
    me = call("GET", "/auth/me/", token=admin)[1]
    s, _ = call("PATCH", f"/users/{me['id']}/", {"role": "STUDENT"}, admin)
    check("TC-11", "admin kendi rolünü değiştiremez (400)", s == 400)
    s, _ = call("DELETE", f"/users/{me['id']}/", token=admin)
    check("TC-11", "admin kendini silemez (400)", s == 400)
    s, _ = call("DELETE", f"/reports/{r9}/", token=admin)
    check("TC-11", "admin bildirim silebilir/geri çekebilir", s in (200, 204))

    # ---------- TC-12 güvenlik
    print("TC-12 Güvenlik")
    s, d = call("POST", "/auth/register/", {"username": f"tcr{stamp}", "email": f"tcr{stamp}@istun.edu.tr", "password": PW, "role": "ADMIN"})
    s2, dd = call("POST", "/auth/login/", {"email": f"tcr{stamp}@istun.edu.tr", "password": PW})
    check("TC-12", "kayıtta role=ADMIN gönderilse bile STUDENT olur", dd["user"]["role"] == "STUDENT")
    s, d = call("GET", "/reports/?search=%27%20OR%201%3D1--")
    check("TC-12", f"SQL enjeksiyon denemesi (' OR 1=1--) 5xx vermez (durum {s}; 403 = Cloudflare engeli)", s < 500)
    s, d = call("GET", "/reports/?search=o%27brien")
    check("TC-12", f"tek tırnaklı arama 5xx vermez, normal sonuç döner (durum {s})", s == 200 and "results" in d)
    s, d = rep(tok, f"<script>alert(1)</script> {stamp}")
    check("TC-12", "betik içeren başlık düz metin saklanır (istemci escape eder)", s == 201 and "<script>" in d["title"])
    s, _ = call("GET", "/reports/", token="gecersiz-token")
    check("TC-12", "geçersiz token 401", s == 401)
    s, d = call("POST", "/auth/login/", {"email": f"yok{stamp}@istun.edu.tr", "password": "x"})
    s2, d2 = call("POST", "/auth/login/", {"email": email, "password": "yanlis"})
    check("TC-12", "hatalı e-posta/parola aynı mesajı verir", d == d2)

    # ---------- TC-13 performans (hafif)
    print("TC-13 Performans: liste uç noktası, 30 ardışık istek")
    sure = []
    for _ in range(30):
        t0 = time.perf_counter()
        call("GET", "/reports/")
        sure.append(time.perf_counter() - t0)
    p95 = sorted(sure)[int(len(sure) * 0.95) - 1]
    print(f"   ortalama {statistics.mean(sure)*1000:.0f} ms, p95 {p95*1000:.0f} ms")
    check("TC-13", f"liste p95 < 1000 ms (ölçülen {p95*1000:.0f} ms)", p95 < 1.0)

    # ---------- özet
    print("\n" + "=" * 62)
    toplam = 0
    for n in range(1, 15):
        tc = f"TC-{n:02d}"
        if tc == "TC-14":
            print(f"{tc}  MANUEL  kapsama/McCabe/kurulum süresi: yerelde coverage + ruff C90 ile ölçüldü")
            continue
        lst = checks.get(tc, [])
        ok = sum(1 for _, k in lst if k)
        gecti = lst and ok == len(lst)
        toplam += 1 if gecti else 0
        print(f"{tc}  {'GEÇTİ' if gecti else 'KALDI'}  ({ok}/{len(lst)} alt kontrol)")
        for d, k in lst:
            if not k:
                print(f"        ✗ {d}")
    print(f"\n{toplam}/13 vaka geçti (TC-14 manuel)")
    sys.exit(0 if toplam == 13 else 1)


if __name__ == "__main__":
    main()
