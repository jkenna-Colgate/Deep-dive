from contextlib import asynccontextmanager
from fastapi import FastAPI
from config import Settings
from database import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    init_db(settings.db_path)
    app.state.settings = settings
    yield


app = FastAPI(title="Reading Companion", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}
