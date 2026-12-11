"""게시판 MCP 서버의 도구 목록 또는 한 번의 호출 결과를 출력한다."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import Client, StdioServerParameters


def board_client(db_path=None):
    script = Path(__file__).with_name("board_mcp.py").resolve()
    env = {key: os.environ[key] for key in ("DEEPSEEK_API_KEY", "DEEPSEEK_MODEL") if key in os.environ}
    if db_path is not None:
        env["BOARD_DATABASE"] = str(Path(db_path).resolve())
    return Client(StdioServerParameters(command=sys.executable, args=[str(script)], env=env))


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    call = commands.add_parser("call")
    call.add_argument("name")
    call.add_argument("arguments", type=json.loads)
    args = parser.parse_args()
    async with board_client() as client:
        if args.action == "list":
            for tool in (await client.list_tools()).tools:
                print(tool.name, "·", tool.description)
            return 0
        if not isinstance(args.arguments, dict):
            parser.error("도구 인자는 JSON 객체여야 합니다.")
        result = await client.call_tool(args.name, args.arguments)
        print(result.model_dump_json(by_alias=True, exclude_none=True, indent=2))
        return int(result.is_error)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
