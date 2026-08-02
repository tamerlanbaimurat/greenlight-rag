#!/usr/bin/env python3
"""Download a diverse, explicitly Creative-Commons-licensed arXiv corpus."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import fitz
import httpx


OAI_BASE_URL = "https://oaipmh.arxiv.org/oai"
OAI_NS = "http://www.openarchives.org/OAI/2.0/"
ARXIV_NS = "http://arxiv.org/OAI/arXiv/"
USER_AGENT = "rag-embedding-corpus/1.0 (local retrieval evaluation)"


@dataclass(frozen=True)
class Domain:
    name: str
    set_spec: str


@dataclass(frozen=True)
class DateWindow:
    name: str
    start: str
    end: str


DOMAINS = (
    Domain("artificial-intelligence", "cs:cs:AI"),
    Domain("language-technology", "cs:cs:CL"),
    Domain("computer-vision", "cs:cs:CV"),
    Domain("machine-learning", "stat:stat:ML"),
    Domain("robotics", "cs:cs:RO"),
    Domain("security-privacy", "cs:cs:CR"),
    Domain("distributed-systems", "cs:cs:DC"),
    Domain("networking", "cs:cs:NI"),
    Domain("human-computer-interaction", "cs:cs:HC"),
    Domain("software-engineering", "cs:cs:SE"),
    Domain("quantitative-biology", "q-bio:q-bio:QM"),
    Domain("econometrics", "econ:econ:EM"),
    Domain("optimization", "math:math:OC"),
    Domain("cosmology", "physics:astro-ph:CO"),
    Domain("quantum-physics", "physics:quant-ph"),
)

DATE_WINDOWS = (
    DateWindow("2017-2019", "2017-01-01", "2019-12-31"),
    DateWindow("2020-2022", "2020-01-01", "2022-12-31"),
    DateWindow("2023-2024", "2023-01-01", "2024-12-31"),
    DateWindow("2025-2026", "2025-01-01", "2026-08-01"),
)

CC_BY_PATTERN = re.compile(
    r"^https?://creativecommons\.org/licenses/by/[0-9.]+/?$", re.IGNORECASE
)
CC0_PATTERN = re.compile(
    r"^https?://creativecommons\.org/publicdomain/zero/[0-9.]+/?$",
    re.IGNORECASE,
)


class SkipPdf(Exception):
    """The candidate PDF does not meet corpus constraints."""


class ArxivClient:
    def __init__(self, delay_seconds: float) -> None:
        self.delay_seconds = delay_seconds
        self._last_request_started = 0.0
        self._client = httpx.Client(
            follow_redirects=True,
            timeout=httpx.Timeout(90.0, connect=30.0),
            headers={"User-Agent": USER_AGENT},
        )

    def close(self) -> None:
        self._client.close()

    def _wait_for_slot(self) -> None:
        elapsed = time.monotonic() - self._last_request_started
        if elapsed < self.delay_seconds:
            time.sleep(self.delay_seconds - elapsed)
        self._last_request_started = time.monotonic()

    def get(self, url: str, *, params: dict[str, str] | None = None) -> httpx.Response:
        for attempt in range(4):
            self._wait_for_slot()
            try:
                response = self._client.get(url, params=params)
                if response.status_code not in {429, 502, 503, 504}:
                    response.raise_for_status()
                    return response
                retry_after = float(response.headers.get("Retry-After", "0") or 0)
            except (httpx.HTTPError, ValueError):
                if attempt == 3:
                    raise
                retry_after = 0
            time.sleep(max(retry_after, 2**attempt))
        raise RuntimeError("arXiv request retries exhausted")

    def stream_pdf(
        self,
        url: str,
        destination: Path,
        *,
        max_bytes: int,
    ) -> tuple[int, str, dict[str, str]]:
        for attempt in range(3):
            self._wait_for_slot()
            digest = hashlib.sha256()
            size = 0
            try:
                with self._client.stream("GET", url) as response:
                    response.raise_for_status()
                    content_type = response.headers.get("Content-Type", "").lower()
                    if "application/pdf" not in content_type:
                        raise SkipPdf(f"unexpected content type: {content_type or 'missing'}")

                    declared_size = int(response.headers.get("Content-Length", "0") or 0)
                    if declared_size > max_bytes:
                        raise SkipPdf(f"declared size {declared_size:,} exceeds limit")

                    with destination.open("wb") as output:
                        for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                            size += len(chunk)
                            if size > max_bytes:
                                raise SkipPdf(f"download exceeded {max_bytes:,} bytes")
                            digest.update(chunk)
                            output.write(chunk)

                    headers = {
                        "etag": response.headers.get("ETag", ""),
                        "last_modified": response.headers.get("Last-Modified", ""),
                        "content_disposition": response.headers.get(
                            "Content-Disposition", ""
                        ),
                    }
                    return size, digest.hexdigest(), headers
            except SkipPdf:
                destination.unlink(missing_ok=True)
                raise
            except (OSError, httpx.HTTPError):
                destination.unlink(missing_ok=True)
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
        raise RuntimeError("PDF request retries exhausted")


def _text(element: ET.Element | None) -> str:
    if element is None or not element.text:
        return ""
    return " ".join(element.text.split())


def _is_permissive_license(url: str) -> bool:
    return bool(CC_BY_PATTERN.fullmatch(url) or CC0_PATTERN.fullmatch(url))


def _parse_author(author: ET.Element) -> str:
    forenames = _text(author.find(f"{{{ARXIV_NS}}}forenames"))
    keyname = _text(author.find(f"{{{ARXIV_NS}}}keyname"))
    suffix = _text(author.find(f"{{{ARXIV_NS}}}suffix"))
    return " ".join(part for part in (forenames, keyname, suffix) if part)


def _parse_oai_records(
    xml_content: bytes,
    *,
    domain: Domain,
    window: DateWindow,
) -> tuple[list[dict[str, Any]], str | None, str | None]:
    root = ET.fromstring(xml_content)
    error = root.find(f"{{{OAI_NS}}}error")
    if error is not None:
        return [], None, error.attrib.get("code") or _text(error)

    candidates: list[dict[str, Any]] = []
    for record in root.findall(f".//{{{OAI_NS}}}record"):
        header = record.find(f"{{{OAI_NS}}}header")
        if header is None or header.attrib.get("status") == "deleted":
            continue
        metadata = record.find(f"{{{OAI_NS}}}metadata")
        if metadata is None:
            continue
        arxiv = metadata.find(f"{{{ARXIV_NS}}}arXiv")
        if arxiv is None:
            continue

        license_url = _text(arxiv.find(f"{{{ARXIV_NS}}}license"))
        if not _is_permissive_license(license_url):
            continue

        arxiv_id = _text(arxiv.find(f"{{{ARXIV_NS}}}id"))
        title = _text(arxiv.find(f"{{{ARXIV_NS}}}title"))
        if not arxiv_id or not title:
            continue

        authors_parent = arxiv.find(f"{{{ARXIV_NS}}}authors")
        authors = []
        if authors_parent is not None:
            authors = [
                name
                for author in authors_parent.findall(f"{{{ARXIV_NS}}}author")
                if (name := _parse_author(author))
            ]

        categories = _text(arxiv.find(f"{{{ARXIV_NS}}}categories")).split()
        candidates.append(
            {
                "arxiv_id": arxiv_id,
                "title": title,
                "authors": authors,
                "abstract": _text(arxiv.find(f"{{{ARXIV_NS}}}abstract")),
                "created": _text(arxiv.find(f"{{{ARXIV_NS}}}created")),
                "updated": _text(arxiv.find(f"{{{ARXIV_NS}}}updated")),
                "categories": categories,
                "license_url": license_url,
                "domain": domain.name,
                "oai_set": domain.set_spec,
                "date_window": window.name,
                "oai_datestamp": _text(header.find(f"{{{OAI_NS}}}datestamp")),
                "abstract_url": f"https://arxiv.org/abs/{arxiv_id}",
                "pdf_url": f"https://arxiv.org/pdf/{quote(arxiv_id, safe='/')}",
            }
        )

    token_element = root.find(f".//{{{OAI_NS}}}resumptionToken")
    token = _text(token_element) or None
    return candidates, token, None


def collect_candidates(
    client: ArxivClient,
    *,
    candidates_per_group: int,
    max_pages_per_group: int,
) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    seen_ids: set[str] = set()
    unavailable_domains: set[str] = set()

    for domain in DOMAINS:
        for window in DATE_WINDOWS:
            group_key = (domain.name, window.name)
            groups[group_key] = []
            if domain.name in unavailable_domains:
                continue
            params = {
                "verb": "ListRecords",
                "metadataPrefix": "arXiv",
                "set": domain.set_spec,
                "from": window.start,
                "until": window.end,
            }
            token: str | None = None
            pages = 0

            while pages < max_pages_per_group:
                request_params = (
                    {"verb": "ListRecords", "resumptionToken": token}
                    if token
                    else params
                )
                response = client.get(OAI_BASE_URL, params=request_params)
                records, token, error = _parse_oai_records(
                    response.content, domain=domain, window=window
                )
                pages += 1
                if error == "noRecordsMatch":
                    break
                if error == "badArgument":
                    unavailable_domains.add(domain.name)
                    print(
                        f"metadata {domain.name:28}: unavailable OAI set "
                        f"{domain.set_spec}; skipping domain",
                        flush=True,
                    )
                    break
                if error:
                    raise RuntimeError(
                        f"OAI error for {domain.set_spec}/{window.name}: {error}"
                    )

                for record in records:
                    if record["arxiv_id"] in seen_ids:
                        continue
                    seen_ids.add(record["arxiv_id"])
                    groups[group_key].append(record)
                    if len(groups[group_key]) >= candidates_per_group:
                        break
                if len(groups[group_key]) >= candidates_per_group or not token:
                    break

            print(
                f"metadata {domain.name:28} {window.name}: "
                f"{len(groups[group_key])} licensed candidates",
                flush=True,
            )

    per_domain: dict[str, list[dict[str, Any]]] = {}
    for domain in DOMAINS:
        domain_candidates = []
        for candidate_index in range(candidates_per_group):
            for window in DATE_WINDOWS:
                group = groups[(domain.name, window.name)]
                if candidate_index < len(group):
                    domain_candidates.append(group[candidate_index])
        per_domain[domain.name] = domain_candidates

    ordered: list[dict[str, Any]] = []
    longest_domain = max((len(items) for items in per_domain.values()), default=0)
    for candidate_index in range(longest_domain):
        for domain in DOMAINS:
            candidates = per_domain[domain.name]
            if candidate_index < len(candidates):
                ordered.append(candidates[candidate_index])
    return ordered


def _safe_filename(arxiv_id: str, title: str) -> str:
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ascii_title).strip("-").lower()
    slug = slug[:90] or "paper"
    safe_id = arxiv_id.replace("/", "-")
    return f"arxiv-{safe_id}--{slug}.pdf"


def _validate_pdf(path: Path) -> tuple[int, int]:
    try:
        with fitz.open(path) as document:
            if document.needs_pass:
                raise SkipPdf("password-protected PDF")
            page_count = document.page_count
            if page_count < 3:
                raise SkipPdf(f"only {page_count} pages")

            sample_count = min(page_count, 10)
            if sample_count == page_count:
                sample_pages = range(page_count)
            else:
                sample_pages = sorted(
                    {round(index * (page_count - 1) / (sample_count - 1)) for index in range(sample_count)}
                )
            extracted_chars = sum(
                len(document.load_page(page_number).get_text("text").strip())
                for page_number in sample_pages
            )
            if extracted_chars < 1_000:
                raise SkipPdf(f"only {extracted_chars} extracted sample characters")
            return page_count, extracted_chars
    except SkipPdf:
        raise
    except Exception as error:
        raise SkipPdf(f"invalid PDF: {error}") from error


def _load_manifest(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def _append_manifest(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as output:
        output.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _write_reports(output_dir: Path, records: list[dict[str, Any]]) -> None:
    fieldnames = [
        "arxiv_id",
        "title",
        "authors",
        "domain",
        "date_window",
        "created",
        "updated",
        "categories",
        "license_url",
        "abstract_url",
        "pdf_url",
        "filename",
        "size_bytes",
        "sha256",
        "page_count",
        "sample_extracted_chars",
    ]
    with (output_dir / "manifest.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for record in records:
            row = dict(record)
            row["authors"] = "; ".join(record.get("authors", []))
            row["categories"] = " ".join(record.get("categories", []))
            writer.writerow(row)

    total_bytes = sum(int(record["size_bytes"]) for record in records)
    domains: dict[str, int] = {}
    licenses: dict[str, int] = {}
    for record in records:
        domains[record["domain"]] = domains.get(record["domain"], 0) + 1
        licenses[record["license_url"]] = licenses.get(record["license_url"], 0) + 1
    summary = {
        "generated_at": datetime.now(UTC).isoformat(),
        "document_count": len(records),
        "total_bytes": total_bytes,
        "total_mib": round(total_bytes / (1024 * 1024), 2),
        "domains": dict(sorted(domains.items())),
        "licenses": dict(sorted(licenses.items())),
        "source": "arXiv OAI-PMH and arXiv PDF service",
    }
    (output_dir / "corpus_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (output_dir / "README.md").write_text(
        "# Diverse arXiv RAG test corpus\n\n"
        "Each PDF was selected from arXiv OAI-PMH metadata only when the record "
        "contained an explicit CC BY or CC0 license URL. `manifest.csv` and "
        "`manifest.jsonl` preserve title, authors, source URL, license, checksum, "
        "and validation metadata for every file. CC BY documents require attribution; "
        "consult each manifest entry before redistributing content.\n",
        encoding="utf-8",
    )


def download_corpus(args: argparse.Namespace) -> int:
    output_dir = args.output_dir.resolve()
    pdf_dir = output_dir / "pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.jsonl"

    records = _load_manifest(manifest_path)
    records = [
        record for record in records if (pdf_dir / record.get("filename", "")).is_file()
    ]
    existing_ids = {record["arxiv_id"] for record in records}
    total_bytes = sum(int(record["size_bytes"]) for record in records)
    if len(records) >= args.target:
        _write_reports(output_dir, records[: args.target])
        print(f"Corpus already contains {len(records)} valid PDFs", flush=True)
        return 0

    max_total_bytes = int(args.max_total_mib * 1024 * 1024)
    max_file_bytes = int(args.max_file_mib * 1024 * 1024)
    client = ArxivClient(args.delay_seconds)
    try:
        candidates = collect_candidates(
            client,
            candidates_per_group=args.candidates_per_group,
            max_pages_per_group=args.max_pages_per_group,
        )
        print(f"Collected {len(candidates)} unique licensed candidates", flush=True)

        for candidate in candidates:
            if len(records) >= args.target:
                break
            if candidate["arxiv_id"] in existing_ids:
                continue

            remaining_total = max_total_bytes - total_bytes
            remaining_documents = args.target - len(records)
            reserve = max(0, remaining_documents - 1) * 256 * 1024
            allowed_bytes = min(max_file_bytes, remaining_total - reserve)
            if allowed_bytes <= 0:
                break

            filename = _safe_filename(candidate["arxiv_id"], candidate["title"])
            final_path = pdf_dir / filename
            partial_path = final_path.with_suffix(".pdf.part")
            try:
                size, sha256, response_headers = client.stream_pdf(
                    candidate["pdf_url"], partial_path, max_bytes=allowed_bytes
                )
                page_count, extracted_chars = _validate_pdf(partial_path)
                partial_path.replace(final_path)
            except (SkipPdf, OSError, httpx.HTTPError) as error:
                partial_path.unlink(missing_ok=True)
                print(
                    f"skip {candidate['arxiv_id']}: {error}",
                    flush=True,
                )
                continue

            record = {
                **candidate,
                "filename": filename,
                "size_bytes": size,
                "sha256": sha256,
                "page_count": page_count,
                "sample_extracted_chars": extracted_chars,
                "downloaded_at": datetime.now(UTC).isoformat(),
                "response_headers": response_headers,
            }
            records.append(record)
            existing_ids.add(candidate["arxiv_id"])
            total_bytes += size
            _append_manifest(manifest_path, record)
            print(
                f"accepted {len(records):3}/{args.target}: {candidate['domain']:28} "
                f"{candidate['arxiv_id']:16} {size / (1024 * 1024):6.2f} MiB",
                flush=True,
            )
    finally:
        client.close()

    _write_reports(output_dir, records)
    if len(records) < args.target:
        print(
            f"Only {len(records)} PDFs met the constraints; rerun with a larger "
            "candidate/page limit to continue.",
            flush=True,
        )
        return 1

    print(
        f"Ready: {len(records)} PDFs, {total_bytes / (1024 * 1024):.2f} MiB, "
        f"manifest at {manifest_path}",
        flush=True,
    )
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=Path("data/arxiv-diverse-cc")
    )
    parser.add_argument("--target", type=int, default=120)
    parser.add_argument("--max-total-mib", type=float, default=700)
    parser.add_argument("--max-file-mib", type=float, default=15)
    parser.add_argument("--delay-seconds", type=float, default=3.2)
    parser.add_argument("--candidates-per-group", type=int, default=4)
    parser.add_argument("--max-pages-per-group", type=int, default=3)
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(download_corpus(parse_args()))
