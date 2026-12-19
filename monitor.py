import os
import json
import requests
from datetime import datetime, date
from zoneinfo import ZoneInfo

print("===== 예약 감시 프로그램 시작 =====", flush=True)

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

API_URL = "https://m.booking.naver.com/graphql"

BOOKING_URL = (
    "https://m.booking.naver.com/booking/12/"
    "bizes/1595334/items/8311623"
)

BUSINESS_ID = "1595334"
ITEM_ID = "8311623"

START_DATE = date(2026, 12, 19)
END_DATE = date(2026, 12, 25)

STATE_FILE = "reservation_state.json"

KST = ZoneInfo("Asia/Seoul")

QUERY = """
query hourlySchedule($scheduleParams: ScheduleParams) {
  schedule(input: $scheduleParams) {
    bizItemSchedule {
      hourly {
        unitStartDateTime
        unitStartTime
        unitStock
        bookingCount
        occupiedBookingCount
        stock
        isSaleDay
        isUnitSaleDay
      }
    }
  }
}
"""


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


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return set(data.get("slots", []))
    except (FileNotFoundError, ValueError, TypeError):
        return set()


def save_state(slots):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(
            {"slots": sorted(slots)},
            f,
            ensure_ascii=False,
            indent=2
        )


def check_date(session, target_date, now):

    date_str = target_date.isoformat()

    payload = {
        "operationName": "hourlySchedule",
        "query": QUERY,
        "variables": {
            "scheduleParams": {
                "businessId": BUSINESS_ID,
                "bizItemId": ITEM_ID,
                "startDateTime": f"{date_str}T00:00:00",
                "endDateTime": f"{date_str}T23:59:59"
            }
        }
    }

    response = session.post(
        API_URL,
        json=payload,
        timeout=20
    )

    response.raise_for_status()

    data = response.json()

    if data.get("errors"):
        raise ValueError(str(data["errors"])[:300])

    schedule = data.get("data", {}).get("schedule")

    if not isinstance(schedule, dict):
        raise ValueError("예약 일정 데이터 없음")

    biz_schedule = schedule.get("bizItemSchedule")

    if not isinstance(biz_schedule, dict):
        raise ValueError("상품 일정 데이터 없음")

    hourly = biz_schedule.get("hourly")

    if not isinstance(hourly, list):
        raise ValueError("회차 데이터 없음")

    available = []

    for item in hourly:

        if not item.get("isSaleDay", False):
            continue

        if not item.get("isUnitSaleDay", False):
            continue

        start = item.get("unitStartDateTime")

        if not start:
            continue

        slot_time = datetime.fromisoformat(
            start.replace("Z", "+00:00")
        )

        if slot_time.tzinfo is None:
            slot_time = slot_time.replace(tzinfo=KST)

        slot_time = slot_time.astimezone(KST)

        if slot_time <= now:
            continue

        stock = item.get("stock")
        booked = item.get("bookingCount")
        occupied = item.get("occupiedBookingCount")

        values = (stock, booked, occupied)

        if not all(
            isinstance(value, int) and not isinstance(value, bool)
            for value in values
        ):
            continue

        remaining = stock - booked - occupied

        if remaining > 0:

            available.append({
                "id": slot_time.isoformat(),
                "date": slot_time.strftime("%Y-%m-%d"),
                "time": slot_time.strftime("%H:%M"),
                "remaining": remaining
            })

    return available


def main():

    print("===== main 함수 실행 =====", flush=True)

    now = datetime.now(KST)

    print("현재 한국시간:", now, flush=True)

    old_slots = load_state()
    current_slots = set()
    new_alerts = []
    failed_dates = set()

    session = requests.Session()

    session.headers.update({
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0"
    })

    start = max(now.date(), START_DATE)

    if start > END_DATE:
        print("감시 기간이 종료되었습니다.", flush=True)
        save_state(old_slots)
        return

    current_date = start

    while current_date <= END_DATE:

        print(
            f"\n===== {current_date} 조회 시작 =====",
            flush=True
        )

        try:
            slots = check_date(
                session,
                current_date,
                now
            )

            print(
                f"{current_date}: 잔여석 있는 회차 {len(slots)}개",
                flush=True
            )

            for slot in slots:

                slot_id = slot["id"]

                current_slots.add(slot_id)

                print(
                    f"잔여석 발견: {slot['date']} "
                    f"{slot['time']} "
                    f"{slot['remaining']}석",
                    flush=True
                )

                if slot_id not in old_slots:
                    new_alerts.append(slot)

        except Exception as e:

            failed_dates.add(current_date.isoformat())

            print(
                f"{current_date}: 조회 실패 - {e}",
                flush=True
            )

        current_date = date.fromordinal(
            current_date.toordinal() + 1
        )

    # 조회 실패한 날짜의 이전 상태 보존
    for slot_id in old_slots:
        if slot_id[:10] in failed_dates:
            current_slots.add(slot_id)

    if new_alerts:

        lines = [
            "🔥 네이버 예약 잔여석 발견!",
            ""
        ]

        for slot in new_alerts:
            lines.append(
                f"📅 {slot['date']} "
                f"🕐 {slot['time']} "
                f"잔여 {slot['remaining']}석"
            )

        lines.extend([
            "",
            "⚠️ API 기준 잔여석입니다.",
            "실제 예약 가능 여부는 확인이 필요합니다.",
            "",
            BOOKING_URL
        ])

        send_telegram("\n".join(lines))

        print(
            "텔레그램 알림 전송 완료",
            flush=True
        )

    else:
        print(
            "새롭게 발견된 잔여석 없음",
            flush=True
        )

    save_state(current_slots)

    if failed_dates:
        print(
            "일부 날짜 조회 실패:",
            sorted(failed_dates),
            flush=True
        )

    print(
        "===== 예약 감시 완료 =====",
        flush=True
    )


if __name__ == "__main__":
    print("===== 프로그램 진입 확인 =====", flush=True)
    main()
