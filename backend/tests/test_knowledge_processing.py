import unittest
from io import BytesIO

from fastapi import HTTPException, UploadFile

from app.modules.knowledge.processing import (
    CHUNK_SIZE, MAX_DOCUMENT_BYTES, OVERLAP, read_document, split_document,
)


class KnowledgeProcessingTests(unittest.TestCase):
    def test_offsets_and_overlap_reconstruct_long_paragraphs_and_unbroken_words(self):
        for text in ("x" * CHUNK_SIZE, "x" * (CHUNK_SIZE + 1), "Payment retry.\n\n" * 300):
            chunks = list(split_document(text))
            reconstructed = chunks[0]["content"]
            for index, chunk in enumerate(chunks, 1):
                self.assertEqual(chunk["sequence"], index)
                self.assertEqual(chunk["content"], text[chunk["start_offset"]:chunk["end_offset"]])
                self.assertLessEqual(len(chunk["content"]), CHUNK_SIZE)
                if index > 1:
                    self.assertEqual(chunk["start_offset"], chunks[index - 2]["end_offset"] - OVERLAP)
                    reconstructed += chunk["content"][OVERLAP:]
            self.assertEqual(reconstructed, text)

    def test_normalization_and_redaction_precede_overlap(self):
        raw = "\ufeffCafe\u0301\r\n" + "x" * (CHUNK_SIZE - 15) + " password=synthetic-secret\nRetry."
        file = UploadFile(BytesIO(raw.encode()), filename="payments.md")
        _, content = read_document(file)
        self.assertTrue(content.startswith("Caf\u00e9\n"))
        self.assertIn("[REDACTED]", content)
        for chunk in split_document(content):
            self.assertNotIn("synthetic-secret", chunk["content"])

    def test_reject_invalid_uploads(self):
        for filename, raw, expected in (
            ("../runbook.md", b"test", 422),
            ("example.pdf", b"test", 415),
            ("empty.txt", b" \t\n", 422),
            ("binary.md", b"\x00demo", 422),
            ("bad.txt", b"\xff", 422),
            ("oversize.txt", b"x" * (MAX_DOCUMENT_BYTES + 1), 413),
        ):
            with self.subTest(filename=filename), self.assertRaises(HTTPException) as error:
                read_document(UploadFile(BytesIO(raw), filename=filename))
            self.assertEqual(error.exception.status_code, expected)
