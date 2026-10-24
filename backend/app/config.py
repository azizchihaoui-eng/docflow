from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All config comes from environment variables (or a .env file)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://docflow:docflow@localhost:5432/docflow"
    upload_dir: str = "./data/uploads"
    export_dir: str = "./data/exports"

    # LLM: any OpenAI-compatible API.
    # OpenAI:  LLM_BASE_URL empty, LLM_MODEL=gpt-4o-mini
    # Gemini:  LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
    #          LLM_MODEL=gemini-3.8-flash
    llm_api_key: str = ""
    llm_base_url: str | None = None
    llm_model: str = "gpt-4o-mini"
    # How much the model may "think" before answering: low | medium | high, empty = model default.
    # Measured on the golden set: "low" is ~2-3x faster and cheaper (see the Qualität page).
    llm_reasoning_effort: str | None = None

    # Optional: Gemini via Vertex AI (Google Cloud billing) instead of an API key.
    # Set VERTEX_PROJECT, LLM_MODEL=google/<model> and GOOGLE_APPLICATION_CREDENTIALS
    # (path to a gcloud ADC or service-account JSON). LLM_API_KEY / LLM_BASE_URL are then ignored.
    vertex_project: str | None = None
    vertex_location: str = "eu"  # EU multi-region: data is processed only in EU data centres

    # Cost brake (usage.py): max LLM requests and tokens per day. A short invoice needs
    # about 4 requests / 6k tokens; a 50-page contract about 2 requests / 60k tokens.
    llm_daily_request_limit: int = 300
    llm_daily_token_limit: int = 3_000_000
    # Hard monthly cap on the ESTIMATED LLM cost (USD). Stays well below the Google credit, so the
    # card behind the billing account is never reached by DocFlow. Resets on the 1st of the month.
    llm_monthly_cost_limit_usd: float = 15.0

    # Prices in USD per 1M tokens, used to estimate the cost of every LLM call (llm_calls table).
    # Defaults: Gemini 3.8 Flash on Vertex AI, launch price until 31.12.2026 (list price 1.50 / 7.50).
    # Thinking ("reasoning") tokens are billed as output.
    llm_price_input_per_m: float = 0.75
    llm_price_output_per_m: float = 3.75
    # Prices of other models (USD per 1M tokens: input, output), e.g. for the model comparison.
    # Third-party listings, Oct 2026 – check Google's pricing page before relying on them.
    llm_model_prices: dict[str, tuple[float, float]] = {
        "google/gemini-3.8-flash": (0.75, 3.75),
        "google/gemini-3.5-flash": (1.50, 9.00),
        "google/gemini-3.5-flash-lite": (0.30, 2.50),
    }

    # Evaluation (evals.py): sample PDFs + golden set in <samples_dir>/eval/cases.json
    samples_dir: str = "../samples"
    eval_models: list[str] = ["google/gemini-3.8-flash", "google/gemini-3.5-flash-lite", "google/gemini-3.5-flash"]
    eval_reasoning_efforts: list[str] = ["low", "medium", "high"]

    # Scanned PDFs: pages without text are read by the vision model (OCR); a cap keeps costs bounded.
    ocr_enabled: bool = True
    ocr_max_pages: int = 30

    # Longer documents are cut at a page boundary and flagged (~100+ pages of normal text).
    max_document_chars: int = 400_000

    # Automation: when a document is approved we POST it here (optional).
    webhook_url: str | None = None

    cors_origins: str = "http://localhost:3000"

    # Login (auth.py). The first admin is created from these on first start – no default password in code.
    admin_email: str | None = None
    admin_password: str | None = None
    admin_name: str = "Administrator"
    session_hours: int = 12
    cookie_secure: bool = False  # True behind HTTPS: the browser then sends the cookie only encrypted
    # Firebase Hosting passes only a cookie named "__session" through to Cloud Run (online demo)
    session_cookie: str = "docflow_session"
    api_docs: bool = True  # /docs (Swagger UI) – switch off in production

    # Public demo (trial.py): a shared reviewer login with a hard limit, e.g. for a link sent by email.
    # Only active when DEMO_EMAIL and DEMO_PASSWORD are set.
    demo_email: str | None = None
    demo_password: str | None = None
    demo_name: str = "Demo"
    demo_document_limit: int = 10  # uploads + re-runs that call the AI
    demo_question_limit: int = 20  # "ask the document" questions

    # Free hosting (Render) wipes the disk on every restart. Then uploads are also kept in Postgres
    # and written back to disk when needed (storage.py).
    store_files_in_db: bool = False

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Hosted Postgres (Neon, Render …) hands out postgres:// or postgresql:// URLs;
        # SQLAlchemy needs the driver name to use psycopg 3.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v


settings = Settings()
