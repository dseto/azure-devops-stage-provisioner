"""
Main FastAPI application for the Azure DevOps Stage Provisioner API.

This module initializes the FastAPI application, configures middleware,
sets up routers, and provides the main entry point for the API server.
"""
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from contextlib import asynccontextmanager
import uvicorn

from app.config import get_settings
from app.routers import environments, health
from app.utils.logging import setup_logging, get_logger
from app.utils.errors import AzureDevOpsError

# Set up logging before anything else
setup_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager for the FastAPI application.
    
    This function is called when the application starts up and shuts down.
    It's useful for:
    - Initializing resources (database connections, caches, etc.)
    - Cleaning up resources on shutdown
    - Logging application lifecycle events
    """
    # Startup
    settings = get_settings()
    logger.info(
        "Azure DevOps Stage Provisioner API starting",
        extra={
            "version": settings.api_version,
            "azure_devops_url": settings.azure_devops_url,
            "project": settings.azure_devops_project
        }
    )
    
    yield
    
    # Shutdown
    logger.info("Azure DevOps Stage Provisioner API shutting down")


# Create FastAPI application instance
settings = get_settings()

app = FastAPI(
    title=settings.api_title,
    version=settings.api_version,
    description=settings.api_description,
    lifespan=lifespan,
    # Enable OpenAPI documentation
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json"
)


# Custom exception handlers
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """
    Handle Pydantic validation errors with user-friendly messages.
    
    When the request doesn't match the expected schema, this handler
    formats the validation errors into a clear, actionable response.
    """
    logger.warning(
        "Request validation failed",
        extra={
            "path": request.url.path,
            "errors": exc.errors()
        }
    )
    
    # Format validation errors in a user-friendly way
    error_details = []
    for error in exc.errors():
        field = ".".join(str(loc) for loc in error["loc"] if loc != "body")
        error_details.append({
            "field": field,
            "message": error["msg"]
        })
    
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "error": "Validation failed",
            "error_code": "VALIDATION_ERROR",
            "details": error_details
        }
    )


@app.exception_handler(AzureDevOpsError)
async def azure_devops_exception_handler(request: Request, exc: AzureDevOpsError):
    """
    Handle Azure DevOps errors with appropriate HTTP status codes.
    
    These errors are raised when operations on Azure DevOps fail.
    We return them as structured JSON responses with appropriate
    status codes.
    """
    logger.error(
        "Azure DevOps error",
        extra={
            "path": request.url.path,
            "error": str(exc),
            "error_code": exc.error_code
        }
    )
    
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.to_dict()
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """
    Catch-all handler for unexpected exceptions.
    
    This ensures that even unexpected errors are returned as structured
    JSON responses rather than HTML error pages.
    """
    logger.error(
        "Unexpected error",
        extra={"path": request.url.path, "error": str(exc)},
        exc_info=True
    )
    
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "Internal server error",
            "error_code": "INTERNAL_ERROR",
            "details": "An unexpected error occurred. Please contact support."
        }
    )


# Include routers
app.include_router(environments.router)
app.include_router(health.router)


@app.get("/", include_in_schema=False)
async def root():
    """
    Root endpoint that redirects to API documentation.
    
    This provides a helpful landing page for anyone accessing the API
    without a specific endpoint.
    """
    return {
        "message": "Azure DevOps Stage Provisioner API",
        "version": settings.api_version,
        "documentation": "/docs",
        "health_check": "/health"
    }


# Main entry point for running with uvicorn
def main():
    """
    Main entry point for running the API server.
    
    This function is called when running the module directly with:
    python -m app.main
    """
    settings = get_settings()
    
    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=True,  # Enable auto-reload during development
        log_level=settings.log_level.lower()
    )


if __name__ == "__main__":
    main()
