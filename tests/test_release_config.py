"""Static release checks for the PostgreSQL and PowerShell launch paths."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_compose_bootstraps_reviewable_schema_before_views() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    create_mount = "./sql/create_tables.sql:/docker-entrypoint-initdb.d/10-create_tables.sql:ro"
    views_mount = "./sql/views.sql:/docker-entrypoint-initdb.d/20-create_views.sql:ro"

    assert create_mount in compose
    assert views_mount in compose
    assert compose.index(create_mount) < compose.index(views_mount)
    assert "condition: service_healthy" in compose

    schema = (ROOT / "sql" / "create_tables.sql").read_text(encoding="utf-8")
    views = (ROOT / "sql" / "views.sql").read_text(encoding="utf-8")
    table_statements = re.findall(r"CREATE\s+TABLE\b[^;]+;", schema, flags=re.IGNORECASE)
    assert table_statements
    assert all("IF NOT EXISTS" in statement.upper() for statement in table_statements)
    assert schema.rstrip().endswith("COMMIT;")
    assert "CREATE OR REPLACE VIEW v_order_financials" in views
    assert "CREATE OR REPLACE VIEW v_settlement_reconciliation" in views


def test_development_launcher_parses_env_without_executing_it() -> None:
    launcher = (ROOT / "scripts" / "dev.ps1").read_text(encoding="utf-8")

    assert "Get-Content -LiteralPath $EnvFile" in launcher
    assert '.IndexOf("=")' in launcher
    assert 'SetEnvironmentVariable($Name, $Value, "Process")' in launcher
    assert "Invoke-Expression" not in launcher
    assert "iex " not in launcher.lower()
