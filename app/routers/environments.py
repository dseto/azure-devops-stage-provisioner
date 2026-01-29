"""
API router for environment provisioning endpoints.

This module defines the HTTP endpoints for creating and managing squad environments,
including request validation, authentication, and response formatting.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from app.models.requests import CreateEnvironmentRequest
from app.models.responses import EnvironmentResponse, ErrorResponse
from app.services.orchestrator import EnvironmentOrchestrator
from app.utils.auth import get_pat_from_header
from app.utils.errors import AzureDevOpsError
from app.utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(
    prefix="",
    tags=["environments"]
)


@router.post(
    "/environments",
    response_model=EnvironmentResponse,
    status_code=200,
    summary="Create new squad environment",
    description="""
    Create a new isolated environment for a squad across multiple pipelines.
    
    This operation:
    - Creates a dedicated branch in each pipeline's repository
    - Adds a new stage (environment) to each Release pipeline
    - Creates or reuses a shared Variable Group for the squad
    - Configures artifact filters to deploy only from the squad's branch
    
    The operation processes multiple pipelines in batch and returns detailed
    results for each one. Even if some pipelines fail, the operation continues
    processing others and returns a comprehensive status report.
    
    **Authentication**: Requires a valid Personal Access Token (PAT) with permissions:
    - Build (Read & Execute)
    - Release (Read, Write & Execute)
    - Code (Read, Write & Manage)
    - Variable Groups (Read, Create, & Manage)
    """,
    responses={
        200: {
            "description": "Operation completed (check status field for success/partial_success/failed)",
            "model": EnvironmentResponse
        },
        400: {
            "description": "Invalid request (validation error)",
            "model": ErrorResponse
        },
        401: {
            "description": "Invalid or missing Personal Access Token",
            "model": ErrorResponse
        },
        403: {
            "description": "PAT lacks required permissions",
            "model": ErrorResponse
        },
        500: {
            "description": "Internal server error",
            "model": ErrorResponse
        }
    }
)
async def create_environment(
    request: CreateEnvironmentRequest,
    pat: str = Depends(get_pat_from_header)
) -> EnvironmentResponse:
    """
    Create a new squad environment.
    
    This endpoint orchestrates the complete provisioning workflow:
    1. Validates the request (done automatically by Pydantic)
    2. Authenticates using the provided PAT
    3. Creates/ensures Variable Group exists
    4. For each pipeline:
       - Creates/ensures branch exists
       - Provisions stage in Release pipeline
       - Links Variable Group to the stage
       - Configures artifact filters and triggers
    5. Returns detailed results for each pipeline
    
    The response always returns HTTP 200 (even for partial failures) and
    includes a status field indicating overall success. This design allows
    clients to process partial successes and handle failures appropriately.
    
    Args:
        request: Environment provisioning request (validated by Pydantic)
        pat: Personal Access Token (extracted from Authorization header)
        
    Returns:
        Complete response with status and per-pipeline results
        
    Raises:
        HTTPException: Only for validation errors or critical failures
    """
    logger.info(
        "Received environment creation request",
        extra={
            "environment_name": request.environment_name,
            "branch_name": request.branch_name,
            "pipeline_count": len(request.pipelines)
        }
    )
    
    try:
        # Create orchestrator with the provided PAT
        orchestrator = EnvironmentOrchestrator(pat)
        
        # Execute the provisioning workflow
        response = orchestrator.provision_environment(request)
        
        logger.info(
            "Environment creation completed",
            extra={
                "environment_name": request.environment_name,
                "status": response.status.value,
                "successful": response.successful,
                "failed": response.failed
            }
        )
        
        return response
        
    except AzureDevOpsError as e:
        # Azure DevOps errors should be returned as part of the response
        # rather than raising HTTP exceptions, but this is a fallback
        # for unexpected cases
        logger.error(
            "Azure DevOps error during environment creation",
            extra={
                "error": str(e),
                "error_code": e.error_code if hasattr(e, 'error_code') else 'UNKNOWN'
            }
        )
        
        raise HTTPException(
            status_code=e.status_code if hasattr(e, 'status_code') else 500,
            detail=e.to_dict() if hasattr(e, 'to_dict') else {
                "error": str(e),
                "error_code": "AZURE_DEVOPS_ERROR"
            }
        )
    
    except Exception as e:
        # Unexpected errors
        logger.error(
            "Unexpected error during environment creation",
            extra={"error": str(e)},
            exc_info=True
        )
        
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "error": "Internal server error",
                "error_code": "INTERNAL_ERROR",
                "details": str(e)
            }
        )
