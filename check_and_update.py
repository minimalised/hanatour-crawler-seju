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
    creds_json = os.environ.get("GOOGLE_JSON_RAW")
    if not creds_json:
        raise ValueError("GOOGLE_JSON_RAW 환경 변수가 설정되지 않았습니다.")
        
    creds_dict = json.loads(creds_json)
    creds = ServiceAccountCredentials.from_json_keyfile_dict(creds_dict, scope)
    client = gspread.authorize(creds)
    return client

def main():
    gc = get_gspread_client()
    
    spreadsheet_id = os.environ.get("SOURCE_SPREADSHEET_ID")
    if not spreadsheet_id:
        raise ValueError("SOURCE_SPREADSHEET_ID 환경 변수가 설정되지 않았습니다.")

    spreadsheet = gc.open_by_key(spreadsheet_id)
    sheet = spreadsheet.worksheet("기획전url")

    # A열 전체 URL 읽기
    urls = sheet.col_values(1)
    
    # B열(현황)과 C열(기획전 이름)을 함께 담을 리스트
    results = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800}
        )

        # A2셀부터 순회 (A1 헤더 제외)
        for idx, url in enumerate(urls[1:], start=2):
            if not url or not url.startswith("http"):
                results.append(["", ""])
                continue

            page = context.new_page()
            status = "진행중"
            title = ""

            # 1. 브라우저 dialog alert 감지
            def on_dialog(dialog):
                nonlocal status
                if any(k in dialog.message for k in ["행사기간", "종료", "존재하지", "유효하지"]):
                    status = "종료"
                dialog.accept()

            page.on("dialog", on_dialog)

            try:
                # 페이지 접속
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                
                # 2. 레이어 모달(.simple_layer) 존재 여부 및 문구 확인
                try:
                    modal_element = page.wait_for_selector(".simple_layer", timeout=4000)
                    if modal_element:
                        modal_text = modal_element.inner_text()
                        if "행사기간이 아닙니다" in modal_text or "종료" in modal_text:
                            status = "종료"
                except:
                    # 팝업이 뜨지 않으면 정상 진행중 페이지로 판단
                    pass

                # 3. 보완 검증 (body 전체 문구)
                if status == "진행중":
                    body_text = page.inner_text("body")
                    if "행사기간이 아닙니다" in body_text or "종료된 기획전" in body_text:
                        status = "종료"

                # 4. 진행중인 경우 meta 태그에서 기획전 제목 추출
                if status == "진행중":
                    # <meta name="title" content="..."> 또는 <meta property="og:title" content="..."> 탐색
                    meta_title = page.locator('meta[name="title"]').get_attribute('content')
                    if not meta_title:
                        meta_title = page.locator('meta[property="og:title"]').get_attribute('content')
                    if not meta_title:
                        meta_title = page.title() # fallback: 브라우저 기본 title
                    
                    title = meta_title.strip() if meta_title else ""

            except Exception as e:
                print(f"[{idx}행] 에러 발생 ({url}): {e}")
                status = "확인불가"
                title = ""

            print(f"[{idx}행] {url} -> 상태: {status} / 제목: {title}")
            # B열(status), C열(title) 형태로 기록
            results.append([status, title])
            page.close()

        browser.close()

    # B2:C[마지막행] 구간에 한 번에 업데이트
    if results:
        end_row = 1 + len(results)
        sheet.update(f"B2:C{end_row}", results)
        print("구글 스프레드시트 B열(현황) 및 C열(기획전 이름) 업데이트가 완료되었습니다.")

if __name__ == "__main__":
    main()
