"""SQLite 게시글 저장과 RAG 검색. Flask에서도 같은 함수를 import한다."""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3

import numpy as np

from embeddings import INDEX_VERSION, embed, split_document

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("BOARD_DATABASE", ROOT / "board.db"))


@contextmanager
def transaction(db_path):
    with closing(sqlite3.connect(db_path, timeout=30)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        yield db


def read_rows(query, args=(), db_path=DB_PATH):
    with closing(sqlite3.connect(db_path)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(query, args)]


def index_post(db, post_id):
    post = db.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    comments = db.execute(
        "SELECT body FROM comments WHERE post_id = ? ORDER BY id", (post_id,)
    )
    document = "\n".join([
        post["title"], "태그: " + ", ".join(json.loads(post["tags"])),
        post["body"], *("댓글: " + row["body"] for row in comments),
    ])
    db.execute("DELETE FROM chunks WHERE post_id = ?", (post_id,))
    for position, text in enumerate(split_document(document)):
        db.execute(
            "INSERT INTO chunks(post_id, position, text, embedding) VALUES (?, ?, ?, ?)",
            (post_id, position, text, embed(text).tobytes()),
        )
    db.execute("UPDATE posts SET indexed_with = ? WHERE id = ?", (INDEX_VERSION, post_id))


def index_pending(db):
    rows = db.execute(
        "SELECT id FROM posts WHERE indexed_with IS NOT ? ORDER BY id", (INDEX_VERSION,)
    ).fetchall()
    for row in rows:
        index_post(db, row["id"])
    return len(rows)


def insert_post(db, title, body, author, tags, created_at, seed_key=None):
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise ValueError("tags에는 문자열 목록을 입력하세요.")
    return db.execute(
        "INSERT INTO posts(title, body, author, tags, created_at, seed_key) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (title, body, author, json.dumps(tags, ensure_ascii=False), created_at, seed_key),
    ).lastrowid


def insert_comment(db, post_id, author, body, created_at):
    return db.execute(
        "INSERT INTO comments(post_id, author, body, created_at) VALUES (?, ?, ?, ?)",
        (post_id, author, body, created_at),
    ).lastrowid


def create_post(title, body, author, tags, *, db_path=DB_PATH):
    with transaction(db_path) as db:
        post_id = insert_post(db, title, body, author, tags, datetime.now(timezone.utc).isoformat())
        index_post(db, post_id)
        return post_id


def add_comment(post_id, author, body, *, db_path=DB_PATH):
    with transaction(db_path) as db:
        comment_id = insert_comment(db, post_id, author, body, datetime.now(timezone.utc).isoformat())
        index_post(db, post_id)
        return comment_id


def seed(db_path=DB_PATH):
    with closing(sqlite3.connect(db_path)) as db:
        db.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
    posts = json.loads((ROOT / "seed_posts.json").read_text(encoding="utf-8"))
    with transaction(db_path) as db:
        for post in posts:
            if db.execute("SELECT 1 FROM posts WHERE seed_key = ?", (post["seed_key"],)).fetchone():
                continue
            post_id = insert_post(db, post["title"], post["body"], post["author"],
                                  post["tags"], post["created_at"], post["seed_key"])
            for comment in post["comments"]:
                insert_comment(db, post_id, **comment)
        return index_pending(db)


def search(question, top_k=3, *, db_path=DB_PATH, keyword=None, tag=None, start_date=None, end_date=None):
    if not (question.strip() or keyword or tag or start_date or end_date) or top_k < 1:
        raise ValueError("검색어나 필터, 1 이상의 top_k가 필요합니다.")
    if start_date and end_date and start_date > end_date:
        raise ValueError("시작일은 종료일 이전이어야 합니다.")
    query = embed(question.strip(), is_query=True) if question.strip() else None
    with transaction(db_path) as db:
        index_pending(db)
        rows = db.execute(
            "SELECT p.id, p.title, c.text, c.embedding FROM chunks c "
            "JOIN posts p ON c.post_id = p.id "
            "WHERE (:keyword IS NULL OR instr(lower(c.text), lower(:keyword)) > 0) "
            "AND (:tag IS NULL OR EXISTS (SELECT 1 FROM json_each(p.tags) WHERE value = :tag COLLATE NOCASE)) "
            "AND (:start IS NULL OR date(p.created_at, '+9 hours') >= :start) "
            "AND (:end IS NULL OR date(p.created_at, '+9 hours') <= :end) "
            "ORDER BY julianday(p.created_at) DESC, p.id, c.position",
            dict(keyword=keyword, tag=tag, start=start_date, end=end_date),
        ).fetchall()
    # 글마다 가장 가까운 조각을 한 개씩 선택해 같은 글이 결과를 독점하지 않게 한다.
    best = {}
    for row in rows:
        score = float(query @ np.frombuffer(row["embedding"], dtype="<f4")) if query is not None else None
        post_id = row["id"]
        if post_id not in best or (score is not None and score > best[post_id]["score"]):
            best[post_id] = dict(id=post_id, title=row["title"], text=row["text"], score=score)
    hits = list(best.values())
    if query is not None:
        hits.sort(key=lambda hit: hit["score"], reverse=True)
    return hits[:top_k]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed", help="예시 글 저장 및 임베딩")
    commands.add_parser("sync", help="변경된 글의 임베딩 갱신")
    commands.add_parser("search", help="관련 게시글 3개 조회").add_argument("question")
    args = parser.parse_args()
    if args.command == "seed":
        print(f"{seed()}개 게시글 임베딩 완료")
    elif args.command == "sync":
        with transaction(DB_PATH) as db:
            print(f"{index_pending(db)}개 게시글 임베딩 갱신")
    else:
        for hit in search(args.question):
            print(f"#{hit['id']}  {hit['score']:.3f}  {hit['title']}")
