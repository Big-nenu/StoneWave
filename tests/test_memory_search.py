import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mem_engine import StoneWaveEngine
from memory_search import search


class OfflineEmbeddings:
    scheme = "hybrid-test"

    def doc(self, _text, _retries=3):
        return [1.0, 0.0]

    def docs(self, texts, **_kwargs):
        return [[1.0, 0.0] for _ in texts]

    def queries(self, texts):
        return [None for _ in texts]


class HybridSearchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "memory.db"
        self.embedder = OfflineEmbeddings()
        self.engine = StoneWaveEngine(self.path, embedder=self.embedder)
        self.addCleanup(self.engine.close)

    def add(self, text, namespace="default"):
        self.engine.import_records([{"content": text, "namespace": namespace}],
                                   run_dream=False, reinforce=False)
        return next(row[0] for row in self.engine.list_facts(namespace) if row[1] == text)

    def test_lexical_search_works_without_query_embeddings_and_respects_scope(self):
        self.add("El módulo Brújula registra telemetría en Parquet.")
        self.add("El módulo Brújula registra telemetría en CSV.", "otra")
        evidence = search(self.engine, "¿Dónde registra Brújula su telemetría?", "default")
        self.assertEqual([r["content"] for r in evidence["active"]],
                         ["El módulo Brújula registra telemetría en Parquet."])
        self.assertFalse(evidence["semantic_available"])

    def test_exact_unknown_does_not_pull_a_neighbor(self):
        self.add("El sensor térmico AX-314 tiene una calibración guardada.")
        self.engine.embedder.queries = lambda texts: [[1.0, 0.0] for _ in texts]
        result = search(self.engine, "¿Cuál es la calibración del sensor AX-315?", "default")
        self.assertFalse(any(result[key] for key in ("active", "archived", "history", "conclusions")))

    def test_history_is_separate_and_resolves_current_replacement(self):
        rid = self.add("El proyecto Vela usa el piezoeléctrico AX-314.")
        self.engine.update_memory(rid, "El proyecto Vela usa el piezoeléctrico AX-515.")
        result = search(self.engine, "¿Qué pasó con el AX-314?", "default")
        self.assertFalse(result["active"])
        self.assertEqual(result["history"][0]["reason"], "reemplazado")
        self.assertIn("AX-515", result["history"][0]["current"])

    def test_read_only_engine_keeps_archive_and_bytes_unchanged(self):
        self.add("La antena del observatorio Vela lleva el número AX-314.")
        with closing(self.engine._connect()) as conn, conn:
            conn.execute("UPDATE facts SET energy=0.01, last_used=1")
        self.engine.decay()
        self.assertEqual(self.engine.list_facts(), [])
        before = self.path.read_bytes()
        reader = StoneWaveEngine(self.path, embedder=self.embedder, read_only=True)
        try:
            result = search(reader, "¿Cuál era el número AX-314?", "default")
            self.assertFalse(result["active"])
            self.assertEqual(len(result["archived"]), 1)
            self.assertIsNone(reader.backup(keep_days=7))
            with self.assertRaises(sqlite3.OperationalError):
                reader.clear_db()
        finally:
            reader.close()
        self.assertEqual(self.path.read_bytes(), before)

    def test_existing_writer_does_not_change_bytes_on_open_or_create_missing_db(self):
        before = self.path.read_bytes()
        writer = StoneWaveEngine(self.path, embedder=self.embedder, existing_only=True)
        writer.close()
        self.assertEqual(self.path.read_bytes(), before)
        missing = self.path.with_name("missing.db")
        with self.assertRaises(sqlite3.OperationalError):
            StoneWaveEngine(missing, embedder=self.embedder, existing_only=True)
        self.assertFalse(missing.exists())

    def test_retirement_invalidates_related_conclusions(self):
        rid = self.add("El faro usa la batería LK-815.")
        with closing(self.engine._connect()) as conn, conn:
            cid = conn.execute(
                "INSERT INTO conclusions(namespace, content, status) VALUES (?, ?, ?)",
                ("default", "Se usa una LK-815.", "confirmada"),
            ).lastrowid
            conn.execute("INSERT INTO conclusion_sources VALUES (?, ?)", (cid, rid))
        self.assertEqual(self.engine.forget(rid)["status"], "deleted")
        self.assertEqual(self.engine.list_conclusions(), [])
        self.assertEqual(self.engine.list_conclusion_history()[0]["reason"], "fuente_retirada")

    def test_mcp_abstains_instead_of_dumping_other_memories(self):
        self.add("El sensor térmico AX-314 tiene una calibración guardada.")
        self.engine.close()
        from importlib import import_module
        with patch.dict(os.environ, {"STONEWAVE_DB": str(self.path), "STONEWAVE_READ_ONLY": "true"}):
            with patch("mem_engine.Embedder", return_value=self.embedder):
                sys.modules.pop("mcp_server", None)
                server = import_module("mcp_server")
                try:
                    result = server.query_memory("¿Qué calibración tiene el AX-999?")
                    self.assertIn("Sin evidencia vigente", result)
                    self.assertNotIn("AX-314", result)
                finally:
                    server.engine.close()
                    sys.modules.pop("mcp_server", None)


if __name__ == "__main__":
    unittest.main()
