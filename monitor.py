from playwright.sync_api import sync_playwright
import requests
import os

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

URL = "https://m.booking.naver.com/booking/12/bizes/1595334/items/8311623?area=bmp&lang=ko&map-search=1&service-target=map-pc&startDateTime=2026-12-21T00%3A00%3A00%2B09%3A00&theme=place"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)

    page = browser.new_page()

    page.goto(URL, wait_until="networkidle")

    text = page.locator("body").inner_text()

    print(text[:3000])

    browser.close()

    blocked_words = [
        "예약 가능한 시간이 없습니다",
        "매진되어 예약 할 수 없습니다",
        "매진"
    ]

    available = True

    for word in blocked_words:
        if word in text:
            available = False

    if available:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={
                "chat_id": CHAT_ID,
                "text": f"🔥 취소표 가능성 발견!\n\n{URL}"
            }
        )
