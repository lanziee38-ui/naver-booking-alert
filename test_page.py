"""One-off browser check. No Telegram messages, credentials, or cookies."""
from playwright.sync_api import sync_playwright

URL = (
    'https://m.booking.naver.com/booking/12/bizes/1595334/items/8311623'
    '?area=bmp&lang=ko&map-search=1&service-target=map-pc'
    '&startDateTime=2026-12-21T00%3A00%3A00%2B09%3A00&theme=place'
)

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(headless=True)
    try:
        page = browser.new_page(locale='ko-KR', timezone_id='Asia/Seoul')
        response = page.goto(URL, wait_until='domcontentloaded', timeout=60000)
        page.wait_for_timeout(4000)
        content = page.locator('body').inner_text(timeout=15000)
        print('===== Browser diagnosis =====', flush=True)
        print('HTTP:', response.status if response else 'unknown', flush=True)
        print('Final URL:', page.url.split('?')[0], flush=True)
        print('Title:', page.title(), flush=True)
        print('Body excerpt:', content[:2500], flush=True)
        closed = any(word in content for word in (
            '운영하지 않는 예약 페이지',
            '예약 페이지를 운영하지 않습니다',
            '현재 예약을 진행하지 않습니다',
            '운영하지 않는 예약페이지',
        ))
        login = ('nid.naver.com' in page.url or
                 ('아이디 또는 전화번호' in content and '비밀번호' in content) or
                 ('ID or phone number' in content and 'Password' in content))
        # Calendar presence alone is not proof that booking can be completed.
        calendar_signal = ('매진' in content and any(str(day) in content for day in range(19, 26)))
        if login:
            state = 'LOGIN_OR_AUTH'
        elif closed:
            state = 'CLOSED'
        elif calendar_signal:
            state = 'CALENDAR_VISIBLE'
        else:
            state = 'UNKNOWN'
        print('Observed state:', state, flush=True)
        print('===== End diagnosis =====', flush=True)
    finally:
        browser.close()
