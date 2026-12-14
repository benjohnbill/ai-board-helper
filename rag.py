"""RAG ① 글 → 텍스트 → 조각  (🔨 진훈 직접 구현)

체크리스트 4번: 게시글의 제목·본문·태그·댓글을 RAG 문서(텍스트)로 변환
체크리스트 5번: 긴 본문은 chunk(조각)로 분할

RAG ② 조각 임베딩 저장  (🔨 진훈 직접 구현)
체크리스트 6번: 조각마다 임베딩 생성, 저장

RAG ③ 검색  (🔨 진훈 직접 구현)
체크리스트 7번: 질문과 비슷한 조각 top-k 검색

RAG ④ 답하기  (🔨 진훈 직접 구현)
체크리스트 8~10번: 근거를 LLM에 넘겨 답 생성, 출처(ID·제목) 표시, 근거 부족 시 그렇게 답함
"""
import sys

import numpy as np
from dotenv import load_dotenv

load_dotenv()                 # .env 의 GEMINI_API_KEY 를 먼저 읽어야 Client 가 만들어진다

from google import genai      # noqa: E402

from db import posts, rag_chunks  # noqa: E402

client = genai.Client()
EMBED_MODEL = "gemini-embedding-001"   # 글자 → 숫자 3072개 (② 저장, ③ 찾기)
CHAT_MODEL = "gemini-3.5-flash"        # 질문 + 근거 → 문장 (④ 답하기)
THRESHOLD = 0.6                        # 이 점수 미만 조각은 근거로 안 씀 (토요일 김치찌개 0.547 vs 관련 글 최저 0.630)
NO_EVIDENCE = "게시판에서 이 질문의 근거를 찾지 못했습니다. (근거 부족)"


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


def build_prompt(question: str, hits: list[dict]) -> str:
    """질문 + 근거 조각들 → Gemini 에게 보낼 글자 하나.

    예) build_prompt("Q?", [{"post_id": 2, "title": "T", "text": "조각글", "score": 0.7}]) →
        근거에 없는 내용은 답하지 말고 모른다고 해라.

        [근거 1] 2번 글
        조각글

        질문: Q?
    (모양은 바꿔도 됨. 지시문·근거 텍스트·글 번호·질문 이 들어 있기만 하면 확인 통과)
    """
    # TODO 1) 근거마다 "[근거 n] m번 글\n조각 텍스트" 글자 만들어 리스트에 모으기
    #         (n 을 1부터 세려면: for n, h in enumerate(hits, 1):)
    # TODO 2) 지시문 + 근거들 + 질문 을 "\n\n" 으로 합쳐 return
    parts = []
    for n, h in enumerate(hits, 1):
        parts.append(  f"[근거 {n}] {h['post_id']}번 글\n{h['text']}"  )
    return "\n\n".join(["근거에 없는 내용은 답하지 말고 모른다고 해라.", "\n\n".join(parts), f"질문: {question}"])


def ask(question: str, k: int = 3) -> dict:
    """질문 → {"answer": 답 문장, "sources": [{"id", "title", "score"}, ...]}
    (AI 도우미 화면 templates/assistant.html 이 기다리는 모양)

    쓸 도구:
      client.models.generate_content(model=CHAT_MODEL, contents=프롬프트).text   # 답 문장 (step1 과 같은 호출)
    """
    # TODO 1) search 로 조각 k개 찾기
    # TODO 2) 점수가 THRESHOLD 이상인 것만 남기기
    # TODO 3) 남은 게 0개면 Gemini 를 부르지 말고 {"answer": NO_EVIDENCE, "sources": []} return
    # TODO 4) build_prompt → Gemini → 답 문장
    # TODO 5) 출처 만들기: 남은 조각마다 {"id": post_id, "title", "score"} — 단, 같은 글은 한 번만
    #         (이미 넣은 post_id 를 리스트에 적어 두고, 있으면 건너뛰기)
    # TODO 6) {"answer": ..., "sources": ...} return
    evidence = []

    a = search(question, k)
    for i in a: 
        if i["score"] >= THRESHOLD:
            evidence.append(i)
    if len(evidence) == 0:
        return {"answer": NO_EVIDENCE, "sources": []}
    else: 
        prompt = build_prompt(question, evidence)
        answer = client.models.generate_content(model=CHAT_MODEL, contents=prompt).text    
    
        sources = []
        seen = []
        for h in evidence:
            if h["post_id"] not in seen:
                sources.append(  {  "id": h["post_id"], "title": h["title"], "score": h["score"]  }  )
                seen.append(h["post_id"])
        return {"answer": answer, "sources": sources}
    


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

    # ④ build_prompt 는 Gemini 를 안 부르므로 항상 확인
    if len(sys.argv) > 1 and sys.argv[1] in ("prompt", "ask"):
        fake = [{"post_id": 7, "title": "T7", "text": "조각글-가", "score": 0.8},
                {"post_id": 9, "title": "T9", "text": "조각글-나", "score": 0.7}]
        p = build_prompt("질문-다?", fake)
        assert "모른다" in p and "질문-다?" in p                    # 지시문, 질문
        assert "조각글-가" in p and "조각글-나" in p                  # 근거 텍스트 전부
        assert "7번" in p and "9번" in p                            # 글 번호
        print("build_prompt OK\n" + "-" * 40 + "\n" + p + "\n" + "-" * 40)

    # ④ ask 는 Gemini 를 부른다:  python rag.py ask
    if len(sys.argv) > 1 and sys.argv[1] == "ask":
        r = ask("문맥 교환은 왜 비싼가요?")
        ids = [s["id"] for s in r["sources"]]
        assert r["answer"] and 2 in ids and len(ids) == len(set(ids))   # 답 있음, 2번 글 포함, 출처 중복 없음
        print(f"\n질문: 문맥 교환은 왜 비싼가요?\n답: {r['answer']}\n출처: {r['sources']}")

        r = ask("김치찌개 레시피")
        assert r == {"answer": NO_EVIDENCE, "sources": []}               # 근거 부족 → Gemini 안 부름
        print(f"\n질문: 김치찌개 레시피\n답: {r['answer']}")
        print("\nask OK")
