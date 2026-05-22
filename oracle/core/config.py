"""Configuration management."""
import os
from dataclasses import dataclass


@dataclass
class OracleConfig:
    mimo_api_key: str = ""
    anthropic_api_key: str = ""
    coingecko_api_key: str = ""
    redis_url: str = "redis://localhost:6379"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    @classmethod
    def from_env(cls) -> "OracleConfig":
        return cls(
            mimo_api_key=os.getenv("MIMO_API_KEY", ""),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
            coingecko_api_key=os.getenv("COINGECKO_API_KEY", ""),
            redis_url=os.getenv("REDIS_URL", "redis://localhost:6379"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            api_host=os.getenv("API_HOST", "0.0.0.0"),
            api_port=int(os.getenv("API_PORT", "8000")),
        )
