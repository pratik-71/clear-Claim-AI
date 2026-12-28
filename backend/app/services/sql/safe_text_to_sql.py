"""
What this file does: Safely validates AI-written SQL with `sqlglot`, runs it via `mcp_readonly`, and auto-fixes mistakes (max 3 tries).
Where data comes from: Natural-language member/claim lookup questions and `READONLY_DATABASE_URL`.
What we do: Blocks non-SELECT/multi-statement/disallowed-table SQL, injects tenant_id + LIMIT, and retries up to 3 times on error.
What we pass next: Returns `TextToSQLResult` (validated SQL + rows + attempt count) to MCP tools or LangGraph.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlglot import exp

from app.core.config import settings

ALLOWED_READONLY_TABLES = frozenset({"claim_history", "deductible_remaining"})
DEFAULT_MAX_ROWS = 50
DEFAULT_MAX_SQL_RETRIES = 3

SQLGeneratorFn = Callable[[str, str, str | None], Awaitable[str]]
SQLExecutorFn = Callable[[str], Awaitable[list[dict[str, Any]]]]


class UnsafeSQLRejectedError(ValueError):
    """Raised when `sqlglot` blocks an unsafe or disallowed SQL query."""


class TextToSQLFailedError(RuntimeError):
    """Raised when Text-to-SQL fails after exhausting max retry attempts."""


@dataclass(frozen=True)
class TextToSQLResult:
    """Result of a validated, read-only Text-to-SQL execution."""

    safe_sql: str
    rows: list[dict[str, Any]]
    attempts: int


def create_readonly_async_engine(
    readonly_url: str | None = None,
    timeout_ms: int | None = None,
) -> AsyncEngine:
    """Build an async SQLAlchemy engine using the locked-down `mcp_readonly` connection."""
    resolved_url = readonly_url or (
        str(settings.READONLY_DATABASE_URL)
        if settings.READONLY_DATABASE_URL is not None
        else str(settings.DATABASE_URL)
    )
    resolved_timeout = timeout_ms if timeout_ms is not None else settings.TEXT_TO_SQL_TIMEOUT_MS
    return create_async_engine(
        resolved_url,
        connect_args={"server_settings": {"statement_timeout": str(resolved_timeout)}},
    )


def validate_and_rewrite_sql(
    raw_sql: str,
    *,
    tenant_id: str,
    max_rows: int = DEFAULT_MAX_ROWS,
) -> str:
    """Parse SQL with sqlglot, enforce SELECT-only on approved tables, inject tenant_id & LIMIT."""
    cleaned_sql = raw_sql.strip()
    if not cleaned_sql:
        raise UnsafeSQLRejectedError("SQL query cannot be empty.")

    cleaned_tenant = tenant_id.strip()
    if not cleaned_tenant:
        raise UnsafeSQLRejectedError("tenant_id is required for SQL tenant isolation.")

    try:
        parsed_statements = sqlglot.parse(cleaned_sql, read="postgres")
    except sqlglot.errors.ParseError as exc:
        raise UnsafeSQLRejectedError(f"Invalid SQL syntax: {exc}") from exc

    if len(parsed_statements) != 1 or parsed_statements[0] is None:
        raise UnsafeSQLRejectedError("Exactly one SELECT statement is allowed.")

    statement = parsed_statements[0]
    if not isinstance(statement, exp.Select):
        raise UnsafeSQLRejectedError(
            f"Only SELECT queries are allowed (got {type(statement).__name__})."
        )

    referenced_tables = {
        table.name.lower() for table in statement.find_all(exp.Table) if table.name
    }
    if not referenced_tables:
        raise UnsafeSQLRejectedError("Query must reference an approved table.")

    disallowed_tables = referenced_tables - ALLOWED_READONLY_TABLES
    if disallowed_tables:
        raise UnsafeSQLRejectedError(
            f"Access denied to table(s): {', '.join(sorted(disallowed_tables))}."
        )

    # Enforce tenant_id filter on the SELECT statement
    tenant_filter = exp.EQ(
        this=exp.Column(this=exp.to_identifier("tenant_id")),
        expression=exp.Literal.string(cleaned_tenant),
    )
    existing_where = statement.args.get("where")
    if existing_where is None:
        statement.set("where", exp.Where(this=tenant_filter))
    else:
        statement.set(
            "where",
            exp.Where(this=exp.And(this=existing_where.this, expression=tenant_filter)),
        )

    # Cap row LIMIT so AI cannot dump millions of rows
    existing_limit = statement.args.get("limit")
    if existing_limit is None:
        statement = statement.limit(max_rows)
    else:
        limit_expr = existing_limit.expression
        if isinstance(limit_expr, exp.Literal) and limit_expr.is_int:
            if int(limit_expr.this) > max_rows:
                statement = statement.limit(max_rows)
        else:
            statement = statement.limit(max_rows)

    return statement.sql(dialect="postgres")


class SafeTextToSQLRunner:
    """Runs AI-generated SQL through sqlglot validation and retries up to 3 times on error."""

    def __init__(
        self,
        sql_generator: SQLGeneratorFn,
        sql_executor: SQLExecutorFn | None = None,
        *,
        readonly_engine: AsyncEngine | None = None,
        max_retries: int = DEFAULT_MAX_SQL_RETRIES,
        max_rows: int = DEFAULT_MAX_ROWS,
    ) -> None:
        if max_retries < 1:
            raise ValueError("max_retries must be at least 1.")
        self.sql_generator = sql_generator
        self.sql_executor = sql_executor
        self.readonly_engine = readonly_engine
        self.max_retries = max_retries
        self.max_rows = max_rows

    async def _execute_sql(self, safe_sql: str) -> list[dict[str, Any]]:
        if self.sql_executor is not None:
            return await self.sql_executor(safe_sql)
        if self.readonly_engine is None:
            raise RuntimeError("Either sql_executor or readonly_engine must be provided.")
        async with self.readonly_engine.connect() as conn:
            result = await conn.execute(text(safe_sql))
            return [dict(row) for row in result.mappings().all()]

    async def run(self, question: str, *, tenant_id: str) -> TextToSQLResult:
        """Generate, validate, and execute read-only SQL with up to 3 self-healing retries."""
        error_feedback: str | None = None
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            raw_sql = await self.sql_generator(question, tenant_id, error_feedback)
            try:
                safe_sql = validate_and_rewrite_sql(
                    raw_sql,
                    tenant_id=tenant_id,
                    max_rows=self.max_rows,
                )
                rows = await self._execute_sql(safe_sql)
                return TextToSQLResult(
                    safe_sql=safe_sql,
                    rows=rows,
                    attempts=attempt,
                )
            except Exception as exc:
                last_error = exc
                error_feedback = str(exc)

        raise TextToSQLFailedError(
            f"Text-to-SQL failed after {self.max_retries} attempt(s): {last_error}"
        ) from last_error
