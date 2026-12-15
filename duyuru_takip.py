import argparse
import json
import os
import sys
import time
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

# --- AYARLAR ---
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("CHAT_ID", "").strip()
KONTROL_ARALIGI_SN = 180  # Yerel sürekli çalışma aralığı (saniye)
KAYIT_DOSYASI = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "gorulen_duyurular.json"
)

SITELER = {
    "Kahramanmaraş Onikişubat HEM": "https://bilgilihem.meb.k12.tr",
    "Kahramanmaraş Dulkadiroğlu HEM": "https://kmarashem.meb.k12.tr",
    "Adıyaman Merkez HEM": "https://adiyamanhem.meb.k12.tr",
    "Adıyaman Besni HEM": "https://besnihalkegitim.meb.k12.tr",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}


def telegram_gonder(mesaj: str) -> bool:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": mesaj,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    try:
        yanit = requests.post(url, json=payload, timeout=15)
        if yanit.status_code == 200:
            return True
        print(f"[TELEGRAM HATASI] Kod: {yanit.status_code} | Detay: {yanit.text}")
        return False
    except requests.RequestException as hata:
        print(f"[BAĞLANTI HATASI] Telegram'a ulaşılamadı: {hata}")
        return False


def kayitlari_yukle() -> set:
    if os.path.exists(KAYIT_DOSYASI):
        with open(KAYIT_DOSYASI, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()


def kayitlari_kaydet(linkler: set) -> None:
    with open(KAYIT_DOSYASI, "w", encoding="utf-8") as f:
        json.dump(sorted(linkler), f, ensure_ascii=False, indent=2)


def duyurulari_cek(site_url: str) -> dict:
    duyurular = {}
    yanit = requests.get(site_url, headers=HEADERS, timeout=20)
    yanit.encoding = yanit.apparent_encoding or "utf-8"
    soup = BeautifulSoup(yanit.text, "html.parser")

    for etiket in soup.find_all("a", href=True):
        tam_link = urljoin(site_url, etiket["href"]).split("#")[0]
        if "/icerikler/" not in tam_link or not tam_link.endswith(".html"):
            continue

        baslik = " ".join(etiket.get_text().split())
        if len(baslik) < 5 or baslik.lower() in {"devamı", "tümü", "detay", "devamını oku"}:
            continue

        if tam_link not in duyurular or len(baslik) > len(duyurular[tam_link]):
            duyurular[tam_link] = baslik

    return duyurular


def tek_kontrol_yap(gorulenler: set, ilk_kurulum: bool) -> int:
    """Siteleri bir kez tarar, yeni duyuruları bildirir ve yeni eklenen sayısını döner."""
    yeni_bulunan_sayisi = 0

    for kurum_adi, site_url in SITELER.items():
        try:
            guncel_duyurular = duyurulari_cek(site_url)
            for link, baslik in guncel_duyurular.items():
                if link not in gorulenler:
                    gorulenler.add(link)
                    yeni_bulunan_sayisi += 1

                    if not ilk_kurulum:
                        mesaj = (
                            f"📢 <b>Yeni Duyuru ({kurum_adi})</b>\n\n"
                            f"{baslik}\n\n"
                            f"🔗 <a href='{link}'>İlanı Görüntüle</a>"
                        )
                        telegram_gonder(mesaj)
                        print(f"[YENİ] {kurum_adi}: {baslik}")

        except Exception as hata:
            print(f"[UYARI] {kurum_adi} taranırken hata oluştu: {hata}")

    if yeni_bulunan_sayisi > 0:
        kayitlari_kaydet(gorulenler)

    return yeni_bulunan_sayisi


def calistir(tek_sefer: bool = False):
    if not BOT_TOKEN or not CHAT_ID:
        print(
            "[HATA] BOT_TOKEN ve CHAT_ID ortam değişkenleri tanımlı değil.",
            file=sys.stderr,
        )
        sys.exit(1)

    ilk_kurulum = not os.path.exists(KAYIT_DOSYASI)
    gorulenler = kayitlari_yukle()
    baslangic_bildirildi = False

    print("Siteler taranıyor, lütfen bekleyin...")

    while True:
        yeni_sayisi = tek_kontrol_yap(gorulenler, ilk_kurulum)

        if ilk_kurulum:
            ilk_kurulum = False
            basarili = telegram_gonder(
                f"✅ <b>Takip Botu Aktif (4 Merkez)</b>\n"
                f"Mevcut {len(gorulenler)} duyuru hafızaya alındı. "
                f"Yeni ilan eklendiğinde bildirim gönderilecek."
            )
            if basarili:
                print(
                    f"Başarılı! Telegram'a aktiflik mesajı gönderildi ({len(gorulenler)} ilan kaydedildi)."
                )
        elif not tek_sefer and not baslangic_bildirildi:
            telegram_gonder(
                f"🔄 <b>Takip Botu Yeniden Başlatıldı</b>\n"
                f"Kayıtlı {len(gorulenler)} duyuru üzerinden takip sürüyor."
            )
            print("Bot yeniden başlatıldı ve Telegram'a bilgi gönderildi.")
        elif tek_sefer and yeni_sayisi == 0:
            print("Yeni duyuru bulunamadı.")

        baslangic_bildirildi = True

        if tek_sefer:
            break

        time.sleep(KONTROL_ARALIGI_SN)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MEB HEM Duyuru Takip Botu")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Siteleri tek sefer tarayıp çıkar (GitHub Actions / cron için).",
    )
    args = parser.parse_args()
    calistir(tek_sefer=args.once)