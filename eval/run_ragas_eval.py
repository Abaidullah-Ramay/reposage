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

from typing import Any

from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import LanguageModelInput
from langchain_openai import OpenAIEmbeddings
from ragas import EvaluationDataset, evaluate
from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.metrics import Faithfulness, AnswerRelevancy, ContextPrecision

from agent.tools import search_codebase
from config import settings
from eval.qa_dataset import QA_PAIRS, REPO_NAME


class JudgeChatAnthropic(ChatAnthropic):
    """
    A ChatAnthropic variant that never sends `temperature` to the API.

    ragas 0.2.15 pins the judge LLM to a near-zero temperature for
    determinism, injecting it two different ways (as a kwarg on the sync
    path, and by mutating `.temperature` on the async path). Claude 5 models
    reject `temperature` outright with a 400, which turns every metric into
    NaN. Both injection paths converge on the request payload, so dropping
    the key there covers them at once and keeps the judge on the same model
    the rest of RepoSage uses.
    """

    def _get_request_payload(
        self,
        input_: LanguageModelInput,
        *,
        stop: list[str] | None = None,
        **kwargs: Any,
    ) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        payload.pop("temperature", None)
        return payload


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
        JudgeChatAnthropic(model=settings.anthropic_model, api_key=settings.anthropic_api_key)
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
