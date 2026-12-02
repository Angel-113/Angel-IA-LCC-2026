import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from download_corpus import acquire, clean_html, coverage, parse_feed, validate_pdf


class AcquisitionTests(unittest.TestCase):
    def test_html(self):
        html = (
            "<main><article><p>"
            + "Galaxy structure and evolution. " * 100
            + "</p></article></main>"
        ).encode()
        output = clean_html(html, "Test chapter", "https://example.org/")
        self.assertIn(b"Galaxy structure", output)
        self.assertIn(b"Source: https://example.org/", output)
        with self.assertRaises(ValueError):
            clean_html(
                b"<html><body>Loading...</body></html>", "Test", "https://example.org/"
            )

    def test_pdf_rejects_html(self):
        with self.assertRaises(ValueError):
            validate_pdf(b"<html>Not a PDF</html>")

    def test_metadata_feed(self):
        feed = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <id>http://arxiv.org/abs/1403.2783v2</id><title>Example paper</title>
          <author><name>Example Author</name></author>
          <published>2014-01-01</published></entry></feed>"""
        row = list(parse_feed(feed))[0]
        self.assertEqual(row["arxiv_id"], "1403.2783")
        self.assertEqual(row["arxiv_version"], "1403.2783v2")
        self.assertEqual(row["authors"], ["Example Author"])

    def test_acquisition_cache_and_coverage(self):
        client = Mock()
        client.fetch.return_value = (
            (
                "<main><p>" + "Galaxy structure and evolution. " * 100 + "</p></main>"
            ).encode(),
            "https://example.org/",
        )
        row = dict(
            document_id="test",
            topic_ids=["C1.01", "C2.01"],
            format="txt",
            title="Test chapter",
            source_url="https://example.org/",
            download_url="https://example.org/",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = {}
            record, state = acquire(client, row, root, manifest)
            self.assertEqual(state, "downloaded")
            self.assertTrue((root / record["path"]).exists())
            manifest["test"] = record
            _, state = acquire(client, row, root, manifest)
            self.assertEqual(state, "cached")
            self.assertEqual(client.fetch.call_count, 1)
            record2, state = acquire(
                client, dict(row, document_id="other"), root, manifest
            )
            self.assertEqual(state, "duplicate")
            self.assertEqual(record2["duplicate_of"], "test")
            self.assertEqual(
                coverage(manifest, {"C2.01": {}, "C3.01": {}})["C2.01"][
                    "tagged_documents"
                ],
                1,
            )

    def test_registry(self):
        root = Path(__file__).parent
        registry = json.loads((root / "sources.json").read_text())
        taxonomy = json.loads((root / "taxonomy.json").read_text())
        self.assertEqual(len(taxonomy), 87)
        self.assertEqual(len(registry["documents"]), 30)
        ids = [d["document_id"] for d in registry["documents"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(
            all(t in taxonomy for d in registry["documents"] for t in d["topic_ids"])
        )


if __name__ == "__main__":
    unittest.main()
