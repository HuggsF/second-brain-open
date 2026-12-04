import os
from pathlib import Path
from pydantic import BaseModel, Field, field_validator

BASE_DIR = Path(__file__).resolve().parent


def _caminho(variavel: str, padrao: Path) -> Path:
    """Caminho vindo do ambiente; relativo resolve contra a raiz do repositório, não contra o diretório atual."""
    caminho = Path(os.getenv(variavel) or str(padrao))  # variável vazia vale o padrão
    return caminho if caminho.is_absolute() else BASE_DIR / caminho


class Settings(BaseModel):
    base_dir: Path = BASE_DIR
    # Vault: o repositório não traz um; aponte BRAIN_VAULT_DIR para o seu.
    vault_dir: Path = Field(default_factory=lambda: _caminho("BRAIN_VAULT_DIR", BASE_DIR / "vault"))
    adrs_dir: Path = Field(default_factory=lambda: _caminho("BRAIN_VAULT_DIR", BASE_DIR / "vault") / "adrs")
    systems_dir: Path = Field(default_factory=lambda: _caminho("BRAIN_VAULT_DIR", BASE_DIR / "vault") / "systems")
    domain_dir: Path = Field(default_factory=lambda: _caminho("BRAIN_VAULT_DIR", BASE_DIR / "vault") / "domain")
    daily_dir: Path = Field(default_factory=lambda: _caminho("BRAIN_VAULT_DIR", BASE_DIR / "vault") / "daily")
    # Fichas e banco de demandas: no repositório por padrão; uma instância pessoal aponta para fora (ADR-009).
    fichas_dir: Path = Field(default_factory=lambda: _caminho("BRAIN_FICHAS_DIR", BASE_DIR / "fichas"))
    demands_db: Path = Field(default_factory=lambda: _caminho("BRAIN_DEMANDS_DB", BASE_DIR / ".runtime" / "demands.db"))
    # Artefatos (imagens e PDFs anexados): blobs por sha256, fora do git.
    artefatos_dir: Path = Field(default_factory=lambda: _caminho("BRAIN_ARTEFATOS_DIR", BASE_DIR / ".runtime" / "artefatos"))
    # Perfis: `profiles/` do repositório por padrão; BRAIN_PROFILES_DIR aponta um diretório privado (ADR-008).
    profiles_dir: Path = Field(default_factory=lambda: _caminho("BRAIN_PROFILES_DIR", BASE_DIR / "profiles"))

    # Índice de busca: um arquivo SQLite derivado do vault, reconstruível, nunca commitado.
    index_path: Path = Field(default_factory=lambda: _caminho("BRAIN_INDEX_PATH", BASE_DIR / ".runtime" / "indice-busca.db"))
    space_id: str = Field(default_factory=lambda: os.getenv("BRAIN_SPACE_ID") or "principal")

    # Piso da busca. O score é BM25 (sem teto). Sem piso absoluto por padrão: ele depende do vault e
    # não foi medido neste repositório. `max_drop` é a queda tolerada em relação ao melhor resultado.
    retrieval_min_score: float = Field(default_factory=lambda: float(os.getenv("RETRIEVAL_MIN_SCORE", "0")))
    retrieval_max_drop: float = Field(default_factory=lambda: float(os.getenv("RETRIEVAL_MAX_DROP", "0.50")), validate_default=True)
    retrieval_max_per_doc: int = Field(default_factory=lambda: int(os.getenv("RETRIEVAL_MAX_PER_DOC", "1")))

    # Servidor local de modelos: opcional, usado só para gerar a resposta do `ask`.
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    chat_model: str = os.getenv("OLLAMA_CHAT_MODEL", "llama3.2:3b")
    default_profile: str = "example"  # perfil usado quando BRAIN_PROFILE não está definido

    # Environment file (for API keys loaded via load_dotenv)
    env_file: Path = Path(os.getenv("BRAIN_ENV_FILE", str(BASE_DIR / ".env")))

    # Chunking Config
    chunk_size: int = 800
    chunk_overlap: int = 150

    @field_validator("retrieval_max_drop")
    @classmethod
    def _queda_na_faixa(cls, valor: float) -> float:
        if not 0.0 <= valor <= 1.0:
            raise ValueError("RETRIEVAL_MAX_DROP deve estar entre 0 e 1")
        return valor

    def fichas_indexadas(self) -> "Path | None":
        """Fichas que entram no índice: as definidas de forma explícita (BRAIN_FICHAS_DIR ou outro caminho) ou,
        sem isso, as do repositório, mas só com o vault padrão; vault de outra pasta não puxa as fichas do repo."""
        if os.getenv("BRAIN_FICHAS_DIR") or self.fichas_dir.resolve() != (BASE_DIR / "fichas").resolve():
            return self.fichas_dir
        return self.fichas_dir if self.vault_dir.resolve() == (BASE_DIR / "vault").resolve() else None


settings = Settings()
