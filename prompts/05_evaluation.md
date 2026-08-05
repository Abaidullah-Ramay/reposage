# Phase 5 — Evaluation

Read `CLAUDE.md` if you haven't already this session. Two different
things need testing here, and they use different tools on purpose:

- **Deterministic tools** (chunking, tech-debt scanning, URL parsing) —
  already have pytest coverage from Phases 2–3. This phase just confirms
  it's complete and green.
- **RAG quality** (search + generation) — this is the part that can
  quietly hallucinate or retrieve badly, and needs a different kind of
  measurement: RAGAS, scored against a hand-curated Q&A set.

## Goal

Confirm the pytest suite is complete, and add a RAGAS evaluation harness
that scores faithfulness, answer relevancy, and context precision for
`search_codebase` + generation, against a fixed test repo.

## Deliverables

### `eval/qa_dataset.py`

```python
"""
Hand-curated Q&A ground truth for RAGAS evaluation, scoped to a single
test repo (pypa/sampleproject) so answers can be checked against a known,
stable codebase.
"""

REPO_URL = "https://github.com/pypa/sampleproject"
REPO_NAME = "sampleproject"

QA_PAIRS = [
    {
        "question": "What does the add_one function do?",
        "ground_truth": "It takes a number and returns that number plus one.",
    },
    {
        "question": "What tool does this project use to automate running its test suite?",
        "ground_truth": "It uses nox to automate running the test suite.",
    },
    {
        "question": "What is this project a sample of?",
        "ground_truth": (
            "It is a sample Python project that exists as an aid to the "
            "Python Packaging User Guide's tutorial on packaging and "
            "distributing projects."
        ),
    },
    {
        "question": "Is there a test class for the simple module, and what does it test?",
        "ground_truth": "Yes, TestSimple, which tests the add_one function.",
    },
]
```

### `eval/run_ragas_eval.py`

```python
"""
RAGAS-based evaluation of RepoSage's RAG quality against a hand-curated
Q&A set for a single test repo.

Requires the test repo to already be indexed (`python ingest.py <repo_url>`
from eval/qa_dataset.py's REPO_URL) and real ANTHROPIC_API_KEY /
OPENAI_API_KEY values in .env — this script makes real API calls and is
not free to run.

Note: ragas 0.2.15 is pinned in requirements-dev.txt alongside
`langchain-community<0.4`; newer langchain-community releases dropped the
legacy VertexAI shim that this ragas version imports at startup, which
breaks the import entirely if left unpinned.

Usage:
    python -m eval.run_ragas_eval
"""

from langchain_anthropic import ChatAnthropic
from langchain_openai import OpenAIEmbeddings
from ragas import EvaluationDataset, evaluate
from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.metrics import Faithfulness, AnswerRelevancy, ContextPrecision

from agent.tools import search_codebase
from config import settings
from eval.qa_dataset import QA_PAIRS, REPO_NAME


def _answer_question(question: str) -> tuple[str, list[str]]:
    """
    Run one question through search_codebase + the reasoning LLM, mirroring
    what the agent does at runtime.

    :param question: Natural-language question to answer.
    :return: Tuple of (generated answer, retrieved context strings).
    """
    results = search_codebase.invoke({"repo_name": REPO_NAME, "query": question, "k": 5})
    contexts = [r["content"] for r in results]

    llm = ChatAnthropic(model=settings.anthropic_model, api_key=settings.anthropic_api_key)
    context_block = "\n\n---\n\n".join(contexts)
    prompt = (
        f"Answer the question using only this context:\n\n{context_block}\n\n"
        f"Question: {question}"
    )
    response = llm.invoke(prompt)
    return getattr(response, "content", str(response)), contexts


def build_dataset() -> EvaluationDataset:
    """
    Run every Q&A pair through the pipeline and assemble a RAGAS dataset.

    :return: An EvaluationDataset with one row per Q&A pair, containing the
        question, generated answer, retrieved contexts, and ground truth.
    """
    rows = []
    for pair in QA_PAIRS:
        answer, contexts = _answer_question(pair["question"])
        rows.append({
            "user_input": pair["question"],
            "response": answer,
            "retrieved_contexts": contexts,
            "reference": pair["ground_truth"],
        })
    return EvaluationDataset.from_list(rows)


def main() -> None:
    dataset = build_dataset()

    judge_llm = LangchainLLMWrapper(
        ChatAnthropic(model=settings.anthropic_model, api_key=settings.anthropic_api_key)
    )
    judge_embeddings = LangchainEmbeddingsWrapper(
        OpenAIEmbeddings(model=settings.embedding_model, api_key=settings.openai_api_key)
    )

    result = evaluate(
        dataset=dataset,
        metrics=[Faithfulness(), AnswerRelevancy(), ContextPrecision()],
        llm=judge_llm,
        embeddings=judge_embeddings,
    )
    print(result)
    result.to_pandas().to_csv("eval/results.csv", index=False)
    print("Saved detailed results to eval/results.csv")


if __name__ == "__main__":
    main()
```

## Validation gate

1. Confirm dev dependencies are installed: `uv pip install -r requirements-dev.txt`
2. Full unit test suite, still green:
   ```bash
   pytest tests/ -v
   ```
   Should show 9 passing tests (3 clone + 4 chunker + 2 tech-debt).
3. Confirm the RAGAS imports actually resolve given the version pins:
   ```bash
   python -c "
   from ragas import EvaluationDataset, evaluate
   from ragas.llms import LangchainLLMWrapper
   from ragas.embeddings import LangchainEmbeddingsWrapper
   from ragas.metrics import Faithfulness, AnswerRelevancy, ContextPrecision
   print('ragas imports OK')
   "
   ```
   If this raises `ModuleNotFoundError: No module named
   'langchain_community.chat_models.vertexai'`, it means
   `langchain-community` got upgraded past 0.4 somehow — re-pin it:
   `uv pip install "langchain-community<0.4"`.
4. Run the real evaluation (costs a small amount of money — real
   Anthropic + OpenAI API calls):
   ```bash
   python -m eval.run_ragas_eval
   ```
   Confirm it prints scores for faithfulness, answer relevancy, and
   context precision, and writes `eval/results.csv`.

## Commit

```bash
git add .
git commit -m "Phase 5: pytest suite finalized, RAGAS evaluation harness"
```

## Before starting Phase 6

Nothing new to set up — Phase 6 (Streamlit UI) reuses the same `.env`
and Qdrant instance already configured. Just make sure Qdrant is still
running before starting that session.
