"""KampusSes uçtan uca (E2E) tarayıcı testleri - Playwright.

Kullanım:
  py e2e/e2e_testleri.py https://kampusses-web.onrender.com
  py e2e/e2e_testleri.py http://localhost:3000        (yerelde)
  py e2e/e2e_testleri.py <adres> --goster              (tarayıcıyı görerek)

4 senaryo: E2E-1 kayıt+çıkış+giriş, E2E-2 fotoğraflı bildirim,
E2E-3 destek+yorum, E2E-4 birim sorumlusu durum değiştirir.
Demo hesapları gerekir (SEED_DEMO=true). Parola: Kampus.2026
"""
import base64
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000").rstrip("/")
GOSTER = "--goster" in sys.argv
PAROLA = "Kampus.2026"
ZAMAN = str(int(time.time()))
BASLIK = f"E2E test bildirimi {ZAMAN}"
# 1x1 geçerli PNG
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
)
sonuclar = []


def giris(page, eposta, parola=PAROLA):
    page.goto(f"{BASE}/auth.html")
    page.fill("#loginEmail", eposta)
    page.fill("#loginPassword", parola)
    page.click("#loginFormElement button[type=submit]")
    page.wait_for_url("**/dashboard.html", timeout=90000)


def cikis(page):
    page.evaluate("localStorage.clear()")


def senaryo(ad):
    def sar(fn):
        def calis(browser):
            ctx = browser.new_context()
            page = ctx.new_page()
            page.set_default_timeout(60000)
            t0 = time.time()
            try:
                fn(page)
                sonuclar.append((ad, True, "", time.time() - t0))
            except Exception as e:  # noqa: BLE001
                page.screenshot(path=str(Path(tempfile.gettempdir()) / f"{ad}.png"))
                sonuclar.append((ad, False, str(e).splitlines()[0][:150], time.time() - t0))
            ctx.close()
        calis.ad = ad
        return calis
    return sar


@senaryo("E2E-1 kayit-cikis-giris")
def e2e1(page):
    eposta = f"e2e{ZAMAN}@istun.edu.tr"
    page.goto(f"{BASE}/auth.html")
    page.click("text=Kayıt Olun")
    page.fill("#regUsername", f"e2e{ZAMAN}")
    page.fill("#regEmail", eposta)
    page.fill("#regPassword", PAROLA)
    page.click("#registerFormElement button[type=submit]")
    page.wait_for_url("**/dashboard.html")
    cikis(page)
    giris(page, eposta)
    assert page.evaluate("localStorage.getItem('authToken')"), "token yok"
    # Yanlış parola hata göstermeli
    cikis(page)
    page.goto(f"{BASE}/auth.html")
    page.fill("#loginEmail", eposta)
    page.fill("#loginPassword", "yanlis-parola-1")
    page.click("#loginFormElement button[type=submit]")
    page.wait_for_function("document.getElementById('loginError').textContent.trim().length > 0")


@senaryo("E2E-2 fotografli bildirim")
def e2e2(page):
    giris(page, "ayse@kampusses.local")
    page.goto(f"{BASE}/report-form.html")
    page.wait_for_function("document.getElementById('category').options.length > 1")
    page.fill("#title", BASLIK)
    page.select_option("#category", index=1)
    page.fill("#location", "B Blok 3. kat")
    page.fill("#description", "Otomatik E2E testi için oluşturulan bildirim.")
    foto = Path(tempfile.gettempdir()) / "e2e.png"
    foto.write_bytes(PNG)
    page.set_input_files("#files", str(foto))
    page.click("#submitBtn")
    page.wait_for_url("**/report-detail.html?id=*")
    page.wait_for_function(
        "t => document.getElementById('reportContent').innerText.includes(t)", arg=BASLIK)
    # B-02 denetimi: dosya gerçekten eklendi mi?
    page.wait_for_selector("#reportContent a[href*='media'], #reportContent img", timeout=15000)
    global RAPOR_URL
    RAPOR_URL = page.url.replace(BASE, "")


RAPOR_URL = None


@senaryo("E2E-3 destek-yorum")
def e2e3(page):
    assert RAPOR_URL, "E2E-2 başarısız olduğu için bildirim yok"
    giris(page, "mehmet@kampusses.local")
    page.goto(f"{BASE}{RAPOR_URL}")
    page.wait_for_selector("#supportBtn")
    onceki = int(page.inner_text("#supportCount"))
    page.click("#supportBtn")
    page.wait_for_function(f"Number(document.getElementById('supportCount').textContent) == {onceki + 1}")
    page.fill("#commentForm textarea", "E2E yorumu: ben de yaşıyorum.")
    page.click("#commentForm button[type=submit]")
    page.wait_for_function("document.getElementById('commentsContainer')?.innerText.includes('E2E yorumu')")


@senaryo("E2E-4 birim durum degistirir")
def e2e4(page):
    assert RAPOR_URL, "E2E-2 başarısız olduğu için bildirim yok"
    giris(page, "bilgiislem@kampusses.local")
    page.goto(f"{BASE}{RAPOR_URL}")
    page.wait_for_selector("#statusForm")
    page.select_option("#newStatus", index=0)
    page.fill("#statusNote", "E2E: inceleme başladı.")
    page.click("#statusForm button")
    page.wait_for_function("document.getElementById('timeline')?.innerText.includes('E2E: inceleme')")
    # Öğrenci yeni durumu görmeli
    cikis(page)
    giris(page, "ayse@kampusses.local")
    page.goto(f"{BASE}{RAPOR_URL}")
    page.wait_for_function("document.getElementById('timeline')?.innerText.includes('E2E: inceleme')")


if __name__ == "__main__":
    print(f"E2E hedef: {BASE}")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not GOSTER)
        for s in (e2e1, e2e2, e2e3, e2e4):
            s(browser)
        browser.close()
    print()
    for ad, ok, hata, sn in sonuclar:
        print(f"{'GEÇTİ' if ok else 'KALDI'}  {ad}  ({sn:.1f} sn) {hata}")
    gecen = sum(1 for r in sonuclar if r[1])
    print(f"\n{gecen}/{len(sonuclar)} senaryo geçti")
    sys.exit(0 if gecen == len(sonuclar) else 1)
