"""
Response models for the Azure DevOps Stage Provisioner API.

These Pydantic models define the structure of API responses,
ensuring consistent and well-documented outputs.
"""
from typing import Optional, Union
from datetime import datetime
from enum import Enum
from pydantic import BaseModel, Field


class Status(str, Enum):
    """Overall operation status."""
    SUCCESS = "success"
    PARTIAL_SUCCESS = "partial_success"
    FAILED = "failed"


class PipelineStatus(str, Enum):
    """Status for individual pipeline processing."""
    SUCCESS = "success"
    FAILED = "failed"


class ErrorCode(str, Enum):
    """Standardized error codes for API responses."""
    # Validation errors
    VALIDATION_ERROR = "VALIDATION_ERROR"
    
    # Authentication/Authorization errors
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    
    # Resource not found errors
    PIPELINE_NOT_FOUND = "PIPELINE_NOT_FOUND"
    REPOSITORY_NOT_FOUND = "REPOSITORY_NOT_FOUND"
    BASE_BRANCH_NOT_FOUND = "BASE_BRANCH_NOT_FOUND"
    DEV_STAGE_NOT_FOUND = "DEV_STAGE_NOT_FOUND"
    VARIABLE_GROUP_NOT_FOUND = "VARIABLE_GROUP_NOT_FOUND"
    
    # Resource conflict errors
    STAGE_ALREADY_EXISTS = "STAGE_ALREADY_EXISTS"
    
    # Operation errors
    STAGE_CLONE_FAILED = "STAGE_CLONE_FAILED"
    BRANCH_CREATION_FAILED = "BRANCH_CREATION_FAILED"
    VARIABLE_GROUP_CREATION_FAILED = "VARIABLE_GROUP_CREATION_FAILED"
    RELEASE_UPDATE_FAILED = "RELEASE_UPDATE_FAILED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    
    # Internal errors
    INTERNAL_ERROR = "INTERNAL_ERROR"
    AZURE_DEVOPS_ERROR = "AZURE_DEVOPS_ERROR"


class AlreadyExistedFlags(BaseModel):
    """
    Flags indicating whether resources already existed before processing.
    
    These flags help track what was created versus what was reused,
    useful for idempotent operations and auditing.
    """
    stage: Optional[bool] = Field(None, description="True if stage already existed")
    branch: Optional[bool] = Field(None, description="True if branch already existed")
    variable_group: Optional[bool] = Field(None, description="True if variable group already existed")


class VariableGroupInfo(BaseModel):
    """
    Information about the Variable Group created or reused for the squad.
    
    This is shared across all pipelines for a given squad, as Variable Groups
    are scoped at the project level, not the pipeline level.
    """
    name: str = Field(..., description="Name of the Variable Group (e.g., VG-FINANCEIRO-PAGAMENTOS.SQUADAUTO)")
    created: bool = Field(..., description="True if created in this operation, False if already existed")
    copied_from: Optional[str] = Field(None, description="Name of the source DEV Variable Group")
    missing_secrets: list[str] = Field(
        default_factory=list,
        description="List of secret variable keys that must be filled manually (values not returned by API)"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "name": "VG-FINANCEIRO-PAGAMENTOS.SQUADAUTO",
                "created": True,
                "copied_from": "VG-FINANCEIRO-PAGAMENTOS.DEV",
                "missing_secrets": ["DB_PASSWORD", "CLIENT_SECRET"]
            }
        }


class PipelineResult(BaseModel):
    """
    Result of processing a single pipeline.
    
    Each pipeline is processed independently, and this model captures
    the outcome including success/failure, what was created/reused,
    and any errors encountered.
    """
    pipeline: str = Field(..., description="Name of the pipeline processed")
    repository: str = Field(..., description="Name of the repository (typically matches pipeline name)")
    status: PipelineStatus = Field(..., description="Success or failed status for this pipeline")
    
    # Branch information
    branch_created: Optional[bool] = Field(None, description="True if branch was created (False if already existed)")
    branch_already_exists: Optional[bool] = Field(None, description="True if branch already existed before operation")
    branch_name: Optional[str] = Field(None, description="Name of the branch created/reused")
    
    # Stage information
    stage_added: Optional[bool] = Field(None, description="True if stage was successfully added to pipeline")
    stage_name: Optional[str] = Field(None, description="Name of the stage added/updated")
    
    # Error information (only present if status=failed)
    error: Optional[str] = Field(None, description="Human-readable error message")
    error_code: Optional[ErrorCode] = Field(None, description="Machine-readable error code")
    errors: list[str] = Field(default_factory=list, description="Additional error messages")
    
    # Operational metadata
    effective_mode: Optional[str] = Field(None, description="The idempotency mode used for this pipeline")
    already_existed: Optional[AlreadyExistedFlags] = Field(None, description="Flags for pre-existing resources")
    missing_secrets: Optional[list[str]] = Field(
        None, 
        description="Convenience copy of variable_group.missing_secrets (if any)"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "pipeline": "FINANCEIRO.PAGAMENTOS.API.APP-5855",
                "repository": "FINANCEIRO.PAGAMENTOS.API.APP-5855",
                "status": "success",
                "branch_created": True,
                "branch_name": "feature/squad-auto",
                "stage_added": True,
                "stage_name": "SquadAuto",
                "effective_mode": "ensure",
                "errors": []
            }
        }


class EnvironmentResponse(BaseModel):
    """
    Complete response for environment provisioning operation.
    
    This is the top-level response that includes overall status,
    Variable Group information (shared across pipelines), and
    detailed results for each pipeline.
    """
    environment_name: str = Field(..., description="Name of the environment that was provisioned")
    branch_name: str = Field(..., description="Name of the branch created/reused")
    
    status: Status = Field(
        ..., 
        description="Overall status: success (all ok), partial_success (some failed), failed (all failed)"
    )
    
    total_pipelines: int = Field(..., ge=1, description="Total number of pipelines processed")
    successful: int = Field(..., ge=0, description="Number of pipelines successfully updated")
    failed: int = Field(..., ge=0, description="Number of pipelines that failed")
    
    variable_group: Optional[VariableGroupInfo] = Field(
        None, 
        description="Information about the Variable Group (shared across all pipelines)"
    )
    
    results: list[PipelineResult] = Field(..., description="Detailed results for each pipeline")
    
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Timestamp when the operation completed"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "environment_name": "SquadAuto",
                "branch_name": "feature/squad-auto",
                "status": "success",
                "total_pipelines": 2,
                "successful": 2,
                "failed": 0,
                "variable_group": {
                    "name": "VG-FINANCEIRO-PAGAMENTOS.SQUADAUTO",
                    "created": True,
                    "copied_from": "VG-FINANCEIRO-PAGAMENTOS.DEV",
                    "missing_secrets": ["DB_PASSWORD"]
                },
                "results": [
                    {
                        "pipeline": "FINANCEIRO.PAGAMENTOS.API.APP-5855",
                        "repository": "FINANCEIRO.PAGAMENTOS.API.APP-5855",
                        "status": "success",
                        "branch_created": True,
                        "stage_added": True,
                        "stage_name": "SquadAuto"
                    }
                ],
                "created_at": "2026-01-29T10:30:00Z"
            }
        }


class ErrorDetail(BaseModel):
    """Details for a specific validation error."""
    field: str = Field(..., description="Field name that failed validation")
    message: str = Field(..., description="Error message for this field")


class ErrorResponse(BaseModel):
    """
    Standard error response structure.
    
    Used for HTTP error responses (400, 401, 403, 500) to provide
    consistent error information to API clients.
    """
    error: str = Field(..., description="Human-readable error message")
    error_code: str = Field(..., description="Machine-readable error code")
    details: Optional[Union[str, list[ErrorDetail]]] = Field(
        None, 
        description="Additional error details (string or list of field-specific errors)"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "error": "Validation failed",
                "error_code": "VALIDATION_ERROR",
                "details": [
                    {
                        "field": "environment_name",
                        "message": "Environment name can only contain letters, numbers, hyphens and underscores"
                    }
                ]
            }
        }


class HealthStatus(str, Enum):
    """Health check status values."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


class AzureDevOpsConnectionStatus(str, Enum):
    """Azure DevOps connection status values."""
    OK = "ok"
    ERROR = "error"


class HealthResponse(BaseModel):
    """
    Health check response.
    
    Provides information about API health and connectivity to Azure DevOps.
    """
    status: HealthStatus = Field(..., description="Overall API health status")
    version: str = Field(..., description="API version")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="Current server timestamp")
    azure_devops_connection: Optional[AzureDevOpsConnectionStatus] = Field(
        None, 
        description="Status of connection to Azure DevOps"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "status": "healthy",
                "version": "1.0.0",
                "timestamp": "2026-01-29T10:30:00Z",
                "azure_devops_connection": "ok"
            }
        }
