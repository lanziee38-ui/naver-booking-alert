from playwright.sync_api import sync_playwright
import requests
import os
import re

# 텔레그램 설정
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# 네이버 예약 주소
URL = (
    "https://m.booking.naver.com/booking/12/"
    "bizes/1595334/items/8311623"
    "?area=bmp&lang=ko&map-search=1"
    "&service-target=map-pc"
    "&startDateTime=2026-12-21T00%3A00%3A00%2B09%3A00"
    "&theme=place"
)

# 감시 날짜
DAYS = list(range(18, 26))


def send_telegram(message):
    response = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        json={
            "chat_id": CHAT_ID,
            "text": message
        },
        timeout=20
    )
    response.raise_for_status()


def check_reservation():

    with sync_playwright() as p:

        browser = p.chromium.launch(headless=True)

        try:
            page = browser.new_page(
                locale="ko-KR",
                timezone_id="Asia/Seoul"
            )

            page.goto(
                URL,
                wait_until="domcontentloaded",
                timeout=60000
            )

            page.wait_for_timeout(5000)

            text = page.locator("body").inner_text()

            print("===== 페이지 내용 =====")
            print(text[:3000])
            print("======================")

            # 1. 로그인 화면 확인
            if (
                "ID or phone number" in text
                and "Password" in text
            ):
                print("로그인 화면 감지")
                print("예약 상태 확인 불가")
                return

            # 2. 예약창 운영 중지 확인
            closed_words = [
                "운영하지 않는 예약 페이지",
                "예약 페이지를 운영하지 않습니다",
                "현재 예약을 진행하지 않습니다"
            ]

            for word in closed_words:
                if word in text:
                    print("예약창 닫힘")
                    return

            # 3. 날짜별 상태 확인
            lines = [
                line.strip()
                for line in text.splitlines()
                if line.strip()
            ]

            available_days = []
            checked_days = []

            for index, line in enumerate(lines):

                if not re.fullmatch(
                    r"(18|19|20|21|22|23|24|25)",
                    line
                ):
                    continue

                day = int(line)

                next_lines = lines[index + 1:index + 3]
                status = " ".join(next_lines)

                if "매진" in status:
                    checked_days.append(day)

                elif re.search(
                    r"예약\s*가능|잔여\s*\d+|예약하기",
                    status
                ):
                    available_days.append(day)

            # 4. 결과 확인
            if available_days:

                dates = ", ".join(
                    f"12월 {day}일"
                    for day in sorted(set(available_days))
                )

                message = (
                    "🔥 예약 가능 표시 발견!\n\n"
                    f"날짜: {dates}\n\n"
                    "예약창에서 실제 예약 가능 여부를 확인하세요.\n\n"
                    f"{URL}"
                )

                send_telegram(message)

                print("텔레그램 알림 전송 완료")

            elif checked_days:

                print("확인된 날짜는 매진 상태")
                print("알림 전송 안 함")

            else:

                print("예약 상태 확인 불가")
                print("알림 전송 안 함")

        finally:
            browser.close()


if __name__ == "__main__":

    try:
        check_reservation()

    except Exception as e:
        print(f"오류 발생: {e}")
        raise
