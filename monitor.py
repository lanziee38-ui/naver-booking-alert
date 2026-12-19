"""Naver Booking public-state and availability monitor.

Only reports observed public page signals, never treats API stock as a guaranteed booking.
"""
import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

KST = ZoneInfo("Asia/Seoul")
START_DATE = date(2026, 12, 19)
END_DATE = date(2026, 12, 25)
BUSINESS_ID = "1595334"
ITEM_ID = "8311623"
URL = (
    "https://m.booking.naver.com/booking/12/bizes/1595334/items/8311623"
    "?area=bmp&lang=ko&map-search=1&service-target=map-pc"
    "&startDateTime=2026-12-21T00%3A00%3A00%2B09%3A00&theme=place"
)
API_URL = "https://m.booking.naver.com/graphql"
STATE_FILE = Path("reservation_state.json")
QUERY = """query hourlySchedule($scheduleParams: ScheduleParams) {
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
}"""


def session_factory():
    session = requests.Session()
    session.headers.update({
        "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
        "User-Agent": "Mozilla/5.0 (compatible; ReservationStatusMonitor/1.0)",
    })
    return session


def read_state():
    if not STATE_FILE.exists():
        return {"initialized": False, "stocks": {}, "last_known_page": None}
    try:
        raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("stocks"), dict):
            return {
                "initialized": bool(raw.get("initialized", False)),
                "stocks": raw["stocks"],
                "last_known_page": raw.get("last_known_page"),
            }
    except (OSError, json.JSONDecodeError):
        pass
    return {"initialized": False, "stocks": {}, "last_known_page": None}


def write_state(state):
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def parse_page_state(html_text, resolved_url=""):
    """OPEN_SIGNAL / CLOSED_SIGNAL / UNKNOWN. Do not equate raw stock with openness."""
    if "nid.naver.com" in resolved_url or (
        "ID or phone number" in html_text and "Password" in html_text
    ):
        return "UNKNOWN", "로그인 화면"
    if any(word in html_text for word in (
        "운영하지 않는 예약 페이지", "예약 페이지를 운영하지 않습니다",
        "현재 예약을 진행하지 않습니다", "운영하지 않는 예약페이지",
    )):
        return "CLOSED_SIGNAL", "운영 중지 안내문 확인"
    match = re.search(r'"bookableSettingJson"\s*:\s*(\{[^{}]*\})', html_text)
    if not match:
        return "UNKNOWN", "공개 예약 설정값 없음"
    try:
        settings = json.loads(match.group(1))
    except json.JSONDecodeError:
        return "UNKNOWN", "예약 설정 파싱 실패"
    if settings.get("isPaused") is True or settings.get("isOpened") is False:
        return "CLOSED_SIGNAL", "예약 중지/미오픈 설정값"
    if settings.get("isPaused") is False and settings.get("isOpened") is True:
        # SSR tenant business data absence means we cannot assert an open page.
        if re.search(r'"business\([^\n]*?\)"\s*:\s*null', html_text):
            return "UNKNOWN", "사업장 상태값 없음"
        return "OPEN_SIGNAL", "공개 설정값으로 오픈 신호 확인 (예약 확정 아님)"
    return "UNKNOWN", "오픈 여부 불명확"


def check_page(session):
    try:
        response = session.get(
            URL,
            timeout=20,
            allow_redirects=True
        )

        print("===== 예약창 진단 =====", flush=True)
        print("HTTP 상태:", response.status_code, flush=True)
        print("최종 주소:", response.url, flush=True)
        print("HTML 크기:", len(response.content), flush=True)

        html = response.text

        print("예약 설정값 존재:", "bookableSettingJson" in html)
        print("isOpened 존재:", '"isOpened"' in html)
        print("운영중지 문구 존재:", "운영하지 않는 예약 페이지" in html)
        print("Apollo 데이터 존재:", "__APOLLO_STATE__" in html)

        print("======================", flush=True)

        response.raise_for_status()

        return parse_page_state(
            html,
            response.url
        )

    except requests.RequestException as e:
        return "UNKNOWN", f"페이지 요청 실패: {type(e).__name__}"


def check_slots(session, target_date, now):
    dt = target_date.isoformat()
    data = {
        "operationName": "hourlySchedule",
        "query": QUERY,
        "variables": {"scheduleParams": {
            "businessId": BUSINESS_ID,
            "bizItemId": ITEM_ID,
            "startDateTime": f"{dt}T00:00:00",
            "endDateTime": f"{dt}T23:59:59",
        }},
    }
    response = session.post(API_URL, json=data, timeout=20)
    response.raise_for_status()
    payload = response.json()
    if payload.get("errors"):
        raise ValueError("GraphQL 오류: " + str(payload["errors"])[:180])
    schedule = ((payload.get("data") or {}).get("schedule") or {})
    hourly = ((schedule.get("bizItemSchedule") or {}).get("hourly"))
    if not isinstance(hourly, list):
        raise ValueError("hourly 데이터가 없음")
    slots = {}
    for item in hourly:
        if not isinstance(item, dict):
            continue
        if item.get("isSaleDay") is not True or item.get("isUnitSaleDay") is not True:
            continue
        raw_time = item.get("unitStartDateTime")
        if not isinstance(raw_time, str):
            continue
        try:
            started = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
        except ValueError:
            continue
        if started.tzinfo is None:
            started = started.replace(tzinfo=KST)
        started = started.astimezone(KST)
        if started <= now or started.date() != target_date:
            continue
        counts = [item.get(field) for field in (
            "stock", "bookingCount", "occupiedBookingCount"
        )]
        if not all(type(x) is int and x >= 0 for x in counts):
            continue
        remaining = max(0, counts[0] - counts[1] - counts[2])
        slots[started.isoformat()] = remaining
    return slots


def notify(message):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        raise RuntimeError("Application secrets TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID가 없습니다")
    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat, "text": message}, timeout=20,
    )
    response.raise_for_status()
    result = response.json()
    if result.get("ok") is not True:
        raise RuntimeError("텔레그램 응답 오류")


def main():
    now = datetime.now(KST)
    print("시작:", now.isoformat(), flush=True)
    previous = read_state()
    session = session_factory()
    page_status, page_reason = check_page(session)
    print("예약창:", page_status, "-", page_reason, flush=True)

    # Preserve last reliable open/closed signal through periods of UNKNOWN.
    previous_known = previous["last_known_page"]
    new_known = previous_known
    if page_status != "UNKNOWN":
        new_known = page_status

    old = previous["stocks"]
    updated = dict(old)
    increases = []
    succeeded = 0
    for_rest = []
    if now.date() <= END_DATE:
        start = max(START_DATE, now.date())
        day = start
        while day <= END_DATE:
            try:
                slots = check_slots(session, day, now)
                succeeded += 1
                # Clear only successfully fetched day; leave failures unchanged.
                updated = {k: v for k, v in updated.items() if k[:10] != day.isoformat()}
                updated.update(slots)
                for slot_id, qty in slots.items():
                    prev_qty = old.get(slot_id, 0)
                    if previous["initialized"] and qty > prev_qty:
                        increases.append((slot_id, prev_qty, qty))
                print(f"{day}: 조회 성공, 모델상 잔여 >0 회차 {sum(v>0 for v in slots.values())}", flush=True)
            except (requests.RequestException, ValueError, TypeError) as exc:
                print(f"{day}: 조회 실패: {exc}", flush=True)
                for_rest.append(day.isoformat())
            day += timedelta(days=1)
    else:
        print("감시 대상 날짜 종료: 일정 조회 생략", flush=True)

    messages = []
    if page_status == "OPEN_SIGNAL" and (
        previous_known == "CLOSED_SIGNAL" or not previous["initialized"]
    ):
        messages.append(
            "🚨 예약창 오픈 신호 감지!\n"
            "공개 설정값으로 확인했으며 실제 예약 가능 여부는 보장되지 않습니다.\n" + URL
        )
    if increases:
        lines = ["🎟️ API 기준 잔여 재고 증가 감지", "실제 예약 가능 여부는 별도로 확인해야 합니다."]
        for slot_id, before, after in sorted(increases)[:25]:
            display = datetime.fromisoformat(slot_id).strftime("12월 %d일 %H:%M")
            lines.append(f"{display}: {before}석 → {after}석")
        if len(increases) > 25:
            lines.append(f"외 {len(increases)-25}개 회차")
        lines.extend([f"예약창 관측 상태: {page_status}", URL])
        messages.append("\n".join(lines))
    for message in messages:
        notify(message)
        print("텔레그램 메시지 발송 완료", flush=True)

    previous["last_known_page"] = new_known
    previous["stocks"] = updated
    previous["initialized"] = True
    write_state(previous)
    print(f"완료: 날짜 조회 성공={succeeded}, 실패={len(for_rest)}, 알림={len(messages)}", flush=True)


if __name__ == "__main__":
    main()
