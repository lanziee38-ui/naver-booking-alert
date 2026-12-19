import os
import json
import requests
from datetime import datetime, date
from zoneinfo import ZoneInfo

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
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {"slots": []}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)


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
        raise ValueError(str(data["errors"]))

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
        ).astimezone(ZoneInfo("Asia/Seoul"))

        if slot_time <= now:
            continue

        stock = item.get("stock")
        booked = item.get("bookingCount")
        occupied = item.get("occupiedBookingCount")
