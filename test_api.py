import json
import requests

API_URL = "https://m.booking.naver.com/graphql"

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

session = requests.Session()

session.headers.update({
    "Accept": "application/json",
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0"
})

for day in range(18, 26):

    date = f"2026-12-{day:02d}"

    payload = {
        "operationName": "hourlySchedule",
        "query": QUERY,
        "variables": {
            "scheduleParams": {
                "businessId": "1595334",
                "bizItemId": "8311623",
                "startDateTime": f"{date}T00:00:00",
                "endDateTime": f"{date}T23:59:59"
            }
        }
    }

    print(f"\n===== {date} =====")

    try:
        response = session.post(
            API_URL,
            json=payload,
            timeout=20
        )

        print("HTTP 상태:", response.status_code)

        data = response.json()

        if "errors" in data:
            print("GraphQL 오류:", json.dumps(
                data["errors"],
                ensure_ascii=False
            )[:1000])
            continue

        schedule = (
            data.get("data", {})
            .get("schedule") or {}
        )

        biz_schedule = schedule.get("bizItemSchedule") or {}

        hourly = biz_schedule.get("hourly") or []

        print("회차 수:", len(hourly))

        for item in hourly:
            print(json.dumps(item, ensure_ascii=False))

    except Exception as e:
        print("조회 실패:", type(e).__name__, str(e)[:200])
