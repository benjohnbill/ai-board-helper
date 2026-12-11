"""MongoDB 연결. 게시글 하나 = 문서 하나 (댓글은 글 안의 배열)."""
import os

from pymongo import DESCENDING, MongoClient

client = MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017"), serverSelectionTimeoutMS=3000)
db = client["ai_board"]
posts = db["posts"]


def next_id() -> int:
    """다음 게시글 번호 = 가장 큰 번호 + 1. (동시에 두 명이 쓰면 번호가 겹칠 수 있음 — 과제 규모에선 무시)"""
    last = posts.find_one(sort=[("id", DESCENDING)])
    return last["id"] + 1 if last else 1
