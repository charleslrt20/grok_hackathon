# Bridge Report Triage Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn a MassDOT district's pile of inspection reports (text PDFs, real town PDFs, scans) into a ranked, cited list of draft work orders that the District Bridge Engineer approves, edits or rejects in a Streamlit app.

**Architecture:** Five stages from the doc: **Read** (Grok extracts findings with quote + page; code verifies the quote), **Check** (six deterministic cross-checks, each citing two sources), **Plan** (crew, earliest start, hours, cost from real bid prices), **Explain** (one Grok sentence per item), **Sign off** (Streamlit queue, approve/edit/reject, audit log, CSV export). Grok does language and images only; all rules, dates and money are plain Python. Source data (CSVs, PDFs) is read from the local `data/bridges/` files. Shared state (Grok extractions, explanations, run results, sign-off decisions, audit events) goes through one `Store` interface: Supabase Postgres when configured, local JSON under `data/cache/` otherwise. The team and the demo laptop then see the same queue and approvals, Grok runs once per report, and the app keeps working if Supabase is unreachable.

**Tech Stack:** Python 3.11+ (venv is 3.13), `openai` SDK against `https://api.x.ai/v1`, `pydantic` v2 models, `pymupdf`, `pandas`, Streamlit, `supabase` (Python client), pytest.

**Spec:** Claude Doc "Bridge Report Triage Agent: Solution Description", https://claude.ai/artifact/SQQc7V4w1PBAR1yGvDgDQr (read at rev 24). Project rules: `CLAUDE.md`. Data notes: `data/bridges/README.md`, `data/bridges/DATA_DICTIONARY.md`.

## Context

Bridges track, one-day hackathon, hacking stops **3:00 PM ET Dec 5, 2026**, then a 3-minute demo. Four people build in parallel. The doc fixes the user (District Bridge Engineer, D6 Boston / D1 Western MA), the five steps, the six checks and the draft work order fields. This plan turns that into files, interfaces and tests that can be built in parallel. Judges weigh owner impact 30%, works on the real data 25%, creativity 25%, adoptable in government 20%.

Decisions already made (memory, 2026-12-05): no trained ML model (Markov forecast is a stretch at most); the map is a late, off-critical-path view.

## Global Constraints

- Grok client: `OpenAI(api_key=os.environ["XAI_API_KEY"], base_url="https://api.x.ai/v1")`; model from `GROK_MODEL` (default `grok-4.6`), vision model from `GROK_VISION_MODEL` (default = `GROK_MODEL`).
- Tests never call the real Grok API: every Grok-using function takes a `client` argument; tests pass `tests/fakes.py::FakeGrok`.
- Any file path that comes from the model, the cache or the UI goes through `triage.paths.safe_path()`, which refuses anything outside `data/`.
- `data/` and `.env` are gitignored; never commit datasets, cache or keys. The local store writes to `data/cache/`.
- Supabase holds shared state only: tables `extractions`, `explanations`, `runs`, `decisions`, `audit_events`. Source data stays in local files; do not load the CSVs or PDFs into Supabase.
- All reads and writes of shared state go through `triage.store.get_store()`; no module imports `supabase` except `triage/store.py`.
- Supabase keys: `SUPABASE_URL` and `SUPABASE_SECRET_KEY` (the project's secret key, `sb_secret_...`) in `.env`, placeholders in `.env.example`. The key is used only server-side by Streamlit and the CLI; it never goes into page HTML, logs or the audit log. RLS is enabled on every table with no `anon`/`authenticated` policies.
- `decisions` and `audit_events` are append-only: a trigger rejects UPDATE and DELETE. The latest decision per `item_id` wins.
- Tests never call Supabase: they use `LocalStore(tmp_path)`. The optional `SupabaseStore` contract test runs only when `SUPABASE_TEST=1`.
- New package → `requirements.txt` in the same commit (`pydantic>=2.7` in Task 0; `supabase==<version pip installs>`, pinned exactly, in Task S1).
- Every value shown in the UI carries its label: `PUBLIC`, `DERIVED` or `SIMULATED`. Any screen showing simulated findings shows the banner: **"SIMULATED findings: synthetic hackathon data, not real bridge conditions."**
- "Today" is a constant `AS_OF = date(2026, 12, 5)` in `triage/config.py`, not `date.today()`, so dates in the demo are stable.
- Severity scale `Minor < Moderate < Severe < Critical` (rank 1-4); urgency scale `Schedule < Prioritize < ASAP < Immediate` (rank 1-4). Urgency may be `None` for real reports that do not state one.
- NBI ratings are strings `"0"`..`"9"` or `"N"`; parse with `triage.data.rating_int(s) -> int | None` (`"N"`, `""`, NaN → `None`). Poor = rating ≤ 4.
- Git: branch `<name>/<feature>`, commit locally, PR into `main`. Never push to `main`. Do not push unless the user says so.
- Tests that need the real files are marked `@needs_data` (skip if `data/bridges/` is missing), defined in `tests/conftest.py`.

## Review Focus

1. **Real reports with no urgency and different wording** (Ashfield/Pittsfield/Plymouth PDFs): `urgency=None` must flow through checks, crew choice and ranking without a crash; it ranks below every stated urgency. Test in C3 (`test_rank_none_urgency_last`).
2. **Bridges with no crew**: town-owned bridges and District 04 (10 bridges) get a draft with `crew=None`, `notify_town=True` or "no district crew in data", never an exception. Test in C1 (`test_town_bridge_has_no_crew`, `test_district_04_no_crew`).
3. **Grok failure** (bad JSON, timeout, 429): `chat_json` retries once, then raises `GrokError`; extraction of a SIMULATED text report falls back to the deterministic parser, others are marked `extraction_status="failed"` and shown in the UI, never crash the run. Test in A3 (`test_extract_falls_back_on_grok_error`).
4. **Hallucinated quote**: a quote not found on its page becomes `verified=False` plus a "quote not verified" flag; the item stays in the queue. Test in A3 (`test_unverified_quote_flagged`).
5. **Supabase unreachable or keys missing** (venue wifi, wrong key, paused project): `get_store()` pings once; on failure it returns `LocalStore` and the UI shows an "Offline: local store" badge. No page or CLI command crashes, and writes made offline are kept locally (not synced). Test in S1 (`test_get_store_falls_back_when_unreachable`).

---

## File Structure

```
triage/
  __init__.py
  config.py        AS_OF, CACHE_DIR, PROMPT_VERSION, severity/urgency ranks
  paths.py         DATA_DIR, BRIDGES_DIR, safe_path()
  models.py        pydantic contract shared by all workstreams (Task 0)
  grok.py          get_client(), chat_json(), GrokError
  data.py          CSV loaders, rating_int(), structure-number helpers
  extract/
    pages.py       page texts and page PNGs from a PDF
    simparse.py    deterministic parser for the SIMULATED report format
    grok_extract.py  Grok text + vision extraction → Report
    verify.py      quote verification against page text
  checks.py        the six checks → list[Flag]
  planning.py      work type, crew, earliest start, hours
  costs.py         pay-item mapping and cost range
  explain.py       one-sentence explanation (Grok, template fallback)
  ranking.py       priority sort + reasons
  pipeline.py      extract_all(), run() → RunResult
  store.py         Store protocol, LocalStore (JSON), SupabaseStore, get_store()
  audit.py         log_event() → store.log_event()
  export.py        approved drafts → work-order CSV
  viewer.py        render a PDF page with the quote highlighted
  cli.py           python -m triage.cli extract|run|eval
app.py             Streamlit UI
supabase/
  schema.sql       tables, RLS, append-only triggers (run once in the SQL editor)
tests/
  conftest.py fakes.py test_*.py (one per module)
```

Task 0 comes first; after it, workstreams A-D only touch their own modules and meet through the Task 0 models, the `Store` interface and `pipeline.run`. Task S1 (Supabase) runs alongside A-D: everyone codes against `LocalStore` until it lands.

---

### Task 0: Shared contract, Grok wrapper, data loaders

**Files:**
- Create: `triage/__init__.py`, `triage/config.py`, `triage/paths.py`, `triage/models.py`, `triage/grok.py`, `triage/data.py`, `triage/store.py` (protocol + `LocalStore` only), `triage/audit.py`
- Create: `tests/conftest.py`, `tests/fakes.py`, `tests/test_paths.py`, `tests/test_data.py`, `tests/test_grok.py`, `tests/test_store.py`
- Modify: `requirements.txt` (add `pydantic>=2.7`), `.gitignore` (nothing needed: `data/*` already covers `data/cache/`)
- Copy this plan to `docs/plans/2026-12-05-bridge-triage-agent.md`

**Interfaces (Produces, used by every task):**

```python
# triage/models.py  (pydantic BaseModel, all JSON-serializable)
Label = Literal["PUBLIC", "DERIVED", "SIMULATED"]
Severity = Literal["Minor", "Moderate", "Severe", "Critical"]
Urgency = Literal["Immediate", "ASAP", "Prioritize", "Schedule"]

class Citation(BaseModel):
    file: str               # path relative to data/, e.g. "bridges/docs/SIMULATED_inspection_reports/B-16-117_..."
    label: Label
    page: int | None = None # 1-based, for PDFs
    row: str | None = None  # for CSVs, e.g. "WORK_ORDER_ID=WO-B-002041" or "NBI_YEAR=2023"
    quote: str = ""
    verified: bool | None = None  # None = not checkable (CSV rows)

class Finding(BaseModel):
    finding_id: str         # f"{report_id}#{n}", n from 1
    report_id: str
    component: str          # "DECK" | "SUPER" | "SUB" | "CULVERT" | "CHANNEL" | "OTHER"
    element: str            # e.g. "Piers"
    description: str
    quantity: float | None = None
    unit: str | None = None # "SF" | "LF" | "EA" | "CY" | ...
    severity: Severity | None = None
    urgency: Urgency | None = None
    citation: Citation

class Report(BaseModel):
    report_id: str          # PDF file stem
    file: str               # relative to data/
    label: Label
    kind: str               # from filename: "routine" | "special" | ... ; "public" for PUBLIC files
    source: Literal["text", "ocr", "simparse"]
    br_dept_no: str | None  # "B-16-117"
    bin: str | None         # "3HF"
    structure_number_printed: str | None  # "B161173HFDOT634"
    town: str | None
    inspection_date: date | None
    structure_type: str | None
    ratings: dict[str, int | None]  # keys "58","59","60","61","62"
    recommended_freq_months: int | None
    findings: list[Finding]
    header_citation: Citation
    extraction_status: Literal["ok", "fallback", "failed"] = "ok"

class Flag(BaseModel):
    check: Literal["identity", "inventory", "prior", "self", "rules", "work_orders",
                   "quote", "capacity", "winter", "cold_weather"]
    level: Literal["conflict", "warning", "info"]
    message: str            # plain English, one sentence
    report_id: str
    finding_id: str | None = None
    sources: list[Citation] # conflicts cite both sides

class CostBasis(BaseModel):
    pay_item: str; description: str; unit: str
    unit_low: float; unit_high: float; quantity_converted: float
    assumption: str         # e.g. "45 SF at 3 in average depth = 0.42 CY"
    citation: Citation      # DERIVED_unit_costs.csv row

class DraftWorkOrder(BaseModel):
    item_id: str            # = finding_id
    finding: Finding
    structure_number: str | None; bdept: str | None; town: str | None
    owner: Literal["MassDOT", "Town", "Other"]
    district: str | None    # "01" | "04" | "06"
    work_type: str
    category: Literal["Emergency", "Repair", "Preventive", "Routine"]
    needs_contractor: bool
    crew: str | None
    earliest_start: date | None
    est_hours: tuple[float, float] | None  # p25, p75 of past closed jobs
    hours_citation: Citation | None
    cost_low: float | None; cost_high: float | None
    cost_basis: CostBasis | None
    flags: list[Flag]
    covered_by: list[str] = []   # existing WORK_ORDER_IDs
    notify_town: bool = False
    explanation: str = ""
    rank_reasons: list[str] = []

class Decision(BaseModel):
    item_id: str; action: Literal["approve", "edit", "reject"]
    engineer: str; reason: str = ""; edits: dict[str, str] = {}
    at: datetime

class RunResult(BaseModel):
    as_of: date; reports: list[Report]; flags: list[Flag]; drafts: list[DraftWorkOrder]
```

```python
# triage/paths.py
REPO_DIR: Path; DATA_DIR = REPO_DIR / "data"; BRIDGES_DIR = DATA_DIR / "bridges"
def safe_path(rel_or_abs: str | Path) -> Path   # resolves; ValueError if not inside DATA_DIR
def rel_to_data(p: Path) -> str                 # "bridges/docs/..."

# triage/grok.py
class GrokError(Exception)
def get_client() -> OpenAI                       # loads .env
def chat_json(client, messages: list[dict], schema: type[BaseModel], model: str | None = None) -> BaseModel
    # response_format={"type": "json_schema", "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()}}
    # validate with schema.model_validate_json; on ValidationError/APIError retry once (append the error text); then raise GrokError
    # calls audit.log_event("model_call", model=..., file=..., pages=..., prompt_version=..., response_sha256=..., usage=...)

# triage/store.py
class Store(Protocol):
    name: str                                    # "supabase" | "local"
    def get_extraction(self, report_id: str, file_sha256: str, prompt_version: str) -> Report | None
    def put_extraction(self, report: Report, file_sha256: str, prompt_version: str) -> None   # upsert on report_id
    def get_explanation(self, item_id: str, prompt_version: str) -> str | None
    def put_explanation(self, item_id: str, prompt_version: str, text: str) -> None
    def save_run(self, result: RunResult) -> int                  # returns run_id
    def latest_run(self) -> tuple[int, RunResult] | None
    def add_decision(self, run_id: int, d: Decision) -> None      # append-only
    def decisions(self, run_id: int) -> dict[str, Decision]       # latest per item_id
    def log_event(self, kind: str, payload: dict) -> None         # append-only
    def events(self, kind: str | None = None, limit: int = 500) -> list[dict]   # newest first
class LocalStore:   # JSON files under root (default data/cache/): extract/<report_id>.json, explain/<item_id>.json,
    def __init__(self, root: Path = CACHE_DIR)   # runs/<run_id>.json, decisions.jsonl, audit.jsonl
def get_store() -> Store   # Task 0: always LocalStore(); Task S1 adds the Supabase branch. Cached per process.

# triage/audit.py
EventKind = Literal["model_call", "check_fired", "decision", "export"]
def log_event(kind: EventKind, **fields) -> None     # get_store().log_event(kind, fields); never raises (prints a warning on failure)

# triage/data.py   (all cached with functools.lru_cache; read dtype=str for NBI files)
def rating_int(s) -> int | None
def bdept_bin_to_prefix(bdept: str, bin_: str) -> str   # ("B-16-117","3HF") -> "B161173HF"
def load_bridges() -> pd.DataFrame          # DERIVED_bridges.csv
def bridge_by_prefix(prefix9: str) -> pd.Series | None
def load_history() -> pd.DataFrame          # DERIVED_rating_history.csv
def nbi_ratings(structure_number: str, year: int) -> tuple[dict[str, int | None], int] | None
    # ratings for NBI_YEAR == year, else nearest earlier year, else nearest later; returns (ratings, year_used)
def load_work_orders() -> pd.DataFrame; def load_crews() -> pd.DataFrame; def load_unit_costs() -> pd.DataFrame
def owner_kind(owner_code: str) -> Literal["MassDOT", "Town", "Other"]
```

Owner codes in the data (NBI Item 22): `01` State Highway Agency (133) → MassDOT; `03` Town (33) and `04` City/Municipal (14) → Town (47, matches the doc); `21` other state agencies (18), `26` private (1), `31` state toll authority (1) → Other.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_paths.py
def test_safe_path_rejects_escape():
    with pytest.raises(ValueError): safe_path("../.env")
def test_safe_path_accepts_bridge_file():
    assert safe_path("bridges/README.md").is_relative_to(DATA_DIR)

# tests/test_data.py
def test_rating_int(): assert [rating_int(x) for x in ["6", "N", "", None]] == [6, None, None, None]
def test_prefix(): assert bdept_bin_to_prefix("B-16-117", "3HF") == "B161173HF"
@needs_data
def test_bridge_lookup(): assert bridge_by_prefix("B161173HF")["STRUCTURE_NUMBER_008"] == "B161173HFDOT634"
@needs_data
def test_owner_counts():
    kinds = load_bridges()["OWNER_022"].map(owner_kind).value_counts()
    assert kinds["MassDOT"] == 133 and kinds["Town"] == 47
@needs_data
def test_nbi_ratings_b16117(): r, y = nbi_ratings("B161173HFDOT634", 2025); assert r["60"] == 6 and y == 2025

# tests/test_grok.py  (FakeGrok returns queued strings, records calls)
def test_chat_json_retries_then_parses(): fake = FakeGrok(["not json", '{"x": 1}']); assert chat_json(fake, [...], X).x == 1; assert len(fake.calls) == 2
def test_chat_json_raises_after_two_failures(): with pytest.raises(GrokError): chat_json(FakeGrok(["bad", "bad"]), [...], X)

# tests/test_store.py  — store_contract(store) is a plain function reused by S1's Supabase test
def store_contract(s: Store):
    # extraction round-trips; a different sha or prompt_version misses
    s.put_extraction(REPORT, "sha1", "v1"); assert s.get_extraction(REPORT.report_id, "sha1", "v1") == REPORT
    assert s.get_extraction(REPORT.report_id, "sha2", "v1") is None
    run_id = s.save_run(RUN); assert s.latest_run() == (run_id, RUN)
    s.add_decision(run_id, approve("X#1")); s.add_decision(run_id, reject("X#1", reason="dup"))
    assert s.decisions(run_id)["X#1"].action == "reject"      # latest wins
    s.log_event("decision", {"item_id": "X#1"}); assert s.events("decision")[0]["payload"]["item_id"] == "X#1"
def test_local_store_contract(tmp_path): store_contract(LocalStore(tmp_path))
```
`REPORT`, `RUN`, `approve()`, `reject()` are small fixtures in `tests/fixtures.py`.

`tests/fakes.py::FakeGrok(responses: list[str | Exception])` exposes `.chat.completions.create(**kw)` returning an object with `.choices[0].message.content`, and `.calls: list[dict]`.

- [ ] **Step 2:** `pytest -q` → FAIL (modules missing).
- [ ] **Step 3:** Implement the modules above (signatures as given).
- [ ] **Step 4:** `pytest -q` → all PASS.
- [ ] **Step 5:** Commit on a `<name>/contract` branch and open a PR into `main`; later workstreams branch from it once merged.

---

### Task S1: Supabase project, schema and `SupabaseStore`

Runs in parallel with workstreams A-D; until it merges, `get_store()` returns `LocalStore` and nothing else changes.

**Files:**
- Create: `supabase/schema.sql`, `tests/test_store_supabase.py`
- Modify: `triage/store.py` (add `SupabaseStore`, Supabase branch of `get_store`), `requirements.txt` (`supabase==<installed version>`), `.env.example` (add `SUPABASE_URL=` and `SUPABASE_SECRET_KEY=` with a comment "server-side only, never in the browser"), `tests/test_store.py`

**Interfaces — Produces:**
- `SupabaseStore(url: str, key: str)` implementing `Store` with `supabase.create_client(url, key)`; models stored with `model_dump(mode="json")` in `jsonb` columns, read back with `model_validate`.
- `get_store()`: if `TRIAGE_STORE == "local"` or `SUPABASE_URL`/`SUPABASE_SECRET_KEY` unset → `LocalStore()`. Otherwise build `SupabaseStore` and ping (`select id from runs limit 1`, 5 s timeout); on any exception print a warning and return `LocalStore()`. `store.name` tells the UI which one is live.

**Schema (`supabase/schema.sql`):**

| Table | Columns | Notes |
|---|---|---|
| `extractions` | `report_id text primary key`, `file_sha256 text not null`, `prompt_version text not null`, `report jsonb not null`, `created_at timestamptz default now()` | upsert on `report_id` |
| `explanations` | `item_id text`, `prompt_version text`, `text text not null`, primary key (`item_id`, `prompt_version`) | |
| `runs` | `id bigint generated always as identity primary key`, `as_of date not null`, `result jsonb not null`, `created_at timestamptz default now()` | `latest_run` = highest `id` |
| `decisions` | `id bigint identity pk`, `run_id bigint references runs(id)`, `item_id text not null`, `action text check (action in ('approve','edit','reject'))`, `engineer text not null`, `reason text not null default ''`, `edits jsonb not null default '{}'`, `at timestamptz not null default now()`, check `action <> 'reject' or reason <> ''` | append-only |
| `audit_events` | `id bigint identity pk`, `at timestamptz default now()`, `kind text check (kind in ('model_call','check_fired','decision','export'))`, `payload jsonb not null` | append-only; index on (`kind`, `id desc`) |

Plus, in the same file: `alter table ... enable row level security` on all five (no policies, so `anon` and `authenticated` see nothing; the secret key bypasses RLS); a `forbid_change()` trigger function (`security invoker`, raises an exception) attached `before update or delete` on `decisions` and `audit_events`; explicit `grant select, insert, update on ... to service_role` for the three cache tables and `grant select, insert` on the two append-only tables, in case the project does not expose new tables to the Data API by default.

- [ ] **Step 1: Create the project (manual, one person).** On supabase.com create a project in a US East region (closest to MassDOT). Copy the Project URL and a secret key from Settings → API Keys into everyone's `.env`. Share them through the team's private channel, never git.
- [ ] **Step 2: Write the failing tests.** In `tests/test_store.py`: `test_get_store_local_when_unset` (monkeypatch env empty → `get_store().name == "local"`); `test_get_store_falls_back_when_unreachable` (env set to `http://127.0.0.1:9`, fake key → `name == "local"`, no exception). In `tests/test_store_supabase.py`, skipped unless `SUPABASE_TEST=1`: `store_contract(SupabaseStore(url, key))` using a unique `report_id` and `item_id` per run, and `test_audit_is_append_only` (updating an `audit_events` row raises).
- [ ] **Step 3:** `pytest -q` → the two new local tests FAIL.
- [ ] **Step 4:** Paste `supabase/schema.sql` into the SQL editor and run it. Then run the Security Advisor in the dashboard (or `get_advisors` if the Supabase MCP is connected) and fix anything it reports about these tables.
- [ ] **Step 5:** `pip install supabase`, pin the installed version in `requirements.txt`, implement `SupabaseStore` and `get_store`. Check the current `supabase-py` docs for `create_client` and `table().upsert/select/insert` before writing, since the client changes between versions.
- [ ] **Step 6:** `pytest -q` → PASS; `SUPABASE_TEST=1 pytest tests/test_store_supabase.py -q` → PASS against the real project.
- [ ] **Step 7:** Commit (`supabase/schema.sql`, store, tests, requirements, `.env.example`; never `.env`).

---

## Workstream A: Read

### Task A1: Page text and page images

**Files:** Create `triage/extract/pages.py`, `tests/test_pages.py`

**Interfaces — Produces:**
- `page_texts(path: Path) -> list[str]` (index 0 = page 1; uses `pymupdf`, not `fitz`)
- `page_png(path: Path, page: int, zoom: float = 2.0) -> bytes`
- `is_scanned(path: Path) -> bool` (total text < 50 chars)

- [ ] Tests (`@needs_data`): B-16-117 special has 4 pages and page 1 contains `"Not consistent with routine report"`; every file in `SIMULATED_scanned/` is `is_scanned`; `page_png` returns bytes starting with `b"\x89PNG"`.
- [ ] Implement, run, commit.

### Task A2: Deterministic parser for the SIMULATED format

Fallback when Grok fails, and ground truth for grading Grok's extraction (Task A5). The simulated format is regular: header block, `CONDITION RATINGS (NBI 0-9)` rows `58..62`, `DEFICIENCY SUMMARY` rows of `# / COMPONENT / ELEMENT / DESCRIPTION / QTY / SEVERITY / URGENCY`, `RECOMMENDATIONS` with `"current frequency of N months"`.

**Files:** Create `triage/extract/simparse.py`, `tests/test_simparse.py`

**Interfaces — Produces:** `parse_simulated(path: Path) -> Report` (`source="simparse"`, `label` from folder prefix, `kind` from filename `<BDEPT>_<BIN>_<Town>_<kind>_<YYYY-MM-DD>.pdf`). Quotes are the description text; citations point at page 1 (the deficiency table) with `verified=True`.

- [ ] Tests (`@needs_data`) on `B-16-117_3HF_Boston_special_2023-12-03.pdf`: `br_dept_no == "B-16-117"`, `bin == "3HF"`, `structure_number_printed == "B161173HFDOT634"`, `inspection_date == date(2023,12,3)`, `ratings == {"58":5,"59":5,"60":4,"61":None,"62":None}`, `recommended_freq_months == 24`, one finding with `component=="SUB"`, `element=="Piers"`, `quantity==45`, `unit=="SF"`, `severity=="Severe"`, `urgency=="ASAP"`. On the routine 2023-10-15 report: 5 findings, `ratings["60"] == 6`.
- [ ] Test: parsing all 61 simulated reports + 29 prior yields no exception and ≥ 290 findings in the current 61 (doc says about 300).
- [ ] Implement (regex over whitespace-joined page-1 text; descriptions may wrap lines), run, commit.

### Task A3: Grok extraction from text, with quote verification

**Files:** Create `triage/extract/grok_extract.py`, `triage/extract/verify.py`, `tests/test_verify.py`, `tests/test_grok_extract.py`

**Interfaces:**
- Consumes: `chat_json`, `page_texts`, `parse_simulated`, models.
- Produces:
  - `normalize(s: str) -> str` (lowercase, collapse whitespace, drop `-`/`•`, straighten quotes)
  - `verify_quote(quote: str, pages: list[str], page: int) -> tuple[bool, int]` — True if `normalize(quote)[:80]` is a substring of the cited page; else searches all pages and returns the page where found; else `(False, page)`.
  - `extract_report(client, path: Path, pages: list[str] | None = None, source="text") -> Report`

Prompt: system message states the role (extract deficiencies from a bridge inspection report for a MassDOT engineer), the allowed severity/urgency values, "copy the quote verbatim from the page, ≤ 200 characters", "return null when a field is not stated, never guess". Send pages in chunks of ≤ 6 pages, each prefixed `=== PAGE n ===`. A Grok response schema `ExtractionOut` (header fields + list of findings with `page` and `quote`) lives in `grok_extract.py`; merge chunks, number findings 1..n.

After extraction: run `verify_quote` on every finding; set `citation.verified`; add nothing else here (the "quote" Flag is produced in B2 from `verified is False`).

Fallback: on `GrokError`, if the file is under `SIMULATED_inspection_reports*`, return `parse_simulated(path)` with `extraction_status="fallback"`; otherwise return a `Report` with no findings and `extraction_status="failed"`.

- [ ] Tests: `test_verify_quote_across_line_breaks` (quote `"bearing seat cracked. Not consistent"` found in page text containing `"bearing seat\ncracked. Not consistent"`); `test_verify_quote_wrong_page_corrected` → `(True, 2)`; `test_unverified_quote_flagged` (FakeGrok returns a finding with a quote absent from the page → `citation.verified is False`); `test_extract_falls_back_on_grok_error` (FakeGrok raises twice on a SIMULATED path → `extraction_status == "fallback"` and findings equal `parse_simulated`).
- [ ] Implement, run, commit.

### Task A4: Scanned reports through Grok vision

Two-stage so the quote check still works: Grok vision transcribes each page image to text (stored, labeled OCR), then `extract_report(..., pages=transcripts, source="ocr")` runs on the transcription.

**Files:** Modify `triage/extract/grok_extract.py`; Test `tests/test_grok_extract.py`

**Interfaces — Produces:** `transcribe_scanned(client, path: Path) -> list[str]` (one call per page; message content `[{"type":"text","text":...},{"type":"image_url","image_url":{"url":"data:image/png;base64,..."}}]`; model `GROK_VISION_MODEL`).

Every scanned file has a text twin in `SIMULATED_inspection_reports/` (same name without `_SCANNED`). That twin is the accuracy check in A5, and a demo talking point.

- [ ] Test: FakeGrok returns page transcripts then an extraction; assert `source == "ocr"` and the request for page 1 contained an `image_url` part.
- [ ] Implement, run, commit.

### Task A5: Extraction cache, CLI and accuracy eval

**Files:** Create `triage/pipeline.py` (extraction half), `triage/cli.py`; Test `tests/test_pipeline.py`

**Interfaces — Produces:**
- `report_files() -> list[Path]`: all PDFs in `SIMULATED_inspection_reports`, `SIMULATED_inspection_reports_prior`, `SIMULATED_scanned`, `PUBLIC_inspection_reports` (not bid tabs or town assessments).
- `extract_all(client, files: list[Path], refresh: bool = False, store: Store | None = None) -> list[Report]`: before calling Grok, `store.get_extraction(report_id, sha256(file), PROMPT_VERSION)`; after, `store.put_extraction(...)` (`store` defaults to `get_store()`). With Supabase live, the first teammate to run it fills the cache for everyone. Uses `transcribe_scanned` when `is_scanned`; up to 4 files in parallel (`ThreadPoolExecutor`).
- CLI: `python -m triage.cli extract [--refresh] [--file PATH]`; `python -m triage.cli eval` prints, per simulated report, Grok vs `parse_simulated` findings matched on (component, element, severity, urgency), and for each scan its findings vs its text twin. Print totals, e.g. `findings matched 297/303`.

- [ ] Test: with `LocalStore(tmp_path)`, a second `extract_all` call on the same file makes zero FakeGrok calls; with `refresh=True` it calls again.
- [ ] Run the real extraction once (`python -m triage.cli extract`), then `eval`; paste the totals into the PR description. Commit.

---

## Workstream B: Check

All checks are pure functions over models and DataFrames. Each returns `list[Flag]`; every `conflict` cites both sides. Module `triage/checks.py`, tests `tests/test_checks.py`. Before A2 lands, test with hand-built `Report` fixtures in `tests/fixtures.py`.

**Interfaces — Produces (all in `triage/checks.py`):**
```python
def check_identity(r: Report) -> list[Flag]
def check_inventory(r: Report) -> list[Flag]
def check_self(r: Report) -> list[Flag]
def check_rules(r: Report) -> list[Flag]
def check_quotes(r: Report) -> list[Flag]
def find_previous(r: Report, all_reports: list[Report]) -> Report | None
def check_prior(r: Report, prev: Report | None) -> list[Flag]
def check_work_orders(f: Finding, structure_number: str, work_type: str) -> tuple[list[Flag], list[str]]  # flags, covered_by ids
def run_report_checks(r: Report, all_reports: list[Report]) -> list[Flag]   # everything except work orders
```

### Task B1: Identity and report vs inventory

- `check_identity`: no NBI bridge for `bdept_bin_to_prefix(br_dept_no, bin)` → conflict "Bridge number not in inventory". Printed structure number ≠ NBI `STRUCTURE_NUMBER_008` → conflict. Report town ≠ NBI `TOWN` (case-insensitive) → warning. Filename BDEPT/BIN ≠ header → warning.
- `check_inventory`: `nbi_ratings(sn, inspection_date.year)` (cite `DERIVED_rating_history.csv`, `row=f"NBI_YEAR={year_used}"`). For items 58, 59, 60, 62: conflict if `abs(diff) >= 2` or exactly one side is ≤ 4. Message names the component, both ratings and both sources.

- [ ] Tests: B-16-117 special → one inventory conflict on `"60"` (report 4 vs NBI 6) with 2 sources; B-16-117 routine → no inventory flag; fixture with BIN `"XXX"` → identity conflict; `"N"` ratings on either side → no flag, no crash.
- [ ] Implement, run, commit.

### Task B2: Report vs itself, vs rules, quote check

- `check_self`: `abs(sev_rank - urg_rank) >= 2` → warning "Minor severity but Immediate urgency" style message (catches Minor+Immediate, Critical+Schedule). A component rated ≤ 4 with no finding above Minor on that component → warning. Structure type contradiction is a stretch (skip unless time).
- `check_rules`: any of 58/59/60/62 ≤ 4 and `recommended_freq_months >= 24` → conflict citing the report's recommendation page and `rules/PUBLIC_massdot_inspection_handbook/fhwa_nbi_coding_guide_1995.pdf` page 73, quote: "For posted, understrength bridges, this interval should be substantially less than the 24-month standard." Add `info` context: count of Poor bridges in `DERIVED_bridges.csv` with `INSPECT_FREQ_MONTHS_091 <= 12`.
- `check_quotes`: each finding with `citation.verified is False` → warning "Quote not found on the cited page".

- [ ] Tests: fixture finding Minor+Immediate → 1 self warning; Moderate+Prioritize → none; B-16-117 special → 1 rules conflict citing page 73; unverified quote → 1 quote warning.
- [ ] Implement, run, commit.

### Task B3: Report vs previous report

- `find_previous`: same `br_dept_no` and `bin`, `inspection_date` strictly earlier, latest one; search across current and prior folders (so the B-16-117 routine counts as the special's previous).
- `check_prior`: rating drop of ≥ 1 on 58-62 → info; drop of ≥ 2 within 180 days → conflict citing both reports. Pair findings by `(component, element.lower())`: severity rank up → warning "worse since <date>"; unmatched current → info "new since <date>"; unmatched previous with no Closed work order on that structure between the two dates → warning "disappeared without a repair on record" (cite the previous report and `SIMULATED_work_orders.csv`).

- [ ] Tests: `test_b16117_special_vs_routine` → conflict on item 60 (6 → 4 in 49 days), both reports cited; a prior/current pair from `SIMULATED_inspection_reports_prior` (e.g. B-16-645) produces at least one of new/worse/disappeared; `find_previous` returns None for a bridge with one report.
- [ ] Implement, run, commit.

### Task B4: Finding vs work orders

`check_work_orders(f, sn, work_type)`: work orders on `sn` with `STATUS in {"Open", "Scheduled", "Deferred - winter"}` and the same `WORK_TYPE` → info "Already covered by WO-…", return their ids. If one is `Deferred - winter` and urgency is ASAP/Immediate → warning "Urgent finding sits on a winter-deferred work order". Cite `row=f"WORK_ORDER_ID={id}"`.

- [ ] Tests (`@needs_data`): pick a structure with an Open `Reseal deck joint` order from the CSV in the test setup; a joint finding on it → covered_by contains that id; same with ASAP urgency and a Deferred order → warning.
- [ ] Implement, run, commit.

---

## Workstream C: Plan

### Task C1: Work type, crew and earliest start

**Files:** Create `triage/planning.py`, `tests/test_planning.py`

**Interfaces — Produces:**
```python
WORK_TYPES: list[tuple[str, list[str], bool]]   # (work type, keywords, needs_contractor), first match wins
def work_type_for(f: Finding) -> tuple[str, bool]
def pick_crew(district: str | None, needs_contractor: bool) -> str | None
def earliest_start(crew: str | None, work_type: str, as_of: date = AS_OF) -> tuple[date | None, list[Flag]]
def draft_for(f: Finding, r: Report) -> DraftWorkOrder   # fills everything except cost, explanation, rank_reasons
```

Starting keyword table (existing `WORK_TYPE` names reused; four contract types added, labeled new):

| Work type | Keywords (in element + description, lowercase) | Contractor |
|---|---|---|
| Scour countermeasures (contract) | scour, undermin | yes |
| Structural steel repair (contract) | section loss, crack in weld, fracture | yes |
| Structural concrete repair (contract) | SUB/SUPER finding with "exposed rebar" or severity ≥ Severe | yes |
| Bearing replacement (contract) | bearing + (replace, failed, frozen) | yes |
| Emergency shoring / temporary repair | urgency Immediate on SUB/SUPER | yes |
| Reseal deck joint | joint | no |
| Patch potholes on bridge deck | pothole, wearing surface | no |
| Seal deck cracks | crack + DECK | no |
| Spot-paint corroded steel | paint, corrosion | no |
| Clean and lubricate bearings | bearing | no |
| Clean deck drains and scuppers | drain, scupper | no |
| Remove debris at piers / upstream face | debris | no |
| Clear vegetation from abutments and wingwalls | vegetation | no |
| Repair guardrail / bridge railing after collision | rail | no |
| Install / replace signs (clearance, posting, object markers) | sign, posting | no |
| Deck concrete patching | otherwise DECK | no |
| Engineer review needed | anything else | no |

Rules:
- District from `HIGHWAY_DISTRICT_002`; crews exist only for `"01"` (D1-*) and `"06"` (D6-*). Town-owned bridges → `crew=None`, `notify_town=True`. MassDOT bridge in District 04 → `crew=None`, flag info "No district crew in the data for District 04".
- `pick_crew`: contractor work → `D{n}-CONTRACTOR`; else the district `BRG` crew with the earliest `BOOKED_THROUGH`, tie → highest `HOURS_PER_WEEK_AVAILABLE`.
- `earliest_start = max(as_of, BOOKED_THROUGH + 1 day)`. If the crew's `WINTER_RESTRICTION` starts with "No deck concrete or joint work" and the work type is in `WINTER_BANNED = {"Reseal deck joint", "Seal deck cracks", "Deck concrete patching"}` and the date falls Dec 1-Mar 31 → move to the next Apr 1, flag `winter` "Blocked by winter ban until Apr 1, 2027". Contractor + concrete work type + Dec-Mar → flag `cold_weather` info "Concrete placement only with cold-weather protection".
- ASAP/Immediate with `earliest_start - as_of > 14 days` → flag `capacity` warning: f"{urgency} but no capacity for {days // 7} weeks".
- `category`: Immediate → Emergency; contract or ASAP → Repair; Prioritize → Preventive; Schedule/None → Routine.

- [ ] Tests: B-16-117 pier finding → `("Structural concrete repair (contract)", True)`, crew `D6-CONTRACTOR`, start `date(2027,3,1)`, a capacity flag with "12 weeks"; a D6 joint finding → start `date(2027,4,1)` + winter flag; `test_town_bridge_has_no_crew`; `test_district_04_no_crew`.
- [ ] Implement, run, commit.

### Task C2: Hours and cost

**Files:** Create `triage/costs.py`, modify `triage/planning.py`; Tests `tests/test_costs.py`

**Interfaces — Produces:**
- `hours_for(work_type: str) -> tuple[tuple[float, float] | None, Citation | None]` — p25/p75 of `ACTUAL_HOURS` over Closed orders of that `WORK_TYPE`; cite `SIMULATED_work_orders.csv`, `row=f"{n} closed {work_type} jobs"`. None for the new contract types.
- `PAY_ITEMS: dict[str, tuple[str, Callable[[float, str], tuple[float, str] | None]]]` — work type → (pay item no., converter from finding qty/unit to pay unit + assumption text).
- `cost_for(work_type: str, qty: float | None, unit: str | None) -> CostBasis | None`; unit range = min and max over `office_estimate_unit`, `low_bid_unit`, `avg_other_bids_unit` across all rows with that `item_no`; cite the first matching row (`source_pdf`, `item_no`).

Starting mapping (verify each `item_no` exists with `grep`; drop the line if not):

| Work type | Pay item | Conversion |
|---|---|---|
| Structural concrete repair (contract), Deck concrete patching | `909.5` CY rapid-hardening concrete repair | SF × 0.25 ft ÷ 27 (assume 3 in depth) |
| Patch potholes on bridge deck | `451.` TON HMA for patching | SF × (2/12) ft × 145 lb/ft³ ÷ 2000 |
| Reseal deck joint | `482.31` FT sawing and sealing joints | LF 1:1 |
| Scour countermeasures (contract) | `983.12` TON bridge riprap | none unless unit is TON → no cost, say "needs design quantity" |
| Structural steel repair (contract) | `107.97` LB structural steel repairs | none unless LB |

Every cost shown carries the note "Material item only; access, shoring and traffic items not included."

- [ ] Tests: `cost_for("Structural concrete repair (contract)", 45, "SF")` → `unit_low == 2775`, `unit_high == 5000`, `cost_low ≈ 1156`, `cost_high ≈ 2083` (±1), assumption mentions "3 in"; `cost_for("Clean deck drains and scuppers", 10, "EA") is None`; `hours_for("Reseal deck joint")[0][0] > 0`.
- [ ] Implement, wire into `draft_for`, run, commit.

### Task C3: Explanation and ranking

**Files:** Create `triage/explain.py`, `triage/ranking.py`; Tests `tests/test_explain.py`, `tests/test_ranking.py`

**Interfaces — Produces:**
- `explain(client, d: DraftWorkOrder) -> str` — one sentence, ≤ 30 words, plain English, only facts in the draft JSON, mentions "simulated" when the finding is SIMULATED. On `GrokError` → `template_explanation(d)`, e.g. "Pier 1 cap on Bellevue St over MBTA (B-16-117) has severe spalling; contractor work proposed from Mar 1, 2027 (simulated finding)." Cached through `store.get_explanation` / `put_explanation` keyed by `item_id` + `PROMPT_VERSION`; template fallbacks are not cached.
- `rank(drafts: list[DraftWorkOrder]) -> list[DraftWorkOrder]` — sort by (urgency rank desc, None last; has any conflict flag; severity rank desc; NBI `LOWEST_RATING` asc; `ADT_029` desc). Fills `rank_reasons`, e.g. `["ASAP", "conflicts with inventory", "Severe", "lowest rating 4", "ADT 3,100"]`.

- [ ] Tests: FakeGrok error → template text contains the BDEPT; explanation prompt contains no file paths; `test_rank_none_urgency_last`; an ASAP item with a conflict sorts above an ASAP item without.
- [ ] Implement, run, commit.

### Task C4: Export in the district's work-order format

**Files:** Create `triage/export.py`; Test `tests/test_export.py`

**Interfaces — Produces:** `export_csv(drafts: list[DraftWorkOrder], decisions: dict[str, Decision]) -> str` — approved and edited items only, columns exactly `WORK_ORDER_ID,STRUCTURE_NUMBER_008,BDEPT,TOWN,DATE_OPENED,WORK_TYPE,CATEGORY,CREW,EST_HOURS,STATUS,DATE_CLOSED,ACTUAL_HOURS,SOURCE`; `WORK_ORDER_ID = "DRAFT-" + n`, `DATE_OPENED` = decision date, `EST_HOURS` = p75 hours or blank, `STATUS` = `"Deferred - winter"` if a winter flag else `"Scheduled"`, `SOURCE = f"AGENT DRAFT approved by {engineer}"`. Edits in `Decision.edits` override fields (`crew`, `earliest_start`, `work_type`). Also `export_citations_csv(...)` with item_id, file, page, quote, verified.

- [ ] Tests: header row equals the `SIMULATED_work_orders.csv` header; a rejected item is absent; an edit of `crew` shows in the row.
- [ ] Implement, run, commit.

---

## Workstream D: Pipeline, UI, sign-off

### Task D1: Full run, saved to the store

**Files:** Modify `triage/pipeline.py`, `triage/cli.py`; Test `tests/test_pipeline.py`

**Interfaces — Produces:**
- `is_queue_report(r) -> bool`: True for files in `SIMULATED_inspection_reports` or `PUBLIC_inspection_reports`. Prior reports are only comparison sources; scans are the "read from paper" demo set and are not queued, so their findings are not doubled with their text twins.
- `run(client, reports: list[Report]) -> RunResult`: for each queue report, `run_report_checks(r, reports)`; then `draft_for` every finding except Minor + Schedule ones (those show only as a count per bridge); then `check_work_orders`, `cost_for`, `explain`; finally `rank`. Log every fired flag with `audit.log_event("check_fired", ...)`.
- CLI: `python -m triage.cli run` calls `run`, then `get_store().save_run(result)`, and prints the store name, run_id and counts: reports, findings, drafts, conflicts. The app loads `get_store().latest_run()`; decisions attach to that `run_id`.

- [ ] Test: with FakeGrok and two fixture reports, `run` returns drafts sorted with the ASAP one first and every draft has ≥ 1 citation.
- [ ] Real run, check B-16-117 pier item is in the top 10. Commit.

### Task D2: Streamlit queue and item detail

**Files:** Create `app.py`, `triage/viewer.py`

**Interfaces — Produces:** `viewer.highlighted_page_png(rel_file: str, page: int, quote: str) -> bytes` (`safe_path`, `page.search_for(quote[:60])`, `add_highlight_annot`, render at zoom 2).

Layout:
- Sidebar: district filter (D6 Boston / D1 Western MA / Towns / All), engineer name field (required to sign off), banner text from Global Constraints, store badge ("Shared: Supabase" or "Offline: local store", from `get_store().name`).
- **Action queue** tab: one row per draft, ranked: bridge, town, finding (short), severity, urgency, flags as short badges, crew, start, cost range, status (Pending/Approved/Edited/Rejected). Top metrics: Immediate count, ASAP count, conflicts, reports not to trust.
- **Item detail** (select a row): finding with quote and "File, p. N" link; the highlighted page image; each flag with its two sources side by side; draft work order fields; rank reasons; explanation.
- **Reports to check** tab: reports with any conflict, grouped by bridge.
- Each label shown as a small tag.

- [ ] Manual check: `streamlit run app.py`; B-16-117 special shows the inventory, prior and rules conflicts and the highlighted Pier 1 quote on page 1.
- [ ] Commit.

### Task D3: Sign-off, audit log, export

**Files:** Modify `app.py`, `triage/audit.py`; Test `tests/test_audit.py`

**Interfaces — Produces:** `make_decision(item_id: str, action: str, engineer: str, reason: str = "", edits: dict | None = None) -> Decision` (raises `ValueError` on empty engineer, or reject without reason); `record_decision(store: Store, run_id: int, d: Decision) -> None` = `store.add_decision` + `log_event("decision", item_id=..., action=..., engineer=..., reason=...)`.

UI: Approve / Edit (crew select limited to the district's crews, date input, work type select) / Reject (reason required). Disabled until the engineer name is filled. Status column reads `store.decisions(run_id)`, so a teammate's approval shows on refresh. **Audit** tab lists `store.events()`; download buttons for the work-order CSV, citations CSV and the audit events as JSONL. Each export logs an `export` event.

- [ ] Tests (with `LocalStore(tmp_path)`): `record_decision` then `store.decisions(run_id)` returns it and `store.events("decision")` has one entry; `make_decision("X#1", "reject", "A. Engineer")` raises `ValueError`.
- [ ] Commit.

### Task D4: Live run and demo script

- **Run live** tab: choose any report PDF (including a scan) or upload one (saved under `data/cache/uploads/`, path via `safe_path`), click Run → `extract_report`/`transcribe_scanned` with `refresh=True`, then checks and drafts for that report, showing step progress with `st.status`.
- Demo (3 min): (1) queue for District 6, metrics; (2) B-16-117: quote highlighted on the page, three conflicts each citing two sources, draft to D6-CONTRACTOR from Mar 1, 2027 with "ASAP but no capacity for 12 weeks" and a cost cited to a 2026 MassDOT contract; (3) approve one, reject one with a reason, show the append-only audit log and CSV in the district's own columns (talking point: the store is plain Postgres, which MassDOT could self-host; only report text and page images go to Grok); (4) live run on a scanned PDF; (5) A5 eval number ("Grok matched X of Y findings; scans matched their originals").
- [ ] Rehearse the script end to end. Commit.

### Task D5 (stretch, only once the core loop works): Map

`st.map` or pydeck of 200 bridges; `LAT_016` `42232420` → 42 + 23/60 + 24.20/3600; longitude same, then negative. Color by most urgent open item. Test `dms_to_decimal("42232420") == pytest.approx(42.39006, abs=1e-4)`.

Other stretches, in order: Small Bridge Program eligibility note for town bridges (`rules/DERIVED_small_bridge_program.md`, spans 10-20 ft); NOAA flood events near scour-critical bridges (`SCOUR_CRITICAL_113`); structure-type self-contradiction check via Grok.

---

## Verification

1. `source .venv/bin/activate && pip install -r requirements.txt && pytest -q` → all pass, no network (FakeGrok and `LocalStore` only). `SUPABASE_TEST=1 pytest tests/test_store_supabase.py -q` → pass against the real project, including the append-only check.
2. `python -m triage.cli extract` → one `extractions` row per report in Supabase (check in the Table Editor); no `failed` statuses for SIMULATED files. A second teammate running it makes no Grok calls.
3. `python -m triage.cli eval` → match rate ≥ 95% on simulated reports; scans' findings vs text twins reported.
4. `python -m triage.cli run` → counts printed; B-16-117 special yields inventory, prior and rules conflicts; its pier draft is D6-CONTRACTOR, start 2027-03-01, cost about $1,156-$2,083 with pay item 909.5.
5. `streamlit run app.py` → walk the demo script end to end; approve and export; `audit_events` contains model calls, fired checks, decisions and the export. An approval made on one laptop shows on another after refresh.
6. Offline drill: set `SUPABASE_URL` to a bad host, start the app → "Offline: local store" badge, queue still loads from the local cache, no crash.
7. `git status` shows nothing under `data/` and no `.env`.
