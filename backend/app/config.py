from pydantic_settings import BaseSettings
import pathlib

class Settings(BaseSettings):
    gemini_api_key: str = ""
    google_api_key: str = ""
    sarvam_api_key: str = ""
    google_cloud_project: str = ""
    google_cloud_location: str = "us-central1"
    db_path: str = str(pathlib.Path(__file__).parent.parent / "anrf_poc.db")
    videos_dir: str = str(pathlib.Path(__file__).parent.parent / "videos")
    tmp_dir: str = str(pathlib.Path(__file__).parent.parent / "tmp")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

settings = Settings()
