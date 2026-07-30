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
    status_list = []

    with sync_playwright() as p:
        # headless 브라우저 실행
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800}
        )

        for idx, url in enumerate(urls[1:], start=2):
            if not url or not url.startswith("http"):
                status_list.append([""])
                continue

            page = context.new_page()
            status = "진행중"

            # 혹시 모를 브라우저 alert() 대응
            def on_dialog(dialog):
                nonlocal status
                if any(k in dialog.message for k in ["행사기간", "종료", "존재하지", "유효하지"]):
                    status = "종료"
                dialog.accept()

            page.on("dialog", on_dialog)

            try:
                # 페이지 접속
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                
                # 하나투어 모달 팝업이 렌더링될 때까지 최대 4초 대기
                try:
                    # 올려주신 .simple_layer 모달 요소가 나타나는지 대기
                    modal_element = page.wait_for_selector(".simple_layer", timeout=4000)
                    if modal_element:
                        modal_text = modal_element.inner_text()
                        # "행사기간이 아닙니다." 포함 여부 검증
                        if "행사기간이 아닙니다" in modal_text or "종료" in modal_text:
                            status = "종료"
                except:
                    # 타임아웃 발생 시 모달이 안 뜬 것으로 보고 진행중 처리
                    pass

                # 보완책: 모달 선택자를 놓쳤을 경우 전체 Body 텍스트 한번 더 검사
                if status == "진행중":
                    body_text = page.inner_text("body")
                    if "행사기간이 아닙니다" in body_text or "종료된 기획전" in body_text:
                        status = "종료"

            except Exception as e:
                print(f"[{idx}행] 에러 발생 ({url}): {e}")
                status = "확인불가"

            print(f"[{idx}행] {url} -> {status}")
            status_list.append([status])
            page.close()

        browser.close()

    # B열 한 번에 일괄 업데이트
    if status_list:
        end_row = 1 + len(status_list)
        sheet.update(f"B2:B{end_row}", status_list)
        print("구글 스프레드시트 업데이트가 완료되었습니다.")

if __name__ == "__main__":
    main()
