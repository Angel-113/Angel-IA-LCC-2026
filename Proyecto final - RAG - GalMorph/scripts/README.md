# GalMorph corpus acquisition — class delivery

This is a bounded scientific-document downloader, not the complete RAG application.
It uses no Google API key, creates no embeddings, and does not modify ChromaDB.

## Install and run

Extract this folder into the repository (for example `GalMorph/scripts/corpus_acquisition/`).
From the GalMorph repository root, with the existing Python 3.10+ virtual environment activated:

```bash
python -m pip install -r scripts/corpus_acquisition/requirements-corpus.txt
python scripts/corpus_acquisition/download_corpus.py --dry-run
python scripts/corpus_acquisition/download_corpus.py --contact 'your-email@example.com'
```

If you extract the files directly into the repository root, replace the script and
requirements paths with `download_corpus.py` and `requirements-corpus.txt`.
Use `--root /path/to/GalMorph` if running from elsewhere.Replace the example
email with your own contact address if desired.
A rerun reuses checksum-verified downloads; failed downloads are attempted again.
Provider HTTP 429 stops acquisition; rerun after the indicated cooldown.
Only a single downloader process should write a given corpus at a time.

## Default dataset

30 source candidates: 21 arXiv papers/reviews (original PDF files) and 9 OpenStax Astronomy 2e sections (extracted TXT files).
Primary distribution C1/C2/C3/C4/C5: 7/6/5/8/4.
The curated tags touch 66 of the 87 original topics; this is not a guarantee of evidence coverage.
The `coverage.json` generated after running reports successful tagged downloads.
The other topics are preserved in the taxonomy for later expansion.
No full survey images, FITS catalogs, simulation snapshots, or commercial books are automatically downloaded.

`taxonomy.json` preserves the 87 numbered subtopics from the project discussion.
`sources.json` lists the 30 document candidates, 49 scientific websites
(including previously discussed observatories, surveys, archives, simulations and software),
five books for licensed manual acquisition, and 11 engineering links.
Some directory URLs are suggested entry points, not individually live-tested.
The directory is reference-only, not a recursive web crawler.
The engineering links are not part of the astronomy corpus.

## Output

```
corpus/
  01_foundations/
  02_basic_theories/
  03_advanced_theories/
  04_research_infrastructure/
  05_research_frontier/
corpus_metadata/
  sources.json
  taxonomy.json
  manifest.json
  coverage.json
  discovered.json       # only if discovery is used
```

`manifest.json` is keyed by document ID. Use records with `status == "downloaded"`, verify source rights and relevance,
and pass their `path` (relative to the repository root) to your ingestion pipeline.
Do not embed the registry, coverage report, or other JSON metadata as scientific evidence.
Preserve document ID, source URL, PDF page number (when available) and topic IDs as chunk metadata;
serialize lists to strings or use a separate relational mapping
if your vector store requires scalar fields. `arxiv_version`, complete authors,
DOI and journal reference are enriched from the API when available;
the fixed seed identifiers still work if metadata lookup fails.
A journal reference does not itself establish that the exact arXiv version was peer-reviewed.

## Optional expansion

```bash
# C5 only, from the original seeds
python scripts/corpus_acquisition/download_corpus.py --category C5
# Discover up to 3 candidates for each selected subtopic, without downloading seeds
python scripts/corpus_acquisition/download_corpus.py --limit 0 --discover C5.07 --discover C3.01 --per-topic 3
# After reviewing discovered.json, remove unsuitable candidates from it, then download remaining candidates
python scripts/corpus_acquisition/download_corpus.py --limit 0 --download-discovered
```

Discovery is a simple arXiv keyword search (not a scientific relevance classifier).
It may return few, irrelevant or no results. It is bounded to 10 results per specified topic
per query; only use it for modest acquisitions and follow arXiv terms.
Previously discovered candidates remain in `discovered.json`. New candidates are marked unreviewed.
The default acquisition is fixed-list, not a search for the latest papers.

## Rights and operational limits

Public access is not an unrestricted license. Check article-level terms and rights to download,
process, send content to Google's API and redistribute; `rights_review_required` is intentionally
true, and unknown paper licenses remain null.
OpenStax's book license is CC BY-NC-SA 4.0, subject to third-party credits; maintain attribution
and applicable license obligations.
Commercial textbooks are listed for manual, licensed acquisition only.
Keep original downloaded documents out of a public Git repository unless permissions are verified.
Suggested `.gitignore` entries (add to existing file, don't replace it):

```
/corpus/
/corpus_metadata/manifest.json
/corpus_metadata/coverage.json
/corpus_metadata/discovered.json
```

Version-control the script, curated registry and taxonomy. If you need a reproducibility lock,
export reviewed manifest records with document identifiers,
exact versions and hashes (without private paths/credentials).
Thank you to arXiv for use of its open access interoperability.
See https://info.arxiv.org/help/api/tou.html and https://openstax.org/books/astronomy-2e/pages/preface.

## Verification

```bash
cd scripts/corpus_acquisition
python -m unittest -v test_download_corpus.py
```

Offline tests cover registry consistency, HTML extraction, rejected non-PDF payloads,
Atom metadata parsing, caching, content-hash deduplication and coverage.
Live downloads were not tested successfully in the generation environment because
network DNS access was unavailable.
Website HTML may require manual acquisition if it is rendered only through JavaScript.
Formulae and tables still require careful inspection in your later parsing pipeline.
