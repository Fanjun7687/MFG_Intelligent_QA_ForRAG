"""应用配置：统一从环境变量 / .env 读取。
从 .env 读取数据库、模型、切分、检索参数
"""

from __future__ import annotations

from functools import (
    lru_cache,  # 用来给函数增加基于 LRU 策略的返回值缓存，常用于优化重复计算、递归、耗时函数等场景
)
from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 它的作用是引入一套类型安全的配置管理机制，专门用来从环境变量、.env 文件、命令行参数等外部来源加载和验证应用的配置信息

BASE_DIR = Path(__file__).resolve().parent.parent

# 行业档案：一处配置决定向量表、文档目录与应用名称。
# 切换行业只需改 .env 中的 INDUSTRY，无需改动代码。
INDUSTRY_PROFILES: dict[str, dict[str, str]] = {
    "factory": {
        "label": "工厂 SOP",
        "app_name": "工厂 SOP 智能问答",
        "table": "sop_chunks",  # 物理表为 data_sop_chunks
        "data_dir": "data/sop",
    },
    "medical": {
        "label": "医疗规范",
        "app_name": "医疗规范智能问答",
        "table": "medical_chunks",  # 物理表为 data_medical_chunks
        "data_dir": "data/sop/medical",
    },
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(  # 行为定制器
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False, # 不区分大小写
    )

    # ---------- 应用 ----------
    app_name: str = "工厂 SOP 智能问答"
    app_version: str = "0.1.0"
    # 行业切换：factory | medical；决定向量表、文档目录与应用名称（见 INDUSTRY_PROFILES）
    industry: str = "factory"
    cors_origins: str = "*"
    log_level: str = "INFO"

    # ---------- PostgreSQL / pgvector ----------
    pg_host: str = "127.0.0.1"
    pg_port: int = 5432
    pg_user: str = "postgres"
    pg_password: str = "postgres"
    pg_database: str = "industrial_rag"
    pg_table: str = "sop_chunks"
    pg_schema: str = "public"

    # ---------- Ollama ----------
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_llm_model: str = "qwen3:0.6b"
    ollama_embed_model: str = "quentinz/bge-small-zh-v1.5"
    embed_dim: int = 512
    embed_batch_size: int = 10

    # ---------- 生成参数 ----------
    llm_temperature: float = 0.1
    llm_timeout: float = 180.0
    llm_context_window: int = 8192

    # ---------- 切分与检索 ----------
    chunk_size: int = 512
    chunk_overlap: int = 50
    similarity_top_k: int = 4
    # Top-1 相似度低于该值时视为「未命中」，避免用无关片段强行作答；设为 0 关闭
    similarity_threshold: float = 0.5

    # ---------- 数据与启动 ----------
    data_dir: str = "data/sop"
    auto_ingest: bool = True

    @field_validator("industry")
    @classmethod
    def _check_industry(cls, value: str) -> str:
        v = value.strip().lower()
        if v not in INDUSTRY_PROFILES:
            allowed = " / ".join(INDUSTRY_PROFILES)
            raise ValueError(f"INDUSTRY 只能是 {allowed} 之一，当前为：{value}")
        return v

    @model_validator(mode="after")
    def _apply_industry_profile(self) -> Settings:
        """按行业档案覆盖向量表、文档目录与应用名称。

        覆盖后 .env 中的 PG_TABLE / DATA_DIR / APP_NAME 不再单独生效，
        避免出现「行业切了、表或目录没切」的错位。
        """
        profile = INDUSTRY_PROFILES[self.industry]
        self.pg_table = profile["table"]
        self.data_dir = profile["data_dir"]
        self.app_name = profile["app_name"]
        return self

    @property
    def industry_label(self) -> str:
        return INDUSTRY_PROFILES[self.industry]["label"]

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        return p if p.is_absolute() else (BASE_DIR / p)

    @property
    def cors_origin_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
