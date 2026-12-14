"""AI 게시판 도우미 — Flask 서버 (구조 그림의 가운데 상자).

화면 라우트: HTML만 돌려줌. 데이터는 브라우저 JS가 /api/... 로 fetch.
API 라우트: JSON을 주고받음.
"""
from datetime import datetime

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

load_dotenv()  # .env (GEMINI_API_KEY 등) — db.py보다 먼저

from db import next_id, posts  # noqa: E402
from rag import ask

app = Flask(__name__)
app.json.ensure_ascii = False  # JSON 응답에서 한글을 \uXXXX 대신 그대로


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ───────────── 화면 (HTML) ─────────────
@app.get("/")
def page_list():
    return render_template("index.html")


@app.get("/posts/<int:post_id>")
def page_detail(post_id):
    return render_template("post.html", post_id=post_id)


@app.get("/new")
def page_new():
    return render_template("new.html")


@app.get("/assistant")
def page_assistant():
    return render_template("assistant.html")


# ───────────── 게시판 API (CRUD 중 C·R) ─────────────
@app.get("/api/posts")
def api_list_posts():
    """글 목록 — 본문·댓글은 빼고, 댓글 수만."""
    result = []
    for doc in posts.find({}, {"_id": 0, "body": 0}).sort("id", -1):
        doc["comment_count"] = len(doc.pop("comments", []))
        result.append(doc)
    return jsonify(result)


@app.get("/api/posts/<int:post_id>")
def api_get_post(post_id):
    doc = posts.find_one({"id": post_id}, {"_id": 0})
    if doc is None:
        return jsonify(error=f"{post_id}번 게시글이 없습니다"), 404
    return jsonify(doc)


@app.post("/api/posts")
def api_create_post():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    body = (data.get("body") or "").strip()
    author = (data.get("author") or "").strip() or "익명"
    tags = data.get("tags") or []
    if isinstance(tags, str):  # "RAG, embedding" 처럼 문자열로 와도 받기
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    if not title or not body:
        return jsonify(error="제목과 본문은 필수입니다"), 400

    doc = {"id": next_id(), "title": title, "body": body, "author": author,
           "tags": tags, "comments": [], "created_at": now()}
    posts.insert_one(doc)
    doc.pop("_id", None)  # insert_one이 붙인 MongoDB 내부 ID는 JSON으로 못 보냄
    return jsonify(doc), 201


@app.post("/api/posts/<int:post_id>/comments")
def api_add_comment(post_id):
    data = request.get_json(silent=True) or {}
    body = (data.get("body") or "").strip()
    author = (data.get("author") or "").strip() or "익명"
    if not body:
        return jsonify(error="댓글 내용은 필수입니다"), 400

    comment = {"author": author, "body": body, "created_at": now()}
    result = posts.update_one({"id": post_id}, {"$push": {"comments": comment}})
    if result.matched_count == 0:
        return jsonify(error=f"{post_id}번 게시글이 없습니다"), 404
    return jsonify(comment), 201


# ───────────── AI API (🔨 진훈 직접 구현 자리) ─────────────
@app.post("/api/rag/ask")
def api_rag_ask():
    data = request.get_json(silent=True) or {}
    body = (data.get("question") or "").strip()
    if not body:
        return jsonify(error="질문을 입력하세요"), 400
    return jsonify(ask(body)), 200

@app.post("/api/agent/run")
def api_agent_run():
    return jsonify(error="Agent는 아직 구현 전입니다 (화·수)"), 501


if __name__ == "__main__":
    app.run(debug=True, port=5000)
