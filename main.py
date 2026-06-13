from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from config import Settings
from database import init_db
from auth import router as auth_router, require_session


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    init_db(settings.db_path)
    app.state.settings = settings
    yield


app = FastAPI(title="Reading Companion", lifespan=lifespan)
app.include_router(auth_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def index(_token: str = Depends(require_session)):
    return {"status": "authenticated"}
