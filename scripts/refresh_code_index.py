#!/usr/bin/env python3
"""Export the cart code, refresh its dedicated S3 prefix, and verify the Bedrock index over MCP."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


PROJECT = Path(__file__).resolve().parents[1]
GENERATED_NAME = re.compile(r"[^.]+\.[^.]+-\d+-\d+\.txt(?:\.metadata\.json)?")
ACTIVE_JOBS = {"STARTING", "IN_PROGRESS", "STOPPING"}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Export and show the plan without contacting AWS (default).")
    mode.add_argument("--apply", action="store_true", help="Sync the dedicated S3 prefix, including removing obsolete exporter files.")
    parser.add_argument("--profile", default="ragmcp")
    parser.add_argument("--region", default="ap-northeast-2")
    parser.add_argument("--knowledge-base-id", default="XE7MWMSIZE")
    parser.add_argument("--data-source-id", default="G0JA4R7II5")
    parser.add_argument("--s3-uri", default="s3://ragmcp/cart/export-16421587014926740593/")
    parser.add_argument("--mcp-url", default="http://127.0.0.1:8080/mcp")
    parser.add_argument("--maven-repo-local", type=Path)
    parser.add_argument("--timeout", type=int, default=300, help="Seconds allowed for ingestion and, separately, MCP verification.")
    args = parser.parse_args()
    target = urlsplit(args.s3_uri)
    if target.scheme != "s3" or not target.netloc or not target.path.strip("/") or target.query or target.fragment:
        parser.error("--s3-uri must identify a dedicated S3 prefix.")
    if args.timeout < 1:
        parser.error("--timeout must be positive.")
    return args, target.netloc, target.path.lstrip("/").rstrip("/") + "/"


def export_chunks(repo):
    command = ["mvn", "-B", "-ntp"]
    if repo is not None:
        command.append(f"-Dmaven.repo.local={repo.resolve()}")
    result = subprocess.run(command + ["compile", "exec:java"], cwd=PROJECT, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    match = re.search(r"^Exported (\d+) method chunks to (.+)$", result.stdout, re.MULTILINE)
    if not match:
        raise RuntimeError("Could not find the directory printed by CodeChunkExporter.")
    directory = PROJECT / match[2].strip()
    chunks = sorted(directory.rglob("*.txt"))
    if not chunks or len(chunks) != int(match[1]):
        raise RuntimeError(f"Unexpected chunk count in {directory}.")
    files = []
    for chunk in chunks:
        metadata = chunk.with_suffix(".txt.metadata.json")
        if not GENERATED_NAME.fullmatch(chunk.name) or not metadata.is_file():
            raise RuntimeError(f"Invalid export or missing metadata for {chunk}.")
        files.extend((metadata, chunk))
    return directory, chunks, files


class AwsCli:
    def __init__(self, args):
        self.options = ["--profile", args.profile, "--region", args.region, "--output", "json", "--no-cli-pager"]
        self.data_source = ["--knowledge-base-id", args.knowledge_base_id, "--data-source-id", args.data_source_id]

    def call(self, *command):
        result = subprocess.run(["aws", *command, *self.options], capture_output=True, text=True, timeout=60)
        if result.returncode:
            raise RuntimeError(f"aws {' '.join(command[:2])}: {result.stderr.strip()}")
        return json.loads(result.stdout) if result.stdout.strip() else {}


class McpClient:
    def __init__(self, url):
        self.url = url
        self.headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        self.sequence = 0

    def request(self, method, params=None, notification=False):
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        if not notification:
            self.sequence += 1
            message["id"] = self.sequence
        request = Request(self.url, json.dumps(message).encode(), headers=self.headers)
        with urlopen(request, timeout=25) as response:
            session = response.headers.get("Mcp-Session-Id")
            if session:
                self.headers["Mcp-Session-Id"] = session
            if notification:
                return None
            if response.headers.get_content_type() == "text/event-stream":
                for line in response:
                    if line.startswith(b"data:"):
                        payload = json.loads(line[5:])
                        if payload.get("id") == self.sequence:
                            break
                else:
                    raise RuntimeError(f"No MCP response for {method}.")
            else:
                payload = json.load(response)
        if "error" in payload:
            raise RuntimeError(f"{method}: {payload['error']}")
        return payload["result"]

    def __enter__(self):
        try:
            initialized = self.request("initialize", {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "refresh-code-index", "version": "1.0"},
            })
            self.headers["MCP-Protocol-Version"] = initialized["protocolVersion"]
            self.request("notifications/initialized", notification=True)
            tools = self.request("tools/list")["tools"]
            if not any(tool["name"] == "search_code" for tool in tools):
                raise RuntimeError(f"MCP server at {self.url} does not list search_code.")
            return self
        except Exception:
            self.close()
            raise

    def __exit__(self, *_):
        self.close()

    def close(self):
        if "Mcp-Session-Id" in self.headers:
            try:
                with urlopen(Request(self.url, headers=self.headers, method="DELETE"), timeout=5):
                    pass
            except (URLError, TimeoutError):
                pass  # Session termination is optional in MCP.

    def search(self, query, class_name):
        result = self.request("tools/call", {
            "name": "search_code", "arguments": {"query": query, "className": class_name},
        })
        if result.get("isError"):
            raise RuntimeError(f"search_code returned a tool error for {class_name}.")
        return result["structuredContent"]["results"]


def sync_s3(aws, bucket, prefix, files):
    response = aws.call("s3api", "list-objects-v2", "--bucket", bucket, "--prefix", prefix)
    remote = {item["Key"]: item["ETag"] for item in response.get("Contents", [])}
    for key, path in files.items():
        etag = remote.get(key)
        if etag == '"' + hashlib.md5(path.read_bytes()).hexdigest() + '"':
            continue
        precondition = ["--if-match", etag] if etag else ["--if-none-match", "*"]
        content_type = "application/json" if path.suffix == ".json" else "text/plain"
        aws.call("s3api", "put-object", "--bucket", bucket, "--key", key,
                 "--body", str(path), "--content-type", content_type, *precondition)
        print(f"Uploaded s3://{bucket}/{key}", flush=True)
    obsolete = {key: tag for key, tag in remote.items()
                if key not in files and GENERATED_NAME.fullmatch(Path(key).name)}
    for key, etag in sorted(obsolete.items()):
        aws.call("s3api", "delete-object", "--bucket", bucket, "--key", key, "--if-match", etag)
        print(f"Removed obsolete exporter object s3://{bucket}/{key}", flush=True)
    return {f"s3://{bucket}/{key}" for key in obsolete}


def ingest(aws, timeout):
    job = aws.call("bedrock-agent", "start-ingestion-job", *aws.data_source)["ingestionJob"]
    job_id = job["ingestionJobId"]
    print(f"Started Bedrock ingestion {job_id}", flush=True)
    deadline = time.monotonic() + timeout
    while True:
        if job["status"] == "COMPLETE":
            statistics = job["statistics"]
            if statistics["numberOfDocumentsFailed"]:
                raise RuntimeError(f"Ingestion {job_id} completed with failed documents: {statistics}")
            print(f"Bedrock ingestion {job_id} COMPLETE: {json.dumps(statistics)}", flush=True)
            return
        if job["status"] not in ACTIVE_JOBS:
            raise RuntimeError(f"Ingestion {job_id} ended with {job['status']}: {job.get('failureReasons')}")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(f"Timed out waiting for ingestion {job_id} ({job['status']}).")
        time.sleep(min(5, remaining))
        job = aws.call("bedrock-agent", "get-ingestion-job", *aws.data_source, "--ingestion-job-id", job_id)["ingestionJob"]


def verify_index(mcp, directory, chunks, s3_uri, obsolete, timeout):
    deadline = time.monotonic() + timeout
    for chunk in chunks:
        expected = chunk.read_text(encoding="utf-8").strip()
        attributes = json.loads(chunk.with_suffix(".txt.metadata.json").read_text(encoding="utf-8"))["metadataAttributes"]
        source = s3_uri + chunk.relative_to(directory).as_posix()
        while True:
            try:
                results = mcp.search(expected[:1800], attributes["className"])
                detail = "the chunk, metadata, or freshness check did not match"
            except (RuntimeError, URLError, TimeoutError) as error:
                results = []
                detail = str(error)
            matches = [row for row in results if row.get("source") == source]
            if (len(matches) == 1 and (matches[0].get("code") or "").strip() == expected
                    and (matches[0].get("file"), matches[0].get("startLine"), matches[0].get("endLine"))
                    == (attributes["sourcePath"], attributes["startLine"], attributes["endLine"])
                    and not any(row.get("source") in obsolete for row in results)):
                print(f"Verified search_code: {attributes['sourcePath']}:{attributes['startLine']}-{attributes['endLine']}", flush=True)
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError(f"Could not verify {source} via search_code: {detail}.")
            time.sleep(min(5, remaining))


def main():
    args, bucket, prefix = parse_args()
    directory, chunks, files = export_chunks(args.maven_repo_local)
    targets = {prefix + file.relative_to(directory).as_posix(): file for file in files}
    s3_uri = f"s3://{bucket}/{prefix}"
    print(f"Exported {len(chunks)} chunks to {directory.relative_to(PROJECT)}", flush=True)
    for key, file in targets.items():
        print(f"  {file.relative_to(directory)} -> s3://{bucket}/{key}")
    print(f"Bedrock: {args.knowledge_base_id}/{args.data_source_id}. MCP: {args.mcp_url}", flush=True)
    if not args.apply:
        print("DRY RUN: AWS and MCP were not contacted. Apply checks the data source and S3 inventory, "
              "uploads changed files, removes obsolete exporter objects, runs ingestion, and verifies search_code.")
        return

    aws = AwsCli(args)
    data_source = aws.call("bedrock-agent", "get-data-source", *aws.data_source)["dataSource"]["dataSourceConfiguration"]
    s3 = data_source.get("s3Configuration", {})
    if data_source["type"] != "S3" or s3.get("bucketArn") != f"arn:aws:s3:::{bucket}" or s3.get("inclusionPrefixes") != [prefix]:
        raise RuntimeError(f"Bedrock data source does not match the dedicated prefix {s3_uri}.")
    jobs = aws.call("bedrock-agent", "list-ingestion-jobs", *aws.data_source)
    if any(job["status"] in ACTIVE_JOBS for job in jobs["ingestionJobSummaries"]):
        raise RuntimeError("A Bedrock ingestion is already running. Retry after it completes.")
    with McpClient(args.mcp_url) as mcp:
        obsolete = sync_s3(aws, bucket, prefix, targets)
        ingest(aws, args.timeout)
        verify_index(mcp, directory, chunks, s3_uri, obsolete, args.timeout)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
