from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "sqlite:///./crm.db"
    jwt_secret: str = "change-this-secret"
    access_token_minutes: int = 720
    bootstrap_admin_email: str = "admin@example.com"
    bootstrap_admin_password: str = "ChangeMe123!"
    bootstrap_manager_email: str = ""
    bootstrap_manager_password: str = ""
    bootstrap_manager_region: str = "West"
    bootstrap_agent_email: str = ""
    bootstrap_agent_password: str = ""
    bootstrap_agent_region: str = "West"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = ""
    google_service_account_json: str = ""
    google_sheet_id: str = ""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
