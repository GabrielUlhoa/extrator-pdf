"""Configuração lida de variáveis de ambiente (prefixo EXTRATOR_) ou de um arquivo .env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EXTRATOR_", env_file=".env", extra="ignore", populate_by_name=True
    )

    dir_dados: Path = Path("data")

    # Limites de entrada: valem antes de qualquer processamento.
    max_mb: float = Field(10, gt=0)
    max_paginas: int = Field(10, gt=0)
    max_arquivos: int = Field(20, gt=0)
    tempo_limite_s: float = Field(90, gt=0)
    memoria_mb: int = Field(3072, ge=512)

    # Leitura
    dpi_ocr: int = Field(300, ge=100, le=400)
    min_caracteres_digital: int = 40
    confianca_minima: float = Field(70, ge=0, le=100)
    trabalhadores: int = Field(3, ge=1, le=16)

    # LLM. A chave usa o nome padrão do SDK, sem prefixo.
    anthropic_api_key: SecretStr | None = Field(None, validation_alias="ANTHROPIC_API_KEY")
    modelo: str = "claude-haiku-5-5"
    esforco: str = "low"
    max_tokens_saida: int = Field(4000, ge=500, le=16000)
    max_caracteres_llm: int = 30_000
    enviar_imagem: bool = True
    # Fica fora da pasta do projeto para que o teto valha para o usuário, e não por diretório.
    arquivo_gastos: Path = Path.home() / ".local/state/extrator-pdf/gastos.json"
    limite_usd: float = Field(5.0, ge=0, le=5.0)

    # Serviços
    porta_api: int = 8010
    porta_tela: int = 8511
    url_api: str = "http://127.0.0.1:8010"
    retencao_horas: float = Field(72, gt=0)
    hosts_permitidos: list[str] = ["localhost", "127.0.0.1", "api"]
    token_api: SecretStr | None = None

    @property
    def tem_chave(self) -> bool:
        return bool(self.anthropic_api_key and self.anthropic_api_key.get_secret_value().strip())


@lru_cache
def obter_config() -> Config:
    return Config()
