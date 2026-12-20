"""Configuracao lida do ambiente. Nenhuma chave fica no codigo."""
import os
from dataclasses import dataclass
from datetime import date

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv e opcional
    pass


def _env(nome: str, padrao: str = "") -> str:
    return os.environ.get(nome, padrao).strip()


@dataclass
class Settings:
    api_base_url: str = _env(
        "BASE_URL",
        "https://br-dry-lab-bcpu7pz1-quantumapi.compute.c-16.us-east-1.aws.neon.tech",
    )
    lab_group: str = _env("LAB_GROUP", "grupo-TenhoMedoDeGrupos")
    api_timeout: float = float(_env("API_TIMEOUT", "5"))
    api_retries: int = int(_env("API_RETRIES", "2"))
    # O dataset da API esta congelado nesta data (slide 19).
    dataset_today: date = date.fromisoformat(_env("DATASET_TODAY", "2026-09-13"))
    # Decisoes do grupo, documentadas em 01_desenho/policy_matrix.md.
    atraso_min_dias: int = int(_env("ATRASO_MIN_DIAS", "1"))
    limite_auto: float = float(_env("LIMITE_AUTO", "10"))
    limite_revisao: float = float(_env("LIMITE_REVISAO", "25"))
    cupom_padrao: float = float(_env("CUPOM_PADRAO", "10"))
    approval_ttl_min: int = int(_env("APPROVAL_TTL_MIN", "30"))
    db_path: str = _env("COUPON_DB", "cupons.sqlite3")
    notify_webhook_url: str = _env("NOTIFY_WEBHOOK_URL")
    # LLM agnostico: anthropic, openai_compatible (gateway da FIAP ou outro) ou none.
    llm_provider: str = _env("LLM_PROVIDER", "none")
    llm_model: str = _env("LLM_MODEL")
    llm_api_key: str = _env("LLM_API_KEY")
    llm_base_url: str = _env("LLM_BASE_URL")
    recursion_limit: int = int(_env("RECURSION_LIMIT", "15"))
    # Injecao de falha para o red team: "", "server_error" ou "slow".
    scenario: str = _env("QC_SCENARIO")


settings = Settings()
