from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.modules.auth.router import router as auth_router
from app.modules.incidents.router import router as incidents_router
from app.modules.knowledge.router import router as knowledge_router
from app.modules.logs.router import router as logs_router
from app.modules.users.router import router as users_router

app = FastAPI(title="ResolveAI API",
              description="AI-powered IT incident resolution platform",
              version="0.1.0")

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(incidents_router)
app.include_router(knowledge_router)
app.include_router(logs_router)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    # Keep submitted values, including credentials, out of validation responses.
    errors = [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, content={"detail": errors}
    )


@app.get("/health") #python decorator
async def health_check() -> dict[str, str]:
    return {"status": "ok"}
