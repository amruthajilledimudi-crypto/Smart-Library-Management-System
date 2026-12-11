from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    secret_key: str = "CHANGE-ME-IN-PRODUCTION"
    database_url: str = "sqlite:///./data/library.db"
    access_token_minutes: int = 60
    library_name: str = "Smart Library"
    fine_per_day: float = 5.0
    default_loan_days: int = 14
    max_active_loans: int = 3
    smtp_host: str = ''
    smtp_port: int = 587
    smtp_username: str = ''
    smtp_password: str = ''
    smtp_from_email: str = ''
    smtp_use_tls: bool = True
    cookie_secure: bool = False
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
