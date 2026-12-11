"""게시판 HTML과 SQLite, DeepSeek를 연결하는 로컬 Flask 서버."""
import asyncio
import json
import os

from flask import Flask, jsonify, request, send_file
from werkzeug.exceptions import HTTPException, BadRequest

import board
import board_agent
import board_services as services

app = Flask(__name__, static_folder=None)
app.config.update(DATABASE=board.DB_PATH, MAX_CONTENT_LENGTH=128 * 1024)


@app.errorhandler(HTTPException)
def http_error(error):
    return jsonify(error=error.description), error.code


def payload():
    data = request.get_json()
    if not isinstance(data, dict):
        raise BadRequest("JSON 객체를 입력하세요.")
    return data


def field(data, name, limit, default=""):
    value = data.get(name, default)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise BadRequest(f"{name}에 1~{limit}자 문자열을 입력하세요.")
    return value.strip()


@app.get("/")
def home():
    return send_file(board.ROOT / "index.html")


@app.get("/api/posts")
def posts():
    items = board.read_rows(
        "SELECT p.id,p.title,p.author,p.tags,p.created_at,COUNT(c.id) AS comment_count "
        "FROM posts p LEFT JOIN comments c ON p.id=c.post_id GROUP BY p.id "
        "ORDER BY julianday(p.created_at) DESC, p.id DESC", db_path=app.config["DATABASE"]
    )
    for post in items:
        post["tags"] = json.loads(post["tags"])
    return jsonify(items=items, total=len(items))


@app.get("/api/posts/<int:post_id>")
def detail(post_id):
    return jsonify(services.get_post(post_id, app.config["DATABASE"]))


@app.post("/api/posts")
def save_post():
    data = payload()
    tags = data.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 20 or not all(
        isinstance(t, str) and 0 < len(t.strip()) <= 80 for t in tags
    ):
        raise BadRequest("태그는 80자 이내로 최대 20개까지 입력하세요.")
    post_id = board.create_post(field(data, "title", 300), field(data, "body", 20000),
                                field(data, "author", 80, "익명"), [t.strip() for t in tags],
                                db_path=app.config["DATABASE"])
    return jsonify(id=post_id), 201


@app.post("/api/posts/reset-added")
def reset_added_posts():
    payload()
    with board.transaction(app.config["DATABASE"]) as db:
        deleted = db.execute("DELETE FROM posts WHERE seed_key IS NULL").rowcount
    return jsonify(deleted=deleted)


@app.post("/api/posts/<int:post_id>/comments")
def save_comment(post_id):
    data = payload()
    services.get_post(post_id, app.config["DATABASE"])
    comment_id = board.add_comment(post_id, field(data, "author", 80, "익명"), field(data, "body", 4000),
                                   db_path=app.config["DATABASE"])
    return jsonify(board.read_rows("SELECT id,author,body,created_at FROM comments WHERE id=?", (comment_id,), app.config["DATABASE"])[0]), 201


@app.post("/api/rag/ask")
def ask():
    question = field(payload(), "question", 2000)
    hits = services.candidates(question, app.config["DATABASE"])
    return jsonify(services.answer_from_hits(question, hits))


@app.post("/api/posts/<int:post_id>/summary")
def summary(post_id):
    payload()
    return jsonify(services.summarize_thread(post_id, app.config["DATABASE"]))


@app.post("/api/drafts/check")
def check():
    data = payload()
    title = str(data.get("title", ""))[:300]
    body = field(data, "body", 20000)
    hits = services.detect_duplicate(title, body, app.config["DATABASE"])
    return jsonify(services.review_draft(title, body, hits))


@app.post("/api/agent/run")
def agent_run():
    data = payload()
    if "body" in data:
        body = field(data, "body", 20000)
        title = data.get("title", "")
        if not isinstance(title, str) or len(title) > 300:
            raise BadRequest("제목은 300자 이내로 입력하세요.")
        task = {"request": "이 초안의 중복 여부와 제목, 태그를 점검해줘.", "title": title.strip(), "body": body}
    else:
        task = {"request": field(data, "request", 2000)}
    return jsonify(asyncio.run(board_agent.run(task, app.config["DATABASE"])))


if __name__ == "__main__":
    board.seed(app.config["DATABASE"])
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5050")))
