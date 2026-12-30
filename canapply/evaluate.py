"""Measure both AI parts. Run with: python -m canapply.evaluate"""
import json
import time

from dotenv import load_dotenv

from .extract import ROOT, read_with_llm, read_with_rules
from .jobs import load_jobs
from .llm import LLM
from .retrieval import Retriever

FIELDS = ("workplace", "countries", "study", "sponsorship")


def load(name: str) -> list[dict]:
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


def reading_score(read, posts: list[dict]) -> float:
    """Share of the labelled facts that were read correctly."""
    right = 0
    for post in posts:
        found = read(post["text"])
        for field in FIELDS:
            value = getattr(found, field) if found else None
            right += sorted(value) == sorted(post[field]) if isinstance(value, list) else value == post[field]
    return right / (len(posts) * len(FIELDS))


def search_score(retriever: Retriever, questions: list[dict], method: str, k: int = 4) -> tuple[float, float]:
    """Hit rate: was the right section in the top k? MRR: how close to the top was it?"""
    hits, reciprocal = 0, 0.0
    for item in questions:
        found = [(c.job_id, c.section) for c in retriever.search(item["question"], k=k, method=method)]
        target = (item["job_id"], item["section"])
        if target in found:
            hits += 1
            reciprocal += 1 / (found.index(target) + 1)
    return hits / len(questions), reciprocal / len(questions)


def main() -> None:
    load_dotenv(ROOT / ".env")
    posts, questions, llm = load("labelled_posts.json"), load("questions.json"), LLM.from_env()

    print(f"Reading {len(posts)} new job posts\n\n| Reader | Correct facts |\n|---|---|")
    print(f"| text rules | {reading_score(read_with_rules, posts):.0%} |")
    if llm.client:
        def slowly(text: str):
            time.sleep(3)  # Stay under the free rate limit.
            return read_with_llm(text, llm)
        print(f"| {llm.model} | {reading_score(slowly, posts):.0%} |")
    else:
        print("| LLM | add GROQ_API_KEY to .env |")

    retriever = Retriever([c for job in load_jobs(ROOT / "data" / "jobs") for c in job.chunks], str(ROOT / ".chroma"))
    print(f"\nSearching with {len(questions)} questions\n\n| Search | Hit rate (top 4) | MRR |\n|---|---|---|")
    for method in ("keyword", "vector", "hybrid"):
        hit_rate, mrr = search_score(retriever, questions, method)
        print(f"| {method} | {hit_rate:.0%} | {mrr:.2f} |")


if __name__ == "__main__":
    main()
