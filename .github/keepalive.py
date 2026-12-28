"""Visita l'app come farebbe una persona (browser vero), così non va in pausa e la cache della demo resta calda."""
import os
import sys
import time

from playwright.sync_api import sync_playwright

URL = os.environ.get("APP_URL", "").strip()
if not URL:
    sys.exit("Manca APP_URL: aggiungila in GitHub → Settings → Secrets and variables → Actions → Variables.")

MAX_SECONDS = 300   # un risveglio da zero può richiedere qualche minuto


def app_ready(page):
    # su Streamlit Cloud l'app sta in un iframe: si controllano tutti i riquadri della pagina
    for frame in page.frames:
        try:
            if frame.locator(".st-key-topnav").count():
                return True
        except Exception:
            pass
    return False


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=120_000)
    t0 = time.time()
    woke = False
    while time.time() - t0 < MAX_SECONDS:
        # app addormentata: Streamlit mostra un pulsante per risvegliarla
        wake = page.get_by_text("Yes, get this app back up!")
        if wake.count():
            wake.first.click()
            woke = True
            print("App risvegliata")
            time.sleep(10)
            continue
        if app_ready(page):
            print(f"App pronta dopo {time.time() - t0:.0f} s")
            break
        time.sleep(3)
    else:
        browser.close()
        sys.exit("L'app non è comparsa entro %d secondi (risvegliata: %s)" % (MAX_SECONDS, woke))
    time.sleep(20)   # lascia il tempo al riscaldamento della cache di partire
    browser.close()
