"""Visita l'app come farebbe una persona (browser vero), così non va in pausa e la cache della demo resta calda."""
import os
import sys
import time

from playwright.sync_api import sync_playwright

URL = os.environ.get("APP_URL", "").strip()
if not URL:
    sys.exit("Manca APP_URL: aggiungila in GitHub → Settings → Secrets and variables → Actions → Variables.")

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=120_000)
    t0 = time.time()
    while time.time() - t0 < 150:
        # app addormentata: Streamlit mostra un pulsante per risvegliarla
        wake = page.get_by_text("Yes, get this app back up!")
        if wake.count():
            wake.first.click()
            print("App risvegliata")
            time.sleep(5)
        # app pronta: compare il menu
        if page.locator(".st-key-topnav").count():
            print(f"App pronta dopo {time.time() - t0:.0f} s")
            break
        time.sleep(2)
    else:
        browser.close()
        sys.exit("L'app non è comparsa entro 150 secondi")
    time.sleep(20)   # lascia il tempo al riscaldamento della cache di partire
    browser.close()
