"""Settings, read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path(os.getenv("LAB_DATA_DIR", ROOT / "var"))
    demo_data_dir: Path = Path(os.getenv("LAB_DEMO_DATA_DIR", ROOT / "demo_data"))
    ontology_path: Path = Path(os.getenv("LAB_ONTOLOGY", ROOT / "ontology" / "lab_ontology.yaml"))
    # Seconds between pipeline steps, so the audience can watch agents work. 0 in tests.
    demo_pace: float = float(os.getenv("LAB_DEMO_PACE", "0.6"))
    # OpenClaw gateway (optional). Token is an operator credential: server-side only.
    openclaw_url: str = os.getenv("OPENCLAW_GATEWAY_URL", "").rstrip("/")
    openclaw_token: str = os.getenv("OPENCLAW_GATEWAY_TOKEN", "")
    openclaw_agent: str = os.getenv("OPENCLAW_AGENT_ID", "lab-research")
    openclaw_public_url: str = os.getenv("OPENCLAW_PUBLIC_URL", "")
    # Shared key the OpenClaw skills use to call this API.
    api_key: str = os.getenv("LAB_API_KEY", "")
    cors_origins: str = os.getenv("LAB_CORS_ORIGINS", "*")

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def derived_dir(self) -> Path:
        return self.data_dir / "derived"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "lablinker.duckdb"


settings = Settings()
