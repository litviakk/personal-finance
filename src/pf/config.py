from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
import os

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Config:
    monarch_email: str | None
    monarch_password: str | None
    monarch_mfa_secret_key: str | None
    monarch_session_file: Path
    duckdb_path: Path
    plaid_credentials_file: Path


def load_config() -> Config:
    return Config(
        monarch_email=os.getenv("MONARCH_EMAIL"),
        monarch_password=os.getenv("MONARCH_PASSWORD"),
        monarch_mfa_secret_key=os.getenv("MONARCH_MFA_SECRET_KEY"),
        monarch_session_file=Path(
            os.getenv("MONARCH_SESSION_FILE", str(PROJECT_ROOT / "data" / ".monarch_session.json"))
        ),
        duckdb_path=Path(
            os.getenv("PF_DUCKDB_PATH", str(PROJECT_ROOT / "data" / "finance.duckdb"))
        ),
        plaid_credentials_file=Path(
            os.getenv("PLAID_CREDENTIALS_FILE", str(PROJECT_ROOT / ".plaid_credentials.json"))
        ),
    )
