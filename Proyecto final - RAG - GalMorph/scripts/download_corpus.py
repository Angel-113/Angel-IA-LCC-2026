"""Acquire GalMorph's bounded class corpus. Run from your repository root.

Downloads original PDFs and text from selected OpenStax sections. The JSON
registry is not scientific evidence. Review rights before indexing or sharing.
Thank you to arXiv for use of its open access interoperability.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader
from io import BytesIO

HERE = Path(__file__).resolve().parent
FOLDERS = dict(
    C1="01_foundations",
    C2="02_basic_theories",
    C3="03_advanced_theories",
    C4="04_research_infrastructure",
    C5="05_research_frontier",
)
MAX_BYTES = 40 * 1024 * 1024
NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
API = "https://export.arxiv.org/api/query"
ID_PATTERN = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(?:v\d+)?", re.I)


def read_json(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    tmp.replace(path)


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class RateLimited(Exception):
    """Stop acquisition on provider throttling; do not hammer the server."""


class Client:
    def __init__(self, contact):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = f"GalMorph-ClassCorpus/1.0 ({contact})"
        self.last = {}

    def close(self):
        self.session.close()

    def fetch(self, url, params=None):
        host = urlparse(url).hostname or ""
        key = "arxiv" if host == "arxiv.org" or host.endswith(".arxiv.org") else host
        delay = 3.2 if key == "arxiv" else 1.0
        for attempt in range(3):
            time.sleep(max(0, delay - (time.monotonic() - self.last.get(key, 0))))
            try:
                with self.session.get(
                    url, params=params, timeout=(12, 60), stream=True
                ) as response:
                    if response.status_code == 429:
                        raise RateLimited(
                            f"HTTP 429 from {host}; retry after {response.headers.get('Retry-After', 'provider cooldown')}"
                        )
                    response.raise_for_status()
                    parts, size = [], 0
                    for part in response.iter_content(65536):
                        size += len(part)
                        if size > MAX_BYTES:
                            raise ValueError("response exceeds 40 MiB safety limit")
                        parts.append(part)
                    return b"".join(parts), response.url
            except requests.RequestException as exc:
                status = exc.response.status_code if exc.response is not None else None
                if attempt == 2 or (status is not None and status < 500):
                    raise
                time.sleep(2 ** (attempt + 1))
            finally:
                self.last[key] = time.monotonic()
        raise RuntimeError("unreachable")


def clean_html(raw, title, url):
    soup = BeautifulSoup(raw, "html.parser")
    for node in soup.select(
        "script, style, nav, footer, header, aside, noscript, button, svg"
    ):
        node.decompose()
    # Prefer a content container; do not save a bare application shell.
    main = (
        soup.select_one(
            '[data-type="page"], .os-page, main article, article, main, [role="main"]'
        )
        or soup.body
    )
    if main is None:
        raise ValueError("no article body")
    text = "\n".join(
        line.strip() for line in main.get_text("\n").splitlines() if line.strip()
    )
    if len(text.split()) < 250:
        raise ValueError(
            "HTML has too little usable text; may require manual acquisition"
        )
    return (
        f"{title}\nSource: {url}\nAttribution: OpenStax, Astronomy 2e.\n"
        "Text-only extraction; book license CC BY-NC-SA 4.0; check individual credits.\n\n"
        + text
        + "\n"
    ).encode("utf-8")


def validate_pdf(raw):
    if not raw.startswith(b"%PDF-"):
        raise ValueError("response is not a PDF")
    reader = PdfReader(BytesIO(raw))
    if reader.is_encrypted or not reader.pages:
        raise ValueError("encrypted or empty PDF")
    # A sanity check, not complete extraction validation.
    sample = " ".join((page.extract_text() or "") for page in reader.pages[:3])
    if len(sample.split()) < 40:
        raise ValueError("PDF has too little extractable text on first three pages")
    return len(reader.pages)


def base_arxiv_id(value):
    return re.sub(r"v\d+$", "", value)


def parse_feed(raw):
    root = ET.fromstring(raw)
    for entry in root.findall("a:entry", NS):
        ident = entry.findtext("a:id", "", NS).split("/abs/")[-1]
        if not ID_PATTERN.fullmatch(ident):
            continue
        title = " ".join(entry.findtext("a:title", "", NS).split())
        authors = [a.text for a in entry.findall("a:author/a:name", NS) if a.text]
        published = entry.findtext("a:published", "", NS)
        yield dict(
            arxiv_id=base_arxiv_id(ident),
            arxiv_version=ident,
            title=title,
            authors=authors,
            arxiv_published=published,
            arxiv_updated=entry.findtext("a:updated", "", NS),
            doi=entry.findtext("arxiv:doi", None, NS),
            journal_ref=entry.findtext("arxiv:journal_ref", None, NS),
            source_url="https://arxiv.org/abs/" + ident,
            download_url="https://arxiv.org/pdf/" + ident,
        )


def enrich_seeds(client, rows):
    ids = [r["arxiv_id"] for r in rows if r.get("arxiv_id")]
    if not ids:
        return
    raw, _ = client.fetch(API, {"id_list": ",".join(ids), "max_results": len(ids)})
    entries = {r["arxiv_id"]: r for r in parse_feed(raw)}
    for row in rows:
        data = entries.get(row.get("arxiv_id"))
        if data:
            row.update({k: v for k, v in data.items() if v is not None})


def discover(client, topic, taxonomy, count):
    term = taxonomy[topic]["name"]
    # Broad topical candidates; expert review is still required.
    query = f'(cat:astro-ph.GA OR cat:astro-ph.CO OR cat:astro-ph.IM) AND (all:"{term}" OR (all:"galaxy" AND all:"{term}"))'
    raw, _ = client.fetch(
        API,
        {
            "search_query": query,
            "start": 0,
            "max_results": count,
            "sortBy": "submittedDate" if topic.startswith("C5") else "relevance",
            "sortOrder": "descending",
        },
    )
    result = []
    for row in parse_feed(raw):
        row.update(
            document_id="arxiv-" + row["arxiv_id"].replace("/", "-"),
            topic_ids=[topic],
            source_type="arxiv_eprint",
            format="pdf",
            publication_year=None,
            license=None,
            rights_review_required=True,
            selection="discovered_unreviewed",
            query=query,
        )
        result.append(row)
    return result


def acquire(client, row, root, manifest):
    docid = row["document_id"]
    primary = row["topic_ids"][0].split(".")[0]
    if not re.fullmatch(r"[A-Za-z0-9.-]+", docid):
        raise ValueError("unsafe document ID")
    folder = root / "corpus" / FOLDERS[primary]
    path = folder / f"{docid}.{row['format']}"
    old = manifest.get(docid, {})
    if (
        old.get("status") == "downloaded"
        and old.get("path") == str(path.relative_to(root))
        and path.is_file()
    ):
        if sha256(path.read_bytes()) == old.get("sha256"):
            return old, "cached"
    raw, final_url = client.fetch(row["download_url"])
    if row["format"] == "pdf":
        pages = validate_pdf(raw)
        data = raw
    elif row["format"] == "txt":
        pages = None
        data = clean_html(raw, row["title"], row["source_url"])
    else:
        raise ValueError("unsupported format")
    digest = sha256(data)
    record = dict(
        row,
        primary_category=primary,
        secondary_categories=sorted(
            {t.split(".")[0] for t in row["topic_ids"]} - {primary}
        ),
        downloaded_at=utcnow(),
        final_url=final_url,
        sha256=digest,
        bytes=len(data),
        page_count=pages,
        status="downloaded",
        path=str(path.relative_to(root)),
    )
    for key, previous in manifest.items():
        if (
            key != docid
            and previous.get("status") == "downloaded"
            and previous.get("sha256") == digest
        ):
            target = root / previous["path"]
            if target.is_file() and sha256(target.read_bytes()) == digest:
                record.update(
                    status="duplicate", duplicate_of=key, path=previous["path"]
                )
                return record, "duplicate"
    folder.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".part")
    temp.write_bytes(data)
    temp.replace(path)
    return record, "downloaded"


def coverage(manifest, taxonomy):
    counts = Counter(
        t
        for record in manifest.values()
        if record.get("status") == "downloaded"
        for t in set(record["topic_ids"])
    )
    return {t: dict(value, tagged_documents=counts[t]) for t, value in taxonomy.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path.cwd(), help="GalMorph repository root"
    )
    parser.add_argument(
        "--contact",
        default="educational corpus; sequential requests",
        help="Contact email for User-Agent (recommended)",
    )
    parser.add_argument(
        "--category",
        choices=FOLDERS,
        action="append",
        help="Only selected primary categories; repeatable",
    )
    parser.add_argument(
        "--limit", type=int, help="Limit number of planned seed documents"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List planned seeds without network calls or writes",
    )
    parser.add_argument(
        "--discover",
        action="append",
        metavar="TOPIC_ID",
        help="Discover candidates for a taxonomy topic; repeatable",
    )
    parser.add_argument(
        "--per-topic", type=int, default=3, choices=range(1, 11), metavar="1-10"
    )
    parser.add_argument(
        "--download-discovered",
        action="store_true",
        help="Also acquire unreviewed discovered papers locally",
    )
    args = parser.parse_args()
    root = args.root.resolve()
    registry = read_json(HERE / "sources.json")
    taxonomy = read_json(HERE / "taxonomy.json")
    rows = registry["documents"]
    if args.category:
        rows = [r for r in rows if r["topic_ids"][0].split(".")[0] in args.category]
    if args.limit is not None:
        if args.limit < 0:
            parser.error("--limit must be nonnegative")
        rows = rows[: args.limit]
    for topic in args.discover or []:
        if topic not in taxonomy:
            parser.error(f"Unknown topic: {topic}")
    if args.dry_run:
        for r in rows:
            print(r["topic_ids"][0], r["title"], r["source_url"])
        print(
            f"{len(rows)} seeds; {len(taxonomy)} taxonomy topics; {len(registry['scientific_websites'])} scientific websites registered."
        )
        return 0

    metadata = root / "corpus_metadata"
    manifest_path = metadata / "manifest.json"
    manifest = read_json(manifest_path, {})
    candidates = read_json(metadata / "discovered.json", {})
    for category in FOLDERS.values():
        (root / "corpus" / category).mkdir(parents=True, exist_ok=True)
    write_json(metadata / "sources.json", registry)
    write_json(metadata / "taxonomy.json", taxonomy)
    client = Client(args.contact)
    errors = 0
    stopped = False
    try:
        # Optional metadata enrichment. Fixed seed URLs still work if API is unavailable.
        pending = [
            r
            for r in rows
            if manifest.get(r["document_id"], {}).get("status") != "downloaded"
        ]
        try:
            enrich_seeds(client, pending)
        except RateLimited:
            raise
        except (requests.RequestException, ET.ParseError, ValueError) as exc:
            print(
                f"Metadata enrichment unavailable; using curated identifiers: {exc}",
                file=sys.stderr,
            )
        for topic in args.discover or []:
            try:
                for row in discover(client, topic, taxonomy, args.per_topic):
                    previous = candidates.get(row["document_id"], {})
                    row["topic_ids"] = list(
                        dict.fromkeys(previous.get("topic_ids", []) + row["topic_ids"])
                    )
                    candidates[row["document_id"]] = row
                write_json(metadata / "discovered.json", candidates)
            except RateLimited:
                raise
            except (requests.RequestException, ET.ParseError, ValueError) as exc:
                errors += 1
                print(f"Discovery failed for {topic}: {exc}", file=sys.stderr)
        if args.download_discovered:
            seed_ids = {r["document_id"] for r in registry["documents"]}
            rows += [
                r
                for key, r in candidates.items()
                if key not in seed_ids
                and (
                    not args.category
                    or r["topic_ids"][0].split(".")[0] in args.category
                )
            ]
        for index, row in enumerate(rows, 1):
            key = row["document_id"]
            try:
                record, state = acquire(client, row, root, manifest)
                manifest[key] = record
                print(f"[{index}/{len(rows)}] {state}: {row['title']}", flush=True)
            except RateLimited:
                raise
            except Exception as exc:
                # PDF parser errors also arrive here; report, never silently skip.
                errors += 1
                manifest[key] = dict(
                    row, status="failed", error=str(exc), attempted_at=utcnow()
                )
                print(
                    f"[{index}/{len(rows)}] FAILED: {row['title']}: {exc}",
                    file=sys.stderr,
                )
            write_json(manifest_path, manifest)
    except RateLimited as exc:
        stopped = True
        print(f"Stopped: {exc}", file=sys.stderr)
    finally:
        client.close()
        write_json(manifest_path, manifest)
        report = coverage(manifest, taxonomy)
        write_json(metadata / "coverage.json", report)
        status = Counter(r["status"] for r in manifest.values())
        print(f"Corpus status: {dict(status)}")
        print(
            f"Topics with at least one tagged document: {sum(r['tagged_documents'] > 0 for r in report.values())}/{len(taxonomy)} (not verified evidence coverage)."
        )
        print(f"Manifest: {manifest_path}")
    return int(bool(errors or stopped))


if __name__ == "__main__":
    raise SystemExit(main())
