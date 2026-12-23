"""
What this file does: Generates `ClearClaim-AI-Glossary.pdf` covering every key term from Phases 1 to 8.
Where data comes from: Curated phase-by-phase glossary entries in this script (updated as progress grows).
What we do: Renders a clean, readable PDF with Term, Simple Explanation, and Why We Use It.
What we pass next: Saves `ClearClaim-AI-Glossary.pdf` in the project root for easy reading.
"""

from pathlib import Path
from fpdf import FPDF

ROOT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_PDF_PATH = ROOT_DIR / "ClearClaim-AI-Glossary.pdf"

PHASES: list[dict[str, object]] = [
    {
        "phase": "Phase 1: Clean Project Setup, Config & Database",
        "status": "Completed (1.1-1.3)",
        "terms": [
            (
                "FastAPI",
                "A fast Python web framework used to build our backend API endpoints.",
                "Handles incoming requests from Next.js, validates data automatically, and supports async streaming (SSE).",
            ),
            (
                "pydantic-settings",
                "A settings loader that reads `.env` values (`OPENAI_API_KEY`, `DATABASE_URL`) when the server boots.",
                "Fails immediately with a clear error if a secret key or database URL is missing, instead of crashing later.",
            ),
            (
                "Docker Compose",
                "A tool that starts our PostgreSQL database with one command using `docker-compose.yml`.",
                "Ensures every developer runs the exact same Postgres 17 + pgvector setup without manual installation.",
            ),
            (
                "PostgreSQL + pgvector",
                "A relational database with the `pgvector` extension enabled to store AI vector embeddings.",
                "Lets us keep normal tables, keyword search, and AI vector search inside ONE database.",
            ),
        ],
    },
    {
        "phase": "Phase 2: Strict Data Shapes (Pydantic + Zod)",
        "status": "Completed",
        "terms": [
            (
                "Pydantic v2",
                "Python data blueprints (`ExtractedClaimPacket`, `ClaimPayoutResult`) that check types and rules.",
                "Stops bad AI output (like negative money or invalid dates) before it ever touches math or the database.",
            ),
            (
                "Zod",
                "TypeScript's version of Pydantic (`frontend/schemas/claim.ts`) running in the browser.",
                "Double-checks streamed backend JSON in Next.js before rendering UI cards so the screen never crashes.",
            ),
            (
                "Structured Outputs",
                "Forcing OpenAI to reply in an exact JSON shape matching our Pydantic model.",
                "Prevents chatty paragraphs and guarantees we get clean fields like `cpt_code` and `billed_amount`.",
            ),
            (
                "CPT Code",
                "A 5-character medical billing code (e.g., `99214` for an office visit, `73721` for a Knee MRI).",
                "Identifies the exact medical service so rules and policy tables can match it accurately.",
            ),
        ],
    },
    {
        "phase": "Phase 3: Exact Money Math & Policy Rules (No AI Math)",
        "status": "Completed",
        "terms": [
            (
                "Decimal (instead of float)",
                "Python's exact base-10 number type (`Decimal('240.00')`) for money.",
                "Normal `float` math makes tiny rounding bugs (like `0.1 + 0.2 = 0.30000000004`), and AI models make math errors.",
            ),
            (
                "Policy Share, Visit Fee & Annual Cap",
                "Deterministic deductions: subtract patient's remaining share and visit fee, then cap at remaining policy limit.",
                "Guarantees every penny is calculated by auditable Python rules, never guessed by an LLM.",
            ),
            (
                "HITL ($2,500 Review Limit)",
                "Human-In-The-Loop: any payout strictly above `$2,500` (or duplicate CPTs / appeals) pauses for a human auditor.",
                "Protects the company from auto-approving high-risk or suspicious payouts.",
            ),
            (
                "pytest",
                "Python's automated testing tool that runs our unit tests in ~1 second.",
                "Proves our math, rules, parsers, and streams still work every time we change code.",
            ),
        ],
    },
    {
        "phase": "Phase 4: Smart Model Choice & Live Streaming (SSE)",
        "status": "Completed",
        "terms": [
            (
                "Model Router (choose_openai_model)",
                "A fast Python traffic cop: sends routine bills to `gpt-4o-mini` and appeals/disputes/long text to `gpt-4o`.",
                "Keeps API bills low and responses fast on easy bills while reserving smart reasoning for hard cases.",
            ),
            (
                "SSE (Server-Sent Events)",
                "A one-way live stream over HTTP (`started` -> `extracted` -> `math_done` -> `decision_card`).",
                "Shows live progress to the user during multi-second AI steps and prevents browser timeouts.",
            ),
            (
                "TTFT (Time-To-First-Token)",
                "How many milliseconds it takes for the first event to reach the user (target: under `500 ms`).",
                "Makes the app feel instant instead of staring at a blank loading spinner.",
            ),
            (
                "Timeouts & Disconnect Cleanup",
                "`asyncio.wait_for` timers + `is_disconnected()` checks in `progress_loader.py`.",
                "Stops hanging AI calls from freezing the server and cancels work if the user closes the browser tab.",
            ),
        ],
    },
    {
        "phase": "Phase 5: Interactive Next.js Decision Screen (UI)",
        "status": "Completed",
        "terms": [
            (
                "useClaimProgressStream",
                "A React hook that reads SSE events from FastAPI, validates them with Zod, and updates UI step state.",
                "Keeps streaming logic separate from UI components so `submit/page.tsx` stays clean.",
            ),
            (
                "Generative UI (DecisionCard)",
                "Showing a structured interactive card (money breakdown, rule checks, Approve/Deny/Escalate buttons) instead of plain text.",
                "Helps adjusters review claims faster and make fewer mistakes.",
            ),
            (
                "CORS (Cross-Origin Resource Sharing)",
                "FastAPI middleware allowing `localhost:3000` (Next.js) to call `localhost:8000` (FastAPI).",
                "Without CORS, web browsers block frontend-to-backend requests on different ports.",
            ),
        ],
    },
    {
        "phase": "Phase 6: Reading Messy Policy PDFs with Docling",
        "status": "Completed",
        "terms": [
            (
                "Docling (IBM Library)",
                "An open-source Python PDF parser that understands page layout, headings, and table rows/columns locally.",
                "Basic PDF readers scramble table columns; Docling keeps `| 73721 | Knee MRI | $1,500 |` intact for free.",
            ),
            (
                "OCR (Optical Character Recognition)",
                "Lightweight local vision technology that reads letters and numbers from scanned image pages.",
                "Lets Docling read scanned PDFs locally without paying for a cloud Vision LLM.",
            ),
            (
                "Prior Auth (Prior Authorization)",
                "Insurance permission required *before* an expensive procedure (like an MRI) is performed.",
                "If a policy requires Prior Auth and it's missing, the claim must be flagged or denied.",
            ),
            (
                "Markdown vs. JSON (json_dict)",
                "Markdown = complete readable text + intact tables; JSON = structured map with `section_header` and `page_no`.",
                "AI reads Markdown best, while Python reads JSON to get exact page numbers and headings for citations.",
            ),
            (
                "sha256 Hash & Manifest",
                "A unique file fingerprint saved in `.ingested_manifest.json` to track already-processed PDFs.",
                "Skips unchanged PDFs on re-runs so we don't waste CPU or pay OpenAI twice to re-embed them.",
            ),
            (
                "Page & Section Tags",
                "Metadata (`policy_id`, `page_number`, `section_title`, `effective_date`) attached to every block.",
                "Lets `DecisionCard` show exact proof like `Page 2, Imaging & Prior Auth` and filter by policy.",
            ),
        ],
    },
    {
        "phase": "Phase 7: Smart Chunking & Dual Search Tables",
        "status": "Completed",
        "terms": [
            (
                "Parent-Child Chunking",
                "Splitting sections into small Child chunks (~250 tokens) linked via `parent_id` to larger Parents (~1,200 tokens).",
                "Search small (accurate matching on Child) -> Read big (hand Parent to AI so `Except when...` rules aren't lost).",
            ),
            (
                "Token Overlap & Table-Safe Splitting",
                "Carrying ~40-120 trailing tokens into the next chunk and repeating Markdown table headers if a table splits.",
                "Prevents rules at chunk boundaries from being cut in half and keeps table columns readable.",
            ),
            (
                "SQLAlchemy + asyncpg",
                "`asyncpg` is the fast async Postgres driver; `sqlalchemy[asyncio]` is the Python toolkit/ORM built on top of it.",
                "Lets us define `PolicyParent` and `PolicyChunk` tables cleanly in Python and run async queries.",
            ),
            (
                "Alembic Migrations",
                "Versioned database change scripts (`alembic upgrade head`) - like Git for your Postgres tables.",
                "Safely creates/updates tables and indexes across laptops and production without wiping existing data.",
            ),
            (
                "Vector Embeddings (text-embedding-3-small)",
                "A 1,536-number list representing the *meaning* of a Child chunk (only Children get vectors; Parents stay plain text).",
                "Costs ~$0.02 per 1M tokens and lets Postgres match similar meanings (e.g., `knee scan` <-> `Knee MRI`).",
            ),
            (
                "Batching & Exponential Backoff",
                "Sending ~100 chunks per API call and pausing `1s -> 2s -> 4s` on `429` rate limits.",
                "Much faster than 1-by-1 calls and prevents large PDF uploads from crashing on temporary OpenAI limits.",
            ),
        ],
    },
    {
        "phase": "Phase 8: Hybrid Search & Reranking (Upcoming)",
        "status": "Next Up (8.1-8.3)",
        "terms": [
            (
                "Hybrid Search (Meaning + Exact Word)",
                "Running vector meaning search (Top 50) AND exact keyword search (Top 50) at the same time in Postgres.",
                "Vector search handles synonyms (`knee scan`), while keyword search nails exact codes (`73721`).",
            ),
            (
                "HNSW (Hierarchical Navigable Small World)",
                "A fast multi-layer graph index on `policy_chunks.embedding` in pgvector.",
                "Lets Postgres jump straight to the closest meaning matches without scanning every row.",
            ),
            (
                "GIN (Generalized Inverted Index) + tsvector",
                "A book-style word index on `policy_chunks.search_vector` mapping every word/CPT code to its rows.",
                "Makes exact keyword and CPT code search instant inside Postgres.",
            ),
            (
                "RRF (Reciprocal Rank Fusion)",
                "A simple formula that merges the Vector Top-50 and Keyword Top-50 lists using rank position (1st, 2nd, 3rd).",
                "Blends two completely different score scales cleanly without fragile tuning.",
            ),
            (
                "Cross-Encoder Reranker (Top-50 -> Top-5)",
                "A second-pass scorer that reads the question + each of the 50 candidates together to pick the true best 5.",
                "Removes noisy matches so the LLM only sees the most accurate Parent sections and hallucinates less.",
            ),
        ],
    },
]


class GlossaryPDF(FPDF):
    def header(self) -> None:
        self.set_font("Helvetica", "B", 10)
        self.set_text_color(14, 116, 144)
        self.cell(0, 8, "ClearClaim AI - Learning Glossary (Phases 1 to 8)", align="L")
        self.ln(4)
        self.set_draw_color(203, 213, 225)
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(4)

    def footer(self) -> None:
        self.set_y(-13)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(100, 116, 139)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")


def build_pdf() -> Path:
    pdf = GlossaryPDF()
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    # Title Block
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 11, "ClearClaim AI - Term & Concept Guide", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(71, 85, 105)
    pdf.multi_cell(
        0,
        5.5,
        "Living glossary covering Phases 1 through 8: every key term explained in simple English, "
        "plus why we use it in ClearClaim AI.",
    )
    pdf.ln(5)

    for phase_block in PHASES:
        phase_title = str(phase_block["phase"])
        phase_status = str(phase_block["status"])
        terms = phase_block["terms"]

        if pdf.get_y() > 245:
            pdf.add_page()

        # Phase Banner
        pdf.set_fill_color(236, 250, 252)
        pdf.set_text_color(14, 116, 144)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(
            0,
            8.5,
            f"  {phase_title}  [{phase_status}]",
            fill=True,
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.ln(2.5)

        for term, explanation, why_used in terms:  # type: ignore[attr-defined]
            if pdf.get_y() > 255:
                pdf.add_page()

            pdf.set_font("Helvetica", "B", 10.5)
            pdf.set_text_color(15, 23, 42)
            pdf.multi_cell(0, 5.5, f"- {term}")

            pdf.set_x(14)
            pdf.set_font("Helvetica", "B", 9.5)
            pdf.set_text_color(51, 65, 85)
            pdf.write(5, "What it is: ")
            pdf.set_font("Helvetica", "", 9.5)
            pdf.multi_cell(0, 5, explanation)

            pdf.set_x(14)
            pdf.set_font("Helvetica", "B", 9.5)
            pdf.set_text_color(14, 116, 144)
            pdf.write(5, "Why we use it: ")
            pdf.set_font("Helvetica", "", 9.5)
            pdf.set_text_color(51, 65, 85)
            pdf.multi_cell(0, 5, why_used)
            pdf.ln(2.5)

        pdf.ln(2)

    pdf.output(str(OUTPUT_PDF_PATH))
    return OUTPUT_PDF_PATH


if __name__ == "__main__":
    out_path = build_pdf()
    print(f"Generated: {out_path}")
