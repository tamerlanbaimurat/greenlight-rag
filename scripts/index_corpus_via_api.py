#!/usr/bin/env python3
"""Index a downloaded PDF corpus through the running HTTP API."""

from __future__ import annotations

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import httpx


def _get_documents(api_url: str) -> list[dict[str, Any]]:
    response = httpx.get(f"{api_url}/documents", params={"limit": 500}, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if not payload.get("success"):
        raise RuntimeError("The API did not return a successful document list")
    return payload.get("documents", [])


def _upload_one(api_url: str, pdf_path: Path, timeout_seconds: float) -> dict[str, Any]:
    last_error = "unknown upload error"
    for attempt in range(2):
        try:
            with pdf_path.open("rb") as pdf:
                response = httpx.post(
                    f"{api_url}/upload",
                    files={"file": (pdf_path.name, pdf, "application/pdf")},
                    timeout=httpx.Timeout(timeout_seconds, connect=30),
                )
            response.raise_for_status()
            payload = response.json()
            return {
                "filename": pdf_path.name,
                "success": bool(payload.get("success")),
                "chunks_indexed": payload.get("chunks_indexed", 0),
                "unchanged": payload.get("unchanged", False),
                "file_id": payload.get("file_id"),
                "error": None,
            }
        except (OSError, httpx.HTTPError, ValueError) as error:
            last_error = str(error)
            if attempt == 0:
                time.sleep(2)
    return {
        "filename": pdf_path.name,
        "success": False,
        "chunks_indexed": 0,
        "unchanged": False,
        "file_id": None,
        "error": last_error,
    }


def index_corpus(args: argparse.Namespace) -> int:
    api_url = args.api_url.rstrip("/")
    corpus_dir = args.corpus_dir.resolve()
    manifest_path = corpus_dir / "manifest.jsonl"
    pdf_dir = corpus_dir / "pdfs"
    if not manifest_path.is_file():
        raise SystemExit(f"Manifest not found: {manifest_path}")

    health = httpx.get(f"{api_url}/health", timeout=30)
    health.raise_for_status()
    health_payload = health.json()
    if health_payload.get("status") != "healthy":
        raise SystemExit(f"API is not healthy: {health_payload}")

    manifest = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    existing_names = {document.get("name") for document in _get_documents(api_url)}
    selected = [
        pdf_dir / record["filename"]
        for record in manifest
        if args.reupload_existing or record["filename"] not in existing_names
    ]
    missing = [path for path in selected if not path.is_file()]
    if missing:
        raise SystemExit(f"{len(missing)} manifest PDFs are missing from {pdf_dir}")

    already_indexed = len(manifest) - len(
        [record for record in manifest if record["filename"] not in existing_names]
    )
    print(
        f"API healthy; {already_indexed} corpus documents already indexed, "
        f"{len(selected)} selected for upload",
        flush=True,
    )
    if not selected:
        return 0

    output_path = corpus_dir / "index_results.jsonl"
    output_lock = threading.Lock()
    completed = 0
    failed: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                _upload_one, api_url, pdf_path, args.timeout_seconds
            ): pdf_path
            for pdf_path in selected
        }
        for future in as_completed(futures):
            result = future.result()
            completed += 1
            with output_lock, output_path.open("a", encoding="utf-8") as output:
                output.write(json.dumps(result, sort_keys=True) + "\n")
            if not result["success"]:
                failed.append(result)
            state = "ok" if result["success"] else "FAILED"
            action = "reused" if result["unchanged"] else "indexed"
            print(
                f"{action:7} {completed:3}/{len(selected)} {state:6} "
                f"chunks={result['chunks_indexed']:4} {result['filename']}",
                flush=True,
            )

    final_documents = _get_documents(api_url)
    final_names = {document.get("name") for document in final_documents}
    expected_names = {record["filename"] for record in manifest}
    absent = sorted(expected_names - final_names)
    summary = {
        "checked_at": time.time(),
        "manifest_documents": len(manifest),
        "api_documents_total": len(final_documents),
        "corpus_documents_visible": len(expected_names & final_names),
        "failed_responses": failed,
        "missing_from_api": absent,
    }
    (corpus_dir / "index_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    if failed or absent:
        print(
            f"Indexing incomplete: {len(failed)} failed responses, "
            f"{len(absent)} documents absent from the API",
            flush=True,
        )
        return 1
    print(f"All {len(expected_names)} corpus documents are visible in the API", flush=True)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--corpus-dir", type=Path, default=Path("data/arxiv-diverse-cc")
    )
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--timeout-seconds", type=float, default=900)
    parser.add_argument(
        "--reupload-existing",
        action="store_true",
        help=(
            "Upload every manifest file again. Unchanged documents reuse their "
            "embeddings and refresh the stored originals."
        ),
    )
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(index_corpus(parse_args()))
