import os
import json
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from playwright.sync_api import sync_playwright

def get_gspread_client():
    scope = [
        "https://spreadsheets.google.com/feeds",
        "https://www.googleapis.com/auth/drive"
    ]
    # GitHub Secrets에 등록한 GOOGLE_JSON_RAW 로드
    creds_json = os.environ.get("GOOGLE_JSON_RAW")
    if not creds_json:
        raise ValueError("GOOGLE_JSON_RAW 환경 변수가 설정되지 않았습니다.")
        
    creds_dict = json.loads(creds_json)
    creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)
    client = gspread.authorize(creds)
    return client

def main():
    gc = get_gspread_client()
    
    # Secrets에 저장된 스프레드시트 ID 가출력/열기
    # (타겟 시트 ID로 변경 시 TARGET_SPREADSHEET_ID 사용)
    spreadsheet_id = os.environ.get("SOURCE_SPREADSHEET_ID")
    if not spreadsheet_id:
        raise ValueError("SOURCE_SPREADSHEET_ID 환경 변수가 설정되지 않았습니다.")

    spreadsheet = gc.open_by_key(spreadsheet_id)
    
    # 하단 탭 이름 '기획전url' 선택
    sheet = spreadsheet.worksheet("기획전url")

    # A열의 모든 값 가져오기 (A1: '기획전 URL', A2부터 실제 URL들)
    urls = sheet.col_values(1)
    
    status_list = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )

        # A2셀부터 순회 (A1 헤더 제외)
        for idx, url in enumerate(urls[1:], start=2):
            if not url or not url.startswith("http"):
                status_list.append([""])
                continue

            page = context.new_page()
            status = "진행중"

            # Alert 팝업 감지
            def on_dialog(dialog):
                nonlocal status
                msg = dialog.message
                if any(k in msg for k in ["종료", "존재하지", "유효하지", "삭제"]):
                    status = "종료"
                dialog.accept()

            page.on("dialog", on_dialog)

            try:
                page.goto(url, wait_until="networkidle", timeout=15000)
                page.wait_for_timeout(2000)

                # DOM 내 레이어 팝업 / 문구 검증
                if status == "진행중":
                    body_text = page.inner_text("body")
                    if "종료된 기획전" in body_text or "판매가 종료" in body_text:
                        status = "종료"

            except Exception as e:
                print(f"Error checking {url}: {e}")
                status = "확인불가"

            print(f"[{idx}행] {url} -> {status}")
            status_list.append([status])
            page.close()

        browser.close()

    # B2 셀부터 B열 끝까지 결과 반영
    if status_list:
        end_row = 1 + len(status_list)
        sheet.update(f"B2:B{end_row}", status_list)
        print("구글 스프레드시트 B열 업데이트가 완료되었습니다.")

if __name__ == "__main__":
    main()
