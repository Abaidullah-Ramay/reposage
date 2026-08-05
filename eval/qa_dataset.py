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
