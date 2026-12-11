"""stdio로 게시판 기능을 제공하는 MCP 서버."""
from datetime import date
import logging
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field, StringConstraints
from werkzeug.exceptions import HTTPException

import board
import board_services as services

PostId = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]

calls = logging.getLogger("board.calls")


class BoardServer(MCPServer):
    async def call_tool(self, name, arguments, context=None):
        # SDK 입력 검증을 포함한 호출 전체를 기록한다.
        try:
            result = await super().call_tool(name, arguments, context)
        except Exception as error:
            calls.warning("tool=%r status=error type=%s", name, type(error).__name__)
            raise
        calls.info("tool=%r status=ok", name)
        return result


server = BoardServer("게시판 도우미")


def invoke(function, *args):
    try:
        return function(*args)
    except HTTPException as error:
        raise ToolError(error.description) from None


@server.tool()
def get_post(post_id: PostId) -> dict:
    """게시글 ID로 제목, 태그, 본문, 댓글을 조회한다."""
    return invoke(services.get_post, post_id)


@server.tool()
def detect_duplicate(body: Body, title: Title = "") -> dict:
    """새 글과 유사한 기존 글을 최대 세 개 조회한다. 중복 여부를 판단할 때 본문을 비교한다."""
    return {"candidates": invoke(services.detect_duplicate, title, body)}


@server.tool()
def summarize_thread(post_id: PostId) -> dict:
    """해당 게시글의 질문과 댓글 흐름을 요약한다."""
    return invoke(services.summarize_thread, post_id)


@server.tool()
def search_posts(query: Question | None = None, keyword: Question | None = None,
                 tag: Question | None = None, start_date: date | None = None,
                 end_date: date | None = None) -> dict:
    """글 ID·제목·원문 조각 최대 3개를 찾는다. query는 의미 검색, keyword는 포함 문자열,
    tag는 정확한 태그, 날짜는 한국 시간 기준 양 끝 포함이다. 필터만 쓰면 최신순이다."""
    try:
        hits = board.search(query or "", keyword=keyword, tag=tag,
                            start_date=start_date.isoformat() if start_date else None,
                            end_date=end_date.isoformat() if end_date else None)
    except ValueError as error:
        raise ToolError(str(error)) from None
    return {"posts": hits}


if __name__ == "__main__":
    handler = logging.FileHandler(board.ROOT / "mcp_calls.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    calls.addHandler(handler)
    calls.setLevel(logging.INFO)
    calls.propagate = False
    server.run(transport="stdio")
