"""MCP 도구  (🔨 진훈 직접 구현)

도구 = AI(나중엔 Agent)가 부를 수 있는 파이썬 함수.
규칙 3개 (과제 필수):
  ① 입력 검증   이상한 입력은 실행 전에 막는다
  ② 오류 응답   막았으면 {"ok": False, "error": 이유} 를 돌려준다
  ③ 호출 로그   부를 때마다 logs/mcp.log 에 한 줄

모든 도구는 같은 모양을 돌려준다:
  성공 {"ok": True,  "result": ...}
  실패 {"ok": False, "error": "이유"}
"""
import json
import os
from datetime import datetime

from dotenv import load_dotenv

load_dotenv()

from db import posts  # noqa: E402

LOG_PATH = os.path.join("logs", "mcp.log")


def log_call(tool: str, args: dict, result: dict) -> None:
    """도구 호출 한 번 → logs/mcp.log 에 한 줄 이어 쓰기 (규칙 ③).

    예) 2026-12-14 16:05:00  get_post  {"post_id": 2}  ok
        2026-12-14 16:05:01  get_post  {"post_id": 999}  error: 999번 게시글이 없습니다

    쓸 도구:
      datetime.now().strftime("%Y-%m-%d %H:%M:%S")   # 지금 시각 → 글자
      json.dumps(args, ensure_ascii=False)          # dict → 글자 (한글 그대로)
    """
    # (AI 작성 · 진훈 검증)
    os.makedirs("logs", exist_ok=True)   # logs 폴더가 없으면 만든다 (준비, 몰라도 됨)

    # 1) 결과 글자
    if result["ok"]:
        status = "ok"
    else:
        status = "error: " + result["error"]

    # 2) 한 줄 만들기
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    args_text = json.dumps(args, ensure_ascii=False)
    line = "  ".join([now, tool, args_text, status]) + "\n"

    # 3) 이어 쓰기
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line)


def get_post(post_id) -> dict:
    """글 번호 → 글 하나.

    예) get_post(2)     → {"ok": True,  "result": {"id": 2, "title": ..., ...}}
        get_post(999)   → {"ok": False, "error": "999번 게시글이 없습니다"}
        get_post("abc") → {"ok": False, "error": "post_id는 숫자여야 합니다"}
    """
    # TODO 1) 검증: post_id 가 int 가 아니면 → result = 실패 dict   (실험 B)
    # TODO 2) 아니면 DB 에서 찾기. None 이면 → result = 실패 dict    (실험 A)
    # TODO 3) 찾았으면 → result = 성공 dict
    # TODO 4) 어느 경우든 마지막에 log_call("get_post", {"post_id": post_id}, result) 한 번, 그리고 return result
    if not isinstance(post_id, int):
        result = {"ok": False, "error": "post_id는 숫자여야 합니다"}
    else:
        post = posts.find_one({"id": post_id}, {"_id": 0})
        if post is None:
            result = {"ok": False, "error": f"{post_id}번 게시글이 없습니다"}
        else:
            result = {"ok": True, "result": post}

    log_call("get_post", {"post_id": post_id}, result)
    return result


# ───────── 확인 ─────────
if __name__ == "__main__":
    def count_lines():
        if not os.path.exists(LOG_PATH):
            return 0
        with open(LOG_PATH, encoding="utf-8") as f:
            return len(f.readlines())

    before = count_lines()

    r = get_post(2)
    assert r["ok"] is True and r["result"]["id"] == 2
    r = get_post(999)
    assert r == {"ok": False, "error": "999번 게시글이 없습니다"}
    r = get_post("abc")
    assert r["ok"] is False and "숫자" in r["error"]
    r = get_post("2")                       # 생긴 건 숫자지만 글자
    assert r["ok"] is False
    print("get_post OK")

    assert count_lines() == before + 4      # 4번 불렀으니 로그 4줄 늘어야 함
    with open(LOG_PATH, encoding="utf-8") as f:
        print("log OK  (마지막 4줄)\n" + "".join(f.readlines()[-4:]))
