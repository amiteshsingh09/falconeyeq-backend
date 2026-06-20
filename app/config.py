from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_ENV: str = "development"
    SECRET_KEY: str = "change-me-in-production-min-32-chars"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    DATABASE_URL: str = "postgresql+asyncpg://aml_user:aml_pass@localhost:5432/aml_db"
    DATABASE_URL_SYNC: str = "postgresql://aml_user:aml_pass@localhost:5432/aml_db"

    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    AWS_REGION: str = "me-south-1"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    S3_BUCKET_NAME: str = "falcon-iq-attachments"

    ANTHROPIC_API_KEY: str = ""

    TOKENIZER_KEY: str = "change-me-32-byte-key-for-fernet!!"

    FATF_HIGH_RISK_COUNTRIES: str = "IR,KP,MM,PK,SY,YE,AF,IQ,NG,LA,TZ,VU,HT"

    UN_SANCTIONS_PATH: str = "data/un_sanctions.json"
    UAE_TFS_PATH: str = "data/uae_tfs.json"

    GOAML_ENDPOINT: str = "https://goaml.uae-fiu.gov.ae/api/submit"
    GOAML_ORG_ID: str = ""
    GOAML_PASSWORD: str = ""

    @property
    def fatf_country_set(self) -> set[str]:
        return set(c.strip() for c in self.FATF_HIGH_RISK_COUNTRIES.split(","))


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
