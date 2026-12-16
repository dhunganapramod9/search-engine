import pytest

from scripts.evaluate import precision_at_k, reciprocal_rank, run_evaluation
from tests.helpers import FakeEmbedder


def test_precision_penalizes_missing_ranks():
    assert precision_at_k([1], [1], 3) == pytest.approx(1 / 3)


def test_metrics_rank_distinct_documents():
    assert precision_at_k([1, 3], [1, 1, 1, 2, 3], 3) == pytest.approx(2 / 3)
    assert reciprocal_rank([3], [1, 1, 2, 3]) == pytest.approx(1 / 3)
    assert reciprocal_rank([9], [1, 2]) == 0


def test_sample_evaluation_is_isolated(tmp_path, monkeypatch):
    from pathlib import Path

    sample = Path(__file__).resolve().parents[1] / "eval/sample_queries.json"
    monkeypatch.chdir(tmp_path)
    result = run_evaluation(sample, embedder=FakeEmbedder())
    assert result["queries"] >= 3
    assert 0 < result["precision_at_3"] <= 1
    assert not list(tmp_path.iterdir())


def test_existing_index_labels_beyond_fifth_result(tmp_path, monkeypatch):
    import json

    from app import _build_services
    from config import Config

    config = Config(database_path=str(tmp_path / "index.db"), uploads_dir=str(tmp_path))
    monkeypatch.setattr("scripts.evaluate.Config", lambda: config)
    _, ingest, _, _ = _build_services(config, embedder=FakeEmbedder())
    for i in range(5):
        ingest.ingest_document(f"{i}.txt", b"python backend")
    last = ingest.ingest_document("last.txt", b"ml model")
    labels = tmp_path / "labels.json"
    case = {"query": "python backend", "relevant_document_ids": [last["document_id"]]}
    labels.write_text(json.dumps({"queries": [case]}))
    assert run_evaluation(labels, FakeEmbedder()) == {
        "queries": 1,
        "precision_at_3": 0,
        "mrr": 0.1667,
    }
    case["relevant_document_ids"] = [999]
    labels.write_text(json.dumps({"queries": [case]}))
    with pytest.raises(ValueError, match="unindexed"):
        run_evaluation(labels, FakeEmbedder())
