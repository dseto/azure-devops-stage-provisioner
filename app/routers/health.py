"""
Health check router for monitoring API status and connectivity.

This module provides endpoints for checking the health of the API and
its connectivity to Azure DevOps.
"""
from fastapi import APIRouter
from app.models.responses import HealthResponse, HealthStatus, AzureDevOpsConnectionStatus
from app.config import get_settings
from app.services.azure_devops import AzureDevOpsClient
from app.utils.logging import get_logger
from datetime import datetime

logger = get_logger(__name__)

router = APIRouter(
    prefix="",
    tags=["health"]
)


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check",
    description="""
    Check the health status of the API.
    
    This endpoint verifies that the API is running and can connect to
    Azure DevOps. It's useful for:
    - Monitoring and alerting systems
    - Load balancer health checks
    - Verifying configuration before making requests
    
    The endpoint returns:
    - Overall API status (healthy/degraded/unhealthy)
    - API version
    - Current server timestamp
    - Azure DevOps connection status (if PAT is configured)
    """
)
async def health_check() -> HealthResponse:
    """
    Perform a health check on the API.
    
    This endpoint checks:
    1. That the API is responding (implicit by receiving request)
    2. That Azure DevOps is reachable (if PAT is configured)
    
    The health check is lightweight and designed to be called frequently
    by monitoring systems without causing significant load.
    
    Returns:
        Health status response with API and Azure DevOps status
    """
    settings = get_settings()
    
    # Start with healthy status
    api_status = HealthStatus.HEALTHY
    azure_devops_status = None
    
    # Test Azure DevOps connectivity if PAT is configured
    if settings.azure_devops_pat:
        try:
            logger.debug("Testing Azure DevOps connectivity")
            client = AzureDevOpsClient(settings.azure_devops_pat)
            
            if client.test_connection():
                azure_devops_status = AzureDevOpsConnectionStatus.OK
                logger.debug("Azure DevOps connection test succeeded")
            else:
                azure_devops_status = AzureDevOpsConnectionStatus.ERROR
                api_status = HealthStatus.DEGRADED
                logger.warning("Azure DevOps connection test failed")
                
        except Exception as e:
            azure_devops_status = AzureDevOpsConnectionStatus.ERROR
            api_status = HealthStatus.DEGRADED
            logger.error(
                "Error testing Azure DevOps connection",
                extra={"error": str(e)}
            )
    else:
        # PAT not configured in environment - this is okay for health check
        # The PAT will come from request headers in actual API calls
        logger.debug("PAT not configured in environment, skipping connection test")
    
    return HealthResponse(
        status=api_status,
        version=settings.api_version,
        timestamp=datetime.utcnow(),
        azure_devops_connection=azure_devops_status
    )
