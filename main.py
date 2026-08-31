from fastapi import FastAPI

from app.routers.translate import router as translate_router

app = FastAPI()


@app.get("/health")
async def health():
    return {"status": "ok", "version": "1.0.0"}


@app.get("/")
async def root():
    return {"message": "welcome to medtranslate service"}


app.include_router(translate_router)