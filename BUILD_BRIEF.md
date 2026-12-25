# RepoSage — Build Brief

A specification for rebuilding this project from scratch. It describes intent,
the decisions that were forced by real problems, and the traps a rebuild will
walk into. It is not a description of the existing code, and the rebuild should
not try to reproduce that code's shape.

Every number here was measured during the investigation that produced this
document, on this machine, against three real repositories. Where something
could not be measured, it says so.

---

## 1. The goal, and one acceptance test

RepoSage points at a GitHub repository and lets a developer chat with it. Three
things it must do: answer "where/how/why" questions about the code with real
file citations, produce a tech-debt list, and generate an onboarding document.
Then it must *act* — file GitHub issues for the debt it found and publish the
onboarding doc to Notion — through the Model Context Protocol rather than
hand-rolled API clients. The point of the project is the last part. Plenty of
things answer questions about a codebase; the reason this one exists is that
the answer turns into an artifact in a system the team already uses.

It runs two front ends, a terminal REPL and a browser chat page, over exactly
one agent implementation. That constraint is load-bearing and is discussed in
section 6.

**Acceptance test.** Index `https://github.com/pypa/sampleproject`, then in a
single chat session ask three questions in order:

1. *"What does the add_one function do?"* — the answer must name
   `src/sample/simple.py` and describe returning the number plus one. It must
   arrive by actually retrieving that chunk, not from model background
   knowledge.
2. *"Any tech debt I should know about?"* — must return exactly these six
   findings, no more and no fewer, with these line numbers:

   ```
   noxfile.py:24            missing_docstring  function lint
   noxfile.py:33            missing_docstring  function build_and_check_dists
   noxfile.py:44            missing_docstring  function tests
   src/sample/simple.py:1   missing_docstring  function add_one
   tests/test_simple.py:10  missing_docstring  class TestSimple
   tests/test_simple.py:12  missing_docstring  function test_add_one
   ```

   Zero TODO/FIXME findings. This list is exact and reproducible because the
   scan is deterministic — see section 4.
3. *"Which of those would you fix first?"* — the word "those" must resolve
   against the previous answer, and the reply must be rendered as clean prose.

Step 3 is the case this project was hardest to get right, and it is the one to
build toward. It fails in three separate ways that are invisible until you try
it: conversation history has to survive across turns in a framework that reruns
the whole script on every interaction; the model's reply on that third turn
comes back as a *list of content blocks* rather than a string; and the raw
message history contains tool-call and tool-result messages that must not be
shown to the user. A rebuild that only ever tests single questions will pass
everything and still be broken here.

---

## 2. Inputs and data sources

The only input is a public GitHub repository URL. There is no dataset, no
licence question, and nothing is redistributed — repos are cloned to a local
cache and read.

Three repos were measured, and the spread matters when sizing the rebuild:

| Repo | Files | Bytes on disk | Chunks produced | Chars indexed | Tokens indexed |
|---|---|---|---|---|---|
| `pypa/sampleproject` | 12 | 13 KB | 12 | 5,054 | 1,177 |
| this repo | 38 | 126 KB | 160 | 114,758 | 27,801 |
| a real full-stack app | 301 | 2.8 MB | 744 | 740,217 | 173,360 |

These are small. A repo is not a big-data problem, and any design that assumes
it is will be over-built. The entire embedding corpus for a 300-file
application is under 200k tokens.

External services: an LLM API for reasoning, an embedding API, a vector store,
and two MCP servers (GitHub, Notion). The vector store ran as a local container
during normal use; all retrieval measurements in this document were taken with
an in-process vector store because the container daemon was not running at
investigation time. The client API and code paths were identical.

---

## 3. Data preparation, in order

### Clone

Shallow clone, 100 commits deep, into a local cache keyed by repo name. If the
directory already exists, pull; if the pull fails, silently keep whatever is on
disk rather than aborting the session. That silent fallback is a deliberate
availability choice — a dirty or diverged local copy should not stop you asking
questions — and it is right, but it means the rebuild must not promise
freshness anywhere in the UI.

**Trap: the cache and collection keys use only the last path segment.** Measured:
`alice/utils`, `bob/utils` and `gitlab.com/x/utils.git` all resolve to the same
name. Two different repos will silently share one vector collection and one
cache directory, and the second one you load will pull the first one's remote.
Key on `owner/repo` in the rebuild. This costs nothing to fix now and is
extremely confusing later.

### Chunk

Python files are split at function and class boundaries using the language's
own AST, so a retrieved chunk is a complete unit of meaning. Everything in a
file not covered by a function or class — imports, constants, the module
docstring — becomes one extra "module" chunk. Markdown and text files are split
at header lines. Everything else is skipped.

This is the decision the whole project rests on, and it is correct. But the
specific implementation has four defects worth knowing about, all measured:

**Decorators are silently dropped from every chunk.** The chunk starts at the
`def` line, and decorators sit above it. Measured: 3 of 3 decorated definitions
in `sampleproject`, 5 of 5 here, and 101 of 101 in the full-stack app lost
their decorators — 100% in every case. One real example: a `health_check`
function loses `@app.get('/health')`. Ask that codebase "what endpoints does
the API expose" and the retrieved chunks physically do not contain the routes.
For decorator-heavy code — web frameworks, test suites, task queues — the
decorator is often the most informationally dense line in the definition. **The
rebuild should start the chunk at the first decorator.**

I looked for a reason this was left as-is and found none: the chunker is
byte-identical to the original build specification, there are no fix commits
touching it, and no comment anywhere mentions decorators. This is an
unexamined defect, not a load-bearing decision.

**The module chunk is a franken-chunk with false metadata.** It concatenates
every non-covered, non-blank line in file order, so the docstring, the imports
and stray decorator fragments are welded into one blob, and blank lines are
stripped. It also reports its line span as the whole file: measured on one
file, a chunk containing 24 lines of content claims to span lines 1–144. If the
agent cites those numbers, it cites nonsense. Either give the module chunk a
truthful span or stop attaching one.

**A file that fails to parse is dropped entirely and silently.** Not
partially — the whole file, including its docstring and comments, contributes
nothing to the index and nothing is logged. A single Python 2 file, or one
using syntax newer than the interpreter you run, becomes invisible. None of the
three measured repos currently trip this. The rebuild should fall back to
indexing the raw text of an unparseable file rather than discarding it.

**Text files are chunked as if `#` meant "heading".** In Markdown it does; in
`requirements.txt`, config files and shell scripts it means "comment". Measured
on this repo's own `requirements.txt`: a four-line explanatory comment became
**four separate single-line chunks**, each embedded on its own. The most
carefully written explanation in the whole project was shredded into four
fragments that individually say almost nothing — and asking "why is mcp pinned
below 2?" duly retrieves three disconnected fragments of it. Restrict
header-splitting to actual Markdown, and set a minimum chunk size.

**Prose dominates the index.** Measured on this repo: 99 of 160 chunks (62%)
are documentation, and 71 of 160 (44%) come from a single directory of build
specifications that were committed alongside the code. Queries like "how do I
run the tests" returned five documentation chunks and zero code. This is not
inherently wrong — often the docs *are* the answer — but the rebuild should
know that prose and code compete in one undifferentiated vector space, and
should consider filtering or boosting by chunk type based on the question.

### Embed and index

One embedding call for the entire repo, then an upsert into a per-repo
collection. Point IDs are derived by hashing file path, symbol name and start
line, so re-indexing the same chunk overwrites rather than duplicates.

Measured cost is negligible: 160 chunks embedded and stored in 5.0 seconds;
744 chunks in 4.0 seconds, from a single unbatched call. There is no batching,
no retry and no progress reporting. It has not failed, but nothing has stressed
it — a 5,000-chunk monorepo in one request is an untested path.

**Trap: the index only ever grows.** Stable IDs prevent duplicates but nothing
ever deletes. Measured directly: index 160 chunks, delete a function from the
source, re-index the remaining 159 — the collection still holds 160 points, and
the deleted function is still retrievable and still presented as current code.
Over a few months of pulling a moving repo, the index accumulates ghosts of
every renamed and removed symbol. Either delete the collection and rebuild on
re-ingest, or tag points with an ingest generation and sweep the old one.

---

## 4. The core logic: two scanners, deliberately different

The idea that makes this project more than a generic RAG demo is that it
answers two *different kinds* of question with two *different kinds* of
machinery, and never confuses them.

"Where is X handled?" is a fuzzy question. It goes to semantic retrieval, which
is probabilistic, sometimes wrong, and impossible to unit-test meaningfully.

"What tech debt is in this repo?" is not a fuzzy question. It has an exact
answer: TODO and FIXME comments, and public functions and classes with no
docstring. That scan is implemented as a plain deterministic pass over the
source — regex plus AST, no model involved. Consequences that are all
deliberate and all worth preserving:

- It is reproducible. The same repo yields the same findings, so the agent can
  cite exact line numbers without hedging.
- It is testable with no API keys and no network, which is what makes CI
  meaningful (section 8).
- It is fast: 6 findings in 8 ms, 310 findings in 69 ms.
- Its output can be trusted enough to turn into GitHub issues automatically,
  which is the entire point of the project. You could not responsibly file
  issues from a model's guesses.

**Keep this split.** If a rebuild routes tech debt through the LLM because
"the LLM can just read the file", it loses reproducibility, testability, CI,
and the justification for letting it write to GitHub.

The scanner has known rough edges, all measured:

- A bare `# TODO` with no following text is not matched; `# TODO: x`,
  `#TODO x`, `# todo x` and trailing `x = 1  # TODO x` all are.
- TODOs inside docstrings and non-Python comment syntax (`// TODO`) are missed.
- Symbols starting with an underscore are exempt from the docstring rule, which
  is a reasonable "private code needs no docs" call, but it also exempts
  `__init__`.
- **There is no cap and no ranking.** The real full-stack app produced **310
  findings, all of them "missing docstring"**. The system prompt instructs the
  agent to offer to file GitHub issues for what it finds. Nothing prevents a
  user saying "yes, file them all". The rebuild needs a severity notion, a
  default cap, and consolidation into one issue.
- Its directory-skip list is a *different, smaller* set than the indexer's: the
  indexer ignores `node_modules`, `dist` and `build` and the debt scanner does
  not. Measured impact on all three repos today: zero findings from those
  directories. It is latent, not active — but a repo vendoring Python under
  `build/` would produce debt findings for code the agent cannot retrieve or
  cite. Use one shared ignore list.

Retrieval quality was measured with RAGAS over four hand-written questions with
known answers: **faithfulness 0.94, answer relevancy 0.86, context precision
0.85**. The weakest single score (0.58 answer relevancy) was on the most
prose-shaped question, consistent with the doc/code competition described
above. Four questions is a small set — treat these as a smoke signal, not a
benchmark, and grow the set in the rebuild.

---

## 5. The model layer

A standard ReAct loop: a model bound to tools, a node that executes tool calls,
and an edge back to the model until it stops asking for tools. Nothing exotic
is needed and nothing exotic should be added.

The system prompt carries four jobs, and each earns its place:

1. It injects the current repo's identity, because the tools take the repo name
   and local path as arguments and the model has no other way to know them.
2. It tells the model which tool suits which question shape.
3. It forbids inventing file paths or behaviour and requires citing a file path
   for every claim. This is the main defence against confident fabrication and
   should be at least as strong in a rebuild.
4. It requires confirming *what will be created and where* before any write.

Point 4 is the safety model, and it is worth being precise about what it is:
**the confirmation is a prompt instruction, not a hard pause in the state
machine.** The original design documents list "a hard graph-level interrupt
before MCP actions" as an explicit non-goal. In observed use the behaviour was
good — asked for tech debt, the agent listed findings and then asked which repo
to file against and whether to consolidate, rather than guessing. But it is a
soft guarantee enforced by a model, not a mechanism. If a rebuild is going to
be used against repositories that matter, promote this to a real interrupt.

### Model-layer traps, all reproduced

**Replies are not always strings.** A reply is a *list of content blocks*
whenever the model requests a tool — measured, both model versions, 100% of
tool-calling turns. And on longer conversations the final answer can also come
back as a list, mixing an internal reasoning block with the visible text: in a
three-turn agent run this was reproduced exactly on turn three, where the reply
was `['thinking', 'text']`. Rendering `.content` directly puts raw dictionaries
and a base64 reasoning signature on the user's screen. Extract text blocks
everywhere a reply is displayed. A controlled two-turn test did *not* reproduce
the thinking block, so treat this as "must handle", not "always happens".

**Newer models reject a `temperature` parameter.** Measured directly: the older
model accepts `temperature=1e-8`; the newer one returns HTTP 400,
"`temperature` is deprecated for this model". This matters because the RAG
evaluation library hardcodes a near-zero temperature for determinism and
injects it two different ways — as a call argument on one path, and by mutating
the model object on another. The result was not a crash but **every metric
silently becoming NaN**, which is far worse: an evaluation harness that reports
nothing while appearing to run. The fix was to strip the parameter from the
outgoing request, where both injection paths converge. A rebuild pinning an
older model will not hit this; a rebuild on a current model will, and should
check that its evaluation scores are actually numbers.

**MCP failures are near-undiagnosable.** Both servers run locally over stdio —
GitHub in a container, Notion via a Node package runner. When either fails, the
adapter raises `ExceptionGroup: unhandled errors in a TaskGroup (1
sub-exception)`, and inside the library an `UnboundLocalError` masks the real
cause. Measured with the container daemon stopped: failure in 0.2 s with that
message and nothing else. Isolating a real 401 during the original build
required connecting to each server separately in a scratch script. **The
rebuild should connect to each MCP server independently and report per-server
status,** and should log the underlying exception group's sub-exceptions rather
than its summary. This one change would have saved hours.

**The hosted Notion MCP endpoint cannot be used from a script.** The published
remote endpoint is OAuth-only and answers an integration token with 401. A
local process has no way to complete a browser redirect. The working
arrangement is to run the same official Notion server locally over stdio,
authenticated with the integration token. Notion permissions are also
per-page: a valid token sees nothing until a human explicitly shares a page
with the integration in the Notion UI, and there is no way to automate that
step. Budget for it in setup instructions.

**Passing an explicit environment to a child process replaces it wholesale**
rather than extending it, so `PATH` must be forwarded by hand or the Node-based
server cannot find its own runtime. Small, and it will cost an hour if unknown.

Measured cost of one question that uses one tool: two model calls totalling
**7,434 input and 1,050 output tokens**, in 10–14 seconds end to end. Retrieval
alone is 0.5–3.3 seconds, dominated by the embedding round trip.

---

## 6. The user-facing layer

Two front ends, one agent. This is the single most valuable structural
constraint in the project and the rebuild should hold it: the terminal REPL and
the browser page are thin shells that build the same graph, and neither
contains any reasoning of its own. Everything below is the cost of honouring
that constraint against a rerun-based UI framework.

The browser framework re-executes the entire page script on every interaction.
That produces four requirements that are all easy to get wrong and all invisible
until the second turn:

- **Conversation state must live in the framework's session store**, not in
  local variables. The whole message list is read back in, passed to the agent,
  and the agent's returned list replaces it.
- **The MCP connection must be cached across reruns.** Reconnecting to two
  stdio servers on every keystroke-triggered rerun is unusable. Cache it once
  per server process.
- **Only human messages and model messages that carry visible text belong in
  the transcript.** Tool-result messages hold raw JSON and tool-request messages
  hold no text at all. Rendering the raw history produced **ten chat bubbles for
  three exchanges**, several of them JSON dumps; filtering correctly produces
  **six**. This is the most visible failure mode in the whole project.
- The page script's own directory, not the project root, ends up on the import
  path, so root-level imports fail. Trivial once known, baffling for ten
  minutes.

The terminal front end is asynchronous because fetching MCP tools is
asynchronous; the browser front end calls the agent synchronously and confines
the one async operation to the cached connection step. Both work. Do not make
the browser page async to match — it fights the framework for no benefit.

Both front ends index on demand: point them at an unindexed repo and they
ingest it before the first question. Both degrade gracefully if MCP is
unavailable — search, tech debt and doc generation keep working, and only the
write actions disappear. Preserve that; it makes the project usable before
anyone has configured a single token.

---

## 7. Cost, safety, and operations

**Cost is dominated by chat, not by indexing.** Embedding a 300-file
application is ~173k tokens, once. A single chat turn is ~7.4k input tokens,
every turn, and grows with conversation length because the full history is
resent. Retrieval returns five chunks by default, and one measured chunk was
4,472 tokens on its own — there is no chunk size ceiling, so a single large
class can crowd out the rest of the context. Cap chunk size in the rebuild.

**Write actions are irreversible and the guard is soft.** Filing issues and
creating pages both succeed silently and permanently. Combined with an
uncapped debt scanner that produced 310 findings on a real repo, the blast
radius of one careless "yes" is large. At minimum: cap the number of issues,
consolidate by default, and echo the exact target repo before writing.

**Runtime dependencies beyond Python** are a container runtime (vector store,
GitHub MCP server) and Node (Notion MCP server). Neither is obvious from the
dependency file, and both are hard failures for MCP. State them.

**Credentials**: an LLM key and an embedding key are required; the GitHub and
Notion tokens are optional and only gate the write features. Keep the
environment file out of version control and keep the example file free of real
values — verified clean here. Two token-scope traps cost real time: a GitHub
token needs an explicit *workflow* permission to push a CI workflow file at all
(a plain contents-write token is rejected at push time with a message that
looks like a repository-not-found error), and reading Actions results needs its
own permission again.

**Continuous integration is only meaningful because the deterministic tests
need no credentials.** Verified in a clean environment with no config file and
no keys: a fresh install and the full suite pass. The CI job installs and runs
the tests, and nothing else — no model calls, no vector store. That is the
right line to draw. Evaluation makes real billed calls and belongs outside CI.

There is one stale artefact worth noting: the environment variable for the
Notion destination page is documented and present in configuration but **read by
nothing in the codebase**. In practice the destination page ID had to be typed
into the chat by hand. Either wire it into the system prompt or drop it.

---

## 8. How to know the rebuild works

1. **Deterministic tests pass with no credentials and no services running.**
   Unset every API key, stop the vector store, run the suite. Expected: all
   pass in about a second. Here: 9 tests, 0.85 s. If tests need keys, the split
   between deterministic and probabilistic logic has been lost.
2. **Chunking a known repo gives a stable count and shape.** `sampleproject`
   yields 12 chunks: 6 function, 1 class, 3 module, 2 doc.
3. **Decorators survive.** Chunk any decorated function; the decorator line must
   be inside the chunk. This is the check the current implementation fails
   100% of the time.
4. **A syntax error does not erase a file.** Put one unparseable file in a repo
   and confirm its text is still retrievable and that something was logged.
5. **Re-indexing after a deletion removes the ghost.** Index, delete a function
   from source, re-index, search for it. It must be gone. Currently it is not.
6. **The exact six-finding tech-debt result** from section 1, with those line
   numbers.
7. **The three-turn acceptance test** from section 1 — in the browser UI, not
   just the CLI. Count the chat bubbles: three exchanges must render six, not
   ten. No raw JSON, no `{'type': 'thinking'...}` on screen.
8. **MCP degradation is clean and diagnosable.** Stop the container runtime and
   start a session. It must start, must say which server failed and why, and
   the non-write features must all work.
9. **Evaluation returns numbers, not NaN.** Any metric coming back NaN means
   the judge model is silently erroring — investigate before believing any
   score. Reference figures: faithfulness 0.94, relevancy 0.86, precision 0.85
   on four questions.
10. **Two repos with the same short name stay separate.** Index `alice/utils`
    and `bob/utils`; confirm two collections and two cache directories.

---

## 9. Limitations to accept

**Python-only structural chunking.** Non-Python source is not indexed at all —
not chunked badly, simply absent. Measured coverage of bytes: 92% for this
Python-only repo, 37% for the sample project, **26% for the real full-stack
application**, where 111 TypeScript files were invisible. This was an explicit
scope decision, and re-deciding it means writing or adopting a parser per
language. Accept it if the rebuild targets Python. But do not accept the
*silence*: the agent will confidently discuss "the codebase" having never seen
the front end. Report coverage at ingest time and tell the user what was
skipped.

**One repo per session.** Also explicit in the original scope. Multi-repo means
cross-collection search and a much harder prompt. Leave it.

**Retrieval is plain vector search.** No reranking, no hybrid keyword search,
no query rewriting. Measured precision of 0.85 on an easy four-question set is
adequate, not good, and there is nowhere to look when a specific answer is
missed. Adding a reranker is the highest-value single upgrade, and it is not
cheap enough to be free.

**Git history is shallow (100 commits) and unused.** A function exists to read
recent commits and nothing calls it; the agent cannot answer "why did this
change". Wiring it in is easy, but deepening history for a large repo is not.

**The evaluation set is four questions.** Enough to catch a broken pipeline,
not enough to detect a regression in retrieval quality.

**No authentication on the browser UI.** Explicitly out of scope, correct for
local use, and disqualifying for anything shared.

---

## 10. The through-line

There is a clear one, and it is unusual: **almost nothing that went wrong in
this project was in the project's own logic. Every hard-won fix was at a
boundary with someone else's runtime.**

Look at what actually had to be discovered, none of which was predictable from
documentation. A dependency's unbounded version range let a breaking major
release in, and the import failed before any code ran. A vendor's hosted
protocol endpoint turned out to be OAuth-only and answered a valid token with
401, forcing a switch to running the same server locally. Handing a child
process an explicit environment silently replaced its `PATH`. An evaluation
library injected a parameter that a newer model has removed, and the result was
NaN rather than an error. A UI framework put the wrong directory on the import
path. A model returned structured content blocks where a string was expected.

The project's own core — walk the AST, split at definitions, embed, retrieve,
scan deterministically — worked essentially as first written and needed no
correction at all. The defects that remain in it (decorators, franken-chunks,
`#` in text files, ghost points) are all in code that was never revisited
*because it never visibly failed*. That is the second half of the same theme:
integration problems announce themselves loudly and get fixed; quality problems
inside your own logic stay quiet and do not.

Two practical instructions follow for the rebuild. First, put the integration
seams under test early and make their failures legible — connect to each
external service independently, assert on what came back, and never let a
third-party summary exception be the only thing you see. Second, spend the time
you save on the parts that will never page you: measure what your chunker
actually produces, look at it, and check that the thing you retrieved contains
the thing you claimed.

One note on archaeology, for whoever reads the old repository. Its commit
history is seven clean feature commits with no fixes, reverts or refactors —
every fix was folded into the commit for the phase it belonged to. The
reasoning is therefore *not* recoverable from commit messages. It survives in
two places only: code comments, and the difference between the specification
documents committed under the prompts directory and the code that actually
shipped. Diffing those two produced every integration trap in this brief. If
the rebuild adopts a similar phase-and-squash workflow, write the reason into
the code, because the history will not hold it.
