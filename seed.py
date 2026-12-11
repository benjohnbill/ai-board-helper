"""data/seed_posts.json 의 글을 MongoDB에 넣는다.

    python seed.py          # 글이 하나도 없을 때만 넣음
    python seed.py --reset  # 기존 글을 전부 지우고 다시 넣음 (주의)
"""
import json
import sys
from pathlib import Path

from db import posts

seed = json.loads(Path(__file__).with_name("data").joinpath("seed_posts.json").read_text(encoding="utf-8"))

if "--reset" in sys.argv:
    deleted = posts.delete_many({}).deleted_count
    print(f"기존 글 {deleted}개 삭제")
elif posts.count_documents({}) > 0:
    print(f"이미 글이 {posts.count_documents({})}개 있습니다. 다시 넣으려면 --reset")
    sys.exit(0)

docs = [{"id": i, **p} for i, p in enumerate(seed, start=1)]
posts.insert_many(docs)
posts.create_index("id", unique=True)
print(f"글 {len(docs)}개 넣음 (댓글 {sum(len(d['comments']) for d in docs)}개)")
