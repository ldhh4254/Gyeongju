import os
import re
import requests

# 1. 깃허 세팅에 등록해주신 API 인증키 이름인 DATA_GO_KR_KEY를 읽어옵니다.
API_KEY = os.environ.get("DATA_GO_KR_KEY")
if API_KEY:
    # 혹시 복사 붙여넣기 중에 따옴표(")나 공백이 들어갔을 경우를 대비해 깔끔하게 정리합니다.
    API_KEY = API_KEY.strip().strip('"').strip("'")

# 2. 저장할 파일 이름을 지정합니다.
OUTPUT_FILE = "gyeongju_places.md"

# 한 페이지에 받아올 최대 개수 (공공데이터포털 최대값)
ROWS_PER_PAGE = 100
# 안전장치: 페이지를 너무 많이 도는 것을 막습니다.
MAX_PAGES = 30


def clean_html(text):
    """HTML 태그 및 줄바꿈 문자를 깔끔하게 지우거나 다듬어주는 함수입니다."""
    if not text:
        return ""
    text = str(text)
    # 줄바꿈 태그 변환
    text = text.replace("<br />", "\n").replace("<br>", "\n").replace("<br/>", "\n")
    text = text.replace("&nbsp;", " ").replace("&amp;", "&")
    # 나머지 HTML 태그들(<p> 등) 제거
    text = re.sub(r"<[^>]+>", "", text)
    # 앞뒤에 붙은 인용부호 제거 (먹거리 핫플레이스 API는 주소를 "..." 형태로 줍니다)
    text = text.strip().strip('"').strip("'").strip("“”‘’").strip()
    return text.strip()


def looks_like_address(text):
    """값이 실제 주소인지 대략 판별합니다. (핫플레이스 API의 DESC1이 항상 주소는 아니어서 필요합니다)"""
    if not text:
        return False
    if len(text) < 5:
        return False
    return ("경주" in text) or ("경상북도" in text) or ("경북" in text)


def fetch_api_items(url, service_name):
    """지정된 공공데이터 API에서 페이지를 넘겨가며 데이터를 안전하게 가져옵니다."""
    all_items = []
    total_count = None

    for page in range(1, MAX_PAGES + 1):
        params = {
            "serviceKey": API_KEY,
            "pageNo": str(page),
            "numOfRows": str(ROWS_PER_PAGE),
            "_type": "json",
        }
        try:
            response = requests.get(url, params=params, timeout=15)
        except Exception as e:
            print(f"[오류] {service_name} 통신 중 오류 발생: {e}")
            break

        if response.status_code == 403:
            print(f"[경고] {service_name} 권한 오류 (403): 공공데이터포털에서 이 API의 [활용신청]이 완료되었는지 확인해 주세요.")
            break
        if response.status_code != 200:
            print(f"[경고] {service_name} 호출 실패 (응답 코드: {response.status_code})")
            break

        try:
            data = response.json()
        except ValueError:
            print(f"[경고] {service_name} 응답을 JSON으로 읽지 못했습니다.")
            break

        body = data.get("response", {}).get("body", {}) or {}
        if total_count is None:
            try:
                total_count = int(body.get("totalCount") or 0)
            except (TypeError, ValueError):
                total_count = 0

        items = (body.get("items") or {})
        if isinstance(items, dict):
            items = items.get("item", [])
        if isinstance(items, dict):
            items = [items]
        if not items:
            break

        all_items.extend(items)
        print(f"   - {service_name} {page}페이지: {len(items)}개 (누적 {len(all_items)}개 / 전체 {total_count}개)")

        # 더 받아올 데이터가 없으면 종료
        if len(items) < ROWS_PER_PAGE:
            break
        if total_count and len(all_items) >= total_count:
            break

    return all_items


def normalize_menu_item(item):
    """메뉴별 음식점 API(menuRstrtService) 응답을 공통 형태로 바꿉니다."""
    return {
        "title": clean_html(item.get("CON_TITLE")),
        "address": clean_html(item.get("CON_ADDRESS")),
        "phone": clean_html(item.get("CON_PHONE")),
        "summary": clean_html(item.get("CON_SUMMARY")),
        "content": clean_html(item.get("CON_CONTENT")),
        "homepage": clean_html(item.get("CON_HOMEPAGE")),
        "category": clean_html(item.get("CODE_NAME")),
        "keywords": clean_html(item.get("CON_KEYWORDS")),
        "link": clean_html(item.get("linkurl")),
    }


def normalize_hot_item(item):
    """먹거리 핫플레이스 API(eatHtpService) 응답을 공통 형태로 바꿉니다.

    이 API는 필드 이름이 달라서 직접 매핑이 필요합니다.
      - CON_DESC1 : 주소 (예: "경상북도 경주시 북성로 77-1 (북부동)")
      - CON_DESC2 : 전화번호
      - CON_CONTENT : 상세 설명 (비어 있는 경우가 많음)
      - AREA_NAME : 분류/구역 (예: 디저트, 황리단길 ...)
      - LINKURL : 경주시 문화관광 페이지 주소 (앞에 http:// 가 없는 형태)
    """
    desc1 = clean_html(item.get("CON_DESC1"))
    address = desc1 if looks_like_address(desc1) else ""
    note = "" if (not desc1 or address) else desc1

    link = clean_html(item.get("LINKURL"))
    if link and not link.startswith("http"):
        link = "https://" + link.lstrip("/")

    return {
        "title": clean_html(item.get("CON_TITLE")),
        "address": address,
        "phone": clean_html(item.get("CON_DESC2")),
        "summary": "",
        "content": clean_html(item.get("CON_CONTENT")),
        "homepage": link,
        "category": clean_html(item.get("AREA_NAME")),
        # SRC_TITLE은 사진 설명/파일명이라 문서에 넣기엔 잡음이 많아 비워 둡니다.
        "keywords": "",
        "link": "",
        "note": note,
    }


def merge_record(index, records, record):
    """같은 상호명이 이미 있으면 빈 칸만 채워 넣고, 없으면 새로 추가합니다."""
    title = record["title"]
    if not title:
        return
    if title in index:
        existing = index[title]
        for key in ("address", "phone", "summary", "content", "homepage", "category", "keywords", "note"):
            if not existing.get(key) and record.get(key):
                existing[key] = record[key]
        return
    index[title] = record
    records.append(record)


def fetch_data():
    if not API_KEY:
        print("경고: DATA_GO_KR_KEY 설정이 없습니다. 샘플 데이터를 생성합니다.")
        create_sample_file()
        return

    records = []
    index = {}

    # 1) 첫 번째 API: 경주시 메뉴별 음식점 정보
    url_menu = "https://apis.data.go.kr/5050000/menuRstrtService/getMenuRstrt"
    print("1. 메뉴별 음식점 정보 가져오는 중...")
    items_menu = fetch_api_items(url_menu, "메뉴별 음식점 API")
    for item in items_menu:
        merge_record(index, records, normalize_menu_item(item))

    # 2) 두 번째 API: 경주시 먹거리 핫플레이스 정보
    url_hot = "https://apis.data.go.kr/5050000/eatHtpService/getEatHtp"
    print("2. 먹거리 핫플레이스 정보 가져오는 중...")
    items_hot = fetch_api_items(url_hot, "먹거리 핫플레이스 API")
    for item in items_hot:
        merge_record(index, records, normalize_hot_item(item))

    no_address = [r for r in records if not r["address"] or r["address"] == "주소 정보 없음"]

    if records:
        write_markdown_file(records)
        print(
            f"[성공] 총 {len(records)}곳을 {OUTPUT_FILE} 파일에 정리했습니다. "
            f"(메뉴별 음식점 {len(items_menu)}건 + 먹거리 핫플레이스 {len(items_hot)}건, "
            f"주소 없음 {len(no_address)}곳)"
        )
        if no_address:
            print("[참고] 주소가 비어 있는 곳: " + ", ".join(r["title"] for r in no_address[:20]))
    else:
        # API가 빈 결과를 주면 기존 파일을 덮어쓰지 않고 실패로 알립니다.
        print("[오류] API에서 데이터를 받지 못했습니다. 기존 파일을 그대로 둡니다.")
        raise SystemExit(1)


def write_markdown_file(records):
    """가져온 데이터를 NotebookLM이 가장 좋아하는 깔끔한 마크다운 문서로 작성합니다."""
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("# 🌸 경주 맛집 및 카페 정보\n\n")
        f.write(
            "공공데이터포털 경주시 API(메뉴별 음식점 정보 · 먹거리 핫플레이스 정보)를 통해 "
            "실시간으로 수집된 경주 맛집 및 핫플레이스 목록입니다. "
            "NotebookLM이 이해하기 쉽도록 정돈되어 있습니다.\n\n"
        )

        for index, record in enumerate(records, 1):
            title = record["title"] or "이름 없음"
            address = record["address"] or "주소 정보 없음"

            f.write(f"### {index}. {title}\n")
            f.write(f"- 📍 **주소**: {address}\n")

            if record.get("category"):
                f.write(f"- 🏷️ **분류**: {record['category']}\n")

            if record.get("phone"):
                f.write(f"- ☎️ **전화**: {record['phone']}\n")

            summary = record.get("summary") or ""
            if summary:
                f.write("- 📝 **주요 정보 및 메뉴**:\n")
                for line in summary.split("\n"):
                    if line.strip():
                        clean_line = line.strip().lstrip("-").strip()
                        f.write(f"  - {clean_line}\n")

            content = record.get("content") or ""
            if content and content != summary:
                lines = [line.strip() for line in content.split("\n") if line.strip()]
                if len(lines) > 1:
                    f.write("- 🔍 **상세 설명**:\n")
                    for line in lines:
                        f.write(f"  - {line}\n")
                else:
                    f.write(f"- 🔍 **상세 설명**: {lines[0]}\n")

            if record.get("note"):
                f.write(f"- ℹ️ **참고**: {record['note']}\n")

            if record.get("keywords"):
                f.write(f"- 🔖 **키워드**: {record['keywords']}\n")

            homepage = record.get("homepage") or ""
            if homepage:
                f.write(f"- 🔗 **관련 웹사이트**: [{title} 바로가기]({homepage})\n")

            f.write("\n---\n\n")


def create_sample_file():
    """API 연동 전이나 키가 작동하지 않을 때 생성되는 샘플 파일입니다."""
    sample_items = [
        {
            "title": "경주 맷돌순두부 (샘플)",
            "address": "경상북도 경주시 북군길 9",
            "summary": "대표메뉴 : 순두부찌개, 파전\n영업시간 : 08:00 - 21:00",
            "content": "경주 보문단지 근처에서 유명한 맷돌 순두부 전문점입니다.",
        },
        {
            "title": "황남아덴 Aden (샘플 카페)",
            "address": "경상북도 경주시 첨성로99번길 22",
            "summary": "대표메뉴 : 아덴커피, 긍정빵\n영업시간 : 10:00 - 22:00",
            "content": "황리단길에 위치한 아름다운 정원이 있는 한옥 대형 카페입니다.",
        },
    ]

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("# 🌸 경주 맛집 및 카페 정보 (샘플 데이터)\n\n")
        f.write("> **안내**: API 연동 과정에서 오류가 있거나 대기 시간일 때 생성되는 예시 데이터입니다.\n\n")

        for index, item in enumerate(sample_items, 1):
            f.write(f"### {index}. {item['title']}\n")
            f.write(f"- 📍 **주소**: {item['address']}\n")
            f.write("- 📝 **주요 정보 및 메뉴**:\n")
            for line in item["summary"].split("\n"):
                f.write(f"  - {line}\n")
            f.write(f"- 🔍 **상세 설명**: {item['content']}\n")
            f.write("\n---\n\n")

    print(f"테스트용 샘플 데이터를 {OUTPUT_FILE}로 저장했습니다.")


if __name__ == "__main__":
    fetch_data()
