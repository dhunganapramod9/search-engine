import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.append(str(Path(__file__).resolve().parents[1]))

from app import _build_services
from config import Config


def precision_at_k(relevant_ids, predicted_ids, k: int) -> float:
    top_k = list(dict.fromkeys(predicted_ids))[:k]
    return sum(doc_id in relevant_ids for doc_id in top_k) / k


def reciprocal_rank(relevant_ids, predicted_ids) -> float:
    for rank, doc_id in enumerate(dict.fromkeys(predicted_ids), start=1):
        if doc_id in relevant_ids:
            return 1.0 / rank
    return 0.0


def run_evaluation(eval_file: Path, embedder=None):
    payload = json.loads(eval_file.read_text(encoding="utf-8"))
    queries = payload["queries"]
    if not queries:
        raise ValueError("Expected at least one labeled query.")

    with TemporaryDirectory() as directory:
        config = Config()
        if "documents" in payload:
            config.database_path = str(Path(directory) / "evaluation.db")
            config.uploads_dir = str(Path(directory) / "uploads")
        storage, ingest, search, _ = _build_services(config, embedder=embedder)
        ids = {
            name: ingest.ingest_document(name, content.encode())["document_id"]
            for name, content in payload.get("documents", {}).items()
        }
        chunks = storage.get_all_chunks()
        indexed = {chunk["document_id"] for chunk in chunks}
        precisions, ranks = [], []
        for case in queries:
            if "documents" in payload:
                relevant = [ids[name] for name in case["relevant_documents"]]
            else:
                relevant = case["relevant_document_ids"]
            if not relevant or not indexed.issuperset(relevant):
                raise ValueError(f"Missing or unindexed labels for {case['query']!r}")
            results = search.hybrid_search(
                case["query"],
                limit=len(chunks),
                rerank_top_k=len(chunks),
                min_score=-1.0,
                semantic_weight=config.hybrid_semantic_weight,
                lexical_weight=config.hybrid_lexical_weight,
            )
            predicted = [item["document_id"] for item in results]
            precisions.append(precision_at_k(relevant, predicted, 3))
            ranks.append(reciprocal_rank(relevant, predicted))

    return {
        "queries": len(queries),
        "precision_at_3": round(sum(precisions) / len(queries), 4),
        "mrr": round(sum(ranks) / len(queries), 4),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Evaluate semantic search quality with labeled queries."
    )
    parser.add_argument(
        "--eval-file",
        default="eval/sample_queries.json",
        help="Path to evaluation query file.",
    )
    args = parser.parse_args()
    print(json.dumps(run_evaluation(Path(args.eval_file))))
