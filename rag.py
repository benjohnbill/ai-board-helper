"""RAG ① 글 → 텍스트 → 조각  (🔨 진훈 직접 구현)

체크리스트 4번: 게시글의 제목·본문·태그·댓글을 RAG 문서(텍스트)로 변환
체크리스트 5번: 긴 본문은 chunk(조각)로 분할

RAG ② 조각 임베딩 저장  (🔨 진훈 직접 구현)
체크리스트 6번: 조각마다 임베딩 생성, 저장

RAG ③ 검색  (🔨 진훈 직접 구현)
체크리스트 7번: 질문과 비슷한 조각 top-k 검색
"""
import sys

import numpy as np
from dotenv import load_dotenv

load_dotenv()                 # .env 의 GEMINI_API_KEY 를 먼저 읽어야 Client 가 만들어진다

from google import genai      # noqa: E402

from db import posts, rag_chunks  # noqa: E402

client = genai.Client()
EMBED_MODEL = "gemini-embedding-001"


def post_to_text(post: dict) -> str:
    """게시글 dict 하나 → 검색용 텍스트 하나.

    예)
    post = {"title": "A", "body": "B", "tags": ["x", "y"],
            "comments": [{"author": "s1", "body": "좋아요"}, {"author": "s2", "body": "감사"}]}
    post_to_text(post) == "제목: A\n본문: B\n태그: x, y\n댓글: 좋아요 / 감사"
    """
    # TODO 1) 태그 리스트를 ", " 로 이어 붙인 문자열 만들기
    # TODO 2) 댓글들에서 body 만 꺼내서 " / " 로 이어 붙인 문자열 만들기
    # TODO 3) 네 줄(제목·본문·태그·댓글)을 "\n" 으로 합쳐서 return
    tags = ", ".join(post["tags"])
    comments = " / ".join([c["body"] for c in post["comments"]])
    lines = [f"제목: {post['title']}", f"본문: {post['body']}", f"태그: {tags}", f"댓글: {comments}"]
    return "\n".join(lines)

def chunk_text(text: str, size: int = 300, overlap: int = 50) -> list[str]:
    """텍스트 → 조각 리스트. 다음 조각은 (size - overlap) 칸 뒤에서 시작한다.

    예) chunk_text("0123456789ABCDE", 6, 2) == ["012345", "456789", "89ABCD", "CDE"]
    """
    # TODO 1) 한 번에 이동할 칸 수(step) 계산
    # TODO 2) 시작 위치를 0, step, 2*step, ... 으로 늘려 가며 text[시작 : 시작+size] 를 리스트에 모으기
    # TODO 3) 시작 위치가 텍스트 길이 이상이 되면 멈추고 리스트 return
    step = size - overlap
    chunks = []
    for i in range(0, len(text), step):
        chunks.append(text[i : i + size])
    return chunks


def embed(texts: list[str]) -> list[list[float]]:
    """텍스트 여러 개 → 벡터 여러 개 (Gemini 요청 1번에 같이 보냄).

    예) embed(["가", "나"]) → [[0.01, ... 3072개], [0.02, ... 3072개]]
    ※ MongoDB 에는 numpy 배열을 못 넣는다 → 그냥 list 로 돌려준다.
    """
    # TODO 1) client.models.embed_content 로 texts 를 EMBED_MODEL 에 보내 결과 받기
    #         (llm-practice/step2_embedding.py 18번 줄과 같은 모양)
    # TODO 2) 결과의 embeddings 하나하나에서 .values 만 꺼낸 리스트를 return
    #         (step2 19번 줄과 비슷. 단 np.array 로 감싸지 않는다)
    result = client.models.embed_content(model="gemini-embedding-001", contents=texts)
    vecs = [e.values for e in result.embeddings]
    return vecs


def build_index() -> int:
    """모든 글 → 조각 → 벡터 → rag_chunks 컬렉션에 저장. 저장한 조각 수를 return.

    질문이 올 때마다가 아니라, 미리 한 번만 돌린다.
    저장 모양) {"post_id": 2, "title": "...", "text": "조각 원문", "vector": [3072개]}

    쓸 도구:
      rag_chunks.delete_many({})                  # 컬렉션 비우기
      posts.find({}, {"_id": 0})                  # 글 전부 (아래 __main__ 에서 이미 써 봄)
      rag_chunks.insert_many(dict 들의 리스트)      # 한 번에 여러 개 넣기
    """
    # TODO 1) rag_chunks 컬렉션 비우기 (두 번 돌려도 36개가 72개로 늘지 않게)
    # TODO 2) 글마다: post_to_text → chunk_text → embed(그 글의 조각들)
    # TODO 3) 조각마다 {"post_id", "title", "text", "vector"} dict 를 만들어 리스트에 모으기
    #         (조각과 벡터를 짝지어 돌기: for text, vec in zip(조각들, 벡터들))
    # TODO 4) 모은 리스트를 rag_chunks 에 넣고, 넣은 개수 return
    rag_chunks.delete_many({})
    rows = []
    for post in posts.find({}, {"_id": 0}):
        text = post_to_text(post)
        pieces = chunk_text(text)
        vecs = embed(pieces)
        for t, v in zip(pieces, vecs):
            rows.append({"post_id": post["id"], "title": post["title"], "text": t, "vector": v})
    rag_chunks.insert_many(rows)

    return len(rows)


def cos(a, b) -> float:
    """코사인 유사도: 두 벡터의 방향이 얼마나 같은가. 같으면 1, 직각이면 0, 정반대면 -1.
    (>>> 실험에서 쓴 계산기 그대로)
    """
    a, b = np.array(a), np.array(b)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


def search(question: str, k: int = 3) -> list[dict]:
    """질문 → 비슷한 조각 k개 (점수 높은 순).

    예) search("문맥 교환은 왜 비싼가요?", 2)
        → [{"post_id": 2, "title": "...", "text": "...", "score": 0.74},
           {"post_id": 3, "title": "...", "text": "...", "score": 0.71}]

    쓸 도구:
      embed([질문])[0]                             # 질문 1개 → 벡터 1개 (리스트로 넣고 [0]으로 꺼냄)
      rag_chunks.find({}, {"_id": 0})              # 조각 36줄 전부
      cos(벡터1, 벡터2)                             # 점수
      sorted(리스트, key=lambda r: r["score"], reverse=True)[:k]   # 점수 큰 순 k개
    """
    # TODO 1) 질문을 벡터로 바꾸기
    # TODO 2) rag_chunks 36줄을 하나씩 돌면서, 질문 벡터와의 점수를 계산해
    #         {"post_id", "title", "text", "score"} dict 를 리스트에 모으기  (vector 는 빼도 됨)
    # TODO 3) 점수 큰 순으로 정렬해서 앞 k개 return
    
    q_vec = embed([question])[0]
    rows = []
    for row in rag_chunks.find({}, {"_id": 0}):
        rows.append({"post_id": row["post_id"], "title": row["title"], "text": row["text"], "score": cos(q_vec, row["vector"])})
    return sorted(rows, key=lambda r: r["score"], reverse=True)[:k]
    
    



# ───────── 확인 (손으로 푼 답과 비교) ─────────
if __name__ == "__main__":
    assert chunk_text("0123456789ABCDE", 6, 2) == ["012345", "456789", "89ABCD", "CDE"]
    assert chunk_text("ABCDEFGH", 4, 1) == ["ABCD", "DEFG", "GH"]
    assert chunk_text("abc", 300, 50) == ["abc"]          # 짧은 글은 조각 1개
    print("chunk_text OK")

    sample = {"title": "A", "body": "B", "tags": ["x", "y"],
              "comments": [{"author": "s1", "body": "좋아요"}, {"author": "s2", "body": "감사"}]}
    assert post_to_text(sample) == "제목: A\n본문: B\n태그: x, y\n댓글: 좋아요 / 감사"
    print("post_to_text OK")

    # 실제 글로 → 조각 몇 개?
    total = 0
    for p in posts.find({}, {"_id": 0}).sort("id", 1):
        chunks = chunk_text(post_to_text(p))
        total += len(chunks)
        if len(chunks) > 1:
            print(f"  {p['id']}번 글 → 조각 {len(chunks)}개")
    print(f"글 {posts.count_documents({})}개 → 조각 {total}개")

    # ② 는 Gemini 를 부르므로, "build" 를 붙여 실행할 때만 돈다:  python rag.py build
    if len(sys.argv) > 1 and sys.argv[1] == "build":
        vecs = embed(["가", "나", "다"])   # 실험과 다른 값·개수로 확인
        assert len(vecs) == 3 and len(vecs[0]) == 3072 and isinstance(vecs[0], list)
        print("embed OK")

        n = build_index()
        assert n == total == rag_chunks.count_documents({})   # 위에서 센 조각 수 = 저장된 수
        doc = rag_chunks.find_one({"post_id": 1}, {"_id": 0})
        assert set(doc) == {"post_id", "title", "text", "vector"} and len(doc["vector"]) == 3072
        print(f"build_index OK → 조각 {n}개 저장")
        print(f"  예) {doc['post_id']}번 「{doc['title']}」 조각 앞부분: {doc['text'][:40]!r}")

    # ③ 도 Gemini 를 부른다 (질문 임베딩):  python rag.py search
    if len(sys.argv) > 1 and sys.argv[1] == "search":
        assert round(cos([1, 0], [2, 0]), 3) == 1.0 and round(cos([1, 0], [0, 1]), 3) == 0.0
        print("cos OK")

        for q in ["문맥 교환은 왜 비싼가요?", "다익스트라 음수 간선", "김치찌개 레시피"]:
            hits = search(q, 3)
            assert len(hits) == 3
            assert hits[0]["score"] >= hits[1]["score"] >= hits[2]["score"]   # 점수 큰 순
            print(f"\n질문: {q}")
            for h in hits:
                print(f"  {h['score']:.3f}  {h['post_id']}번 「{h['title']}」")
        print("\nsearch OK  (위 결과가 질문과 맞는 글인지 눈으로 확인)")
