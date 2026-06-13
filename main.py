from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from config import Settings
from database import init_db
from auth import router as auth_router, require_session
from reader.library import router as library_router
from reader.reading import router as reading_router
from reader.explain import router as explain_router
from reader.pwa import router as pwa_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    init_db(settings.db_path)
    app.state.settings = settings
    yield


app = FastAPI(title="Reading Companion", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(library_router)
app.include_router(reading_router)
app.include_router(explain_router)
app.include_router(pwa_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def index(_token: str = Depends(require_session)):
    return {"status": "authenticated"}
