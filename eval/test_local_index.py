"""In-process policy index, with a fake embedding model."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.rag import client, ingest, retrieve


def _vector(text):
    counts = [0.0] * 64
    for word in text.lower().split():
        counts[sum(map(ord, word)) % 64] += 1.0
    return counts


class LocalIndexCases(unittest.TestCase):
    def setUp(self):
        for patcher in (
            patch.dict(os.environ, {"QDRANT_URL": ""}),
            patch.object(client, "_local_client", None),
            patch.object(ingest, "VECTORS_FILE", ingest.ROOT / "no-such-file.json"),
            patch.object(ingest, "embedding_dim", return_value=64),
            patch.object(ingest, "embed_texts", side_effect=lambda texts: [_vector(t) for t in texts]),
            patch.object(retrieve, "embed_text", side_effect=_vector),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_index_is_built_once_from_every_policy_file(self):
        first = client.get_qdrant_client()
        self.assertIs(client.get_qdrant_client(), first)
        self.assertEqual(ingest.embed_texts.call_count, 1)
        count = first.count(retrieve.get_settings().qdrant_collection).count
        self.assertEqual(count, len(ingest.load_chunks()))

    def test_retrieval_works_without_a_server(self):
        chunks = retrieve.retrieve("What is the minimum annual leave per year?")
        self.assertEqual(len(chunks), 5)
        self.assertTrue(all(c["id"] and c["text"] for c in chunks))

    def test_precomputed_vectors_are_used_only_for_the_same_texts(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(ingest, "VECTORS_FILE", Path(folder) / "vectors.json"):
                ingest.precompute_vectors()
                chunks = ingest.load_chunks()
                ingest.embed_texts.reset_mock()
                self.assertEqual(len(ingest._policy_vectors(chunks)), len(chunks))
                ingest.embed_texts.assert_not_called()
                chunks[0] = {**chunks[0], "text": "amended"}
                ingest._policy_vectors(chunks)
                ingest.embed_texts.assert_called_once()

    def test_failed_build_is_retried(self):
        with patch.object(ingest, "embed_texts", side_effect=RuntimeError("no model")):
            with self.assertRaises(RuntimeError):
                client.get_qdrant_client()
        self.assertIsNotNone(client.get_qdrant_client())

    def test_ingest_explains_that_no_server_is_set(self):
        with self.assertRaisesRegex(RuntimeError, "QDRANT_URL"):
            ingest.ingest()


if __name__ == "__main__":
    unittest.main()
