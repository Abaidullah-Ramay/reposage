"""Unit tests for agent/tools.py::find_tech_debt (deterministic, no LLM calls)."""

from agent.tools import find_tech_debt


def test_find_tech_debt_flags_todo_and_missing_docstrings(tmp_path):
    (tmp_path / "sample.py").write_text('''
def documented():
    """Has a docstring."""
    return 1

def undocumented():
    return 2

# TODO: refactor this before release
class Widget:
    def render(self):
        pass
''')

    findings = find_tech_debt.invoke({"repo_local_path": str(tmp_path)})

    assert any(f["kind"] == "todo" for f in findings)
    assert any(f["kind"] == "missing_docstring" and "undocumented" in f["detail"] for f in findings)
    assert any(f["kind"] == "missing_docstring" and "Widget" in f["detail"] for f in findings)
    # documented() should NOT be flagged
    assert not any("'documented'" in f["detail"] for f in findings)


def test_find_tech_debt_empty_repo_returns_no_findings(tmp_path):
    findings = find_tech_debt.invoke({"repo_local_path": str(tmp_path)})
    assert findings == []
