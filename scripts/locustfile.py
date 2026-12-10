"""NFR-07 yük testi: 50 eşzamanlı kullanıcı, okuma ağırlıklı (liste/detay/arama/benim bildirimlerim).

Giriş test başında YALNIZCA BİR KEZ yapılır ve token tüm sanal kullanıcılar tarafından paylaşılır;
50 kullanıcının aynı anda parola doğrulaması (CPU ağırlıklı) bu testin konusu değildir.

Kullanım (önce scripts/toplu_veri.py ile 2000 kayıt yükleyin):
  py -m pip install locust
  py -m locust -f scripts/locustfile.py --headless -u 50 -r 5 -t 2m --host https://kampusses-api.onrender.com/api --csv locust_sonuc
Hedef: p95 < 1000 ms, hata oranı < %1.
"""
import random

import requests
from locust import HttpUser, between, events, task

ORTAK = {"token": None, "ids": []}


@events.test_start.add_listener
def hazirlik(environment, **kwargs):
    api = environment.host.rstrip("/")
    # Ücretsiz Render uykudaysa uyandırmak için uzun zaman aşımı
    r = requests.post(f"{api}/auth/login/", json={"email": "ayse@kampusses.local", "password": "Kampus.2026"}, timeout=120)
    ORTAK["token"] = r.json().get("token") if r.ok else None
    for sayfa in (1, 2, 3):
        r = requests.get(f"{api}/reports/?page={sayfa}", timeout=120)
        if r.ok:
            ORTAK["ids"] += [x["id"] for x in r.json()["results"]]
    print(f"Hazırlık: token {'var' if ORTAK['token'] else 'YOK'}, {len(ORTAK['ids'])} bildirim kimliği")


class Ogrenci(HttpUser):
    wait_time = between(1, 3)

    @property
    def basliklar(self):
        return {"Authorization": f"Token {ORTAK['token']}"} if ORTAK["token"] else {}

    @task(5)
    def liste(self):
        self.client.get(f"/reports/?page={random.randint(1, 20)}", name="/reports/?page=N")

    @task(3)
    def detay(self):
        if ORTAK["ids"]:
            self.client.get(f"/reports/{random.choice(ORTAK['ids'])}/", name="/reports/{id}/", headers=self.basliklar)

    @task(2)
    def ara(self):
        self.client.get("/reports/?search=Wi-Fi", name="/reports/?search")

    @task(1)
    def benim(self):
        self.client.get("/reports/?mine=true", name="/reports/?mine", headers=self.basliklar)
