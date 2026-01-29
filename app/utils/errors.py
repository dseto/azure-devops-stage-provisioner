"""
Error handling utilities for the Azure DevOps Stage Provisioner API.

This module provides centralized error handling and custom exception classes
to ensure consistent error responses throughout the application.
"""
from typing import Optional, Any
from fastapi import HTTPException, status


class AzureDevOpsError(Exception):
    """
    Base exception for Azure DevOps related errors.
    
    This custom exception allows us to distinguish between errors that occur
    when interacting with Azure DevOps versus other types of errors in our application.
    """
    
    def __init__(
        self, 
        message: str, 
        error_code: str = "AZURE_DEVOPS_ERROR",
        status_code: int = 500,
        details: Optional[Any] = None
    ):
        """
        Initialize an Azure DevOps error.
        
        Args:
            message: Human-readable error message
            error_code: Machine-readable error code for client handling
            status_code: HTTP status code to return (default 500)
            details: Additional error details (optional)
        """
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details
        super().__init__(message)
    
    def to_dict(self) -> dict:
        """Convert exception to dictionary for JSON response."""
        response = {
            "error": self.message,
            "error_code": self.error_code
        }
        if self.details:
            response["details"] = self.details
        return response


class PipelineNotFoundError(AzureDevOpsError):
    """Raised when a pipeline cannot be found in Azure DevOps."""
    
    def __init__(self, pipeline_name: str):
        super().__init__(
            message=f"Pipeline '{pipeline_name}' not found in Azure DevOps",
            error_code="PIPELINE_NOT_FOUND",
            status_code=404,
            details=f"Please verify that the pipeline name is correct and that you have access to it"
        )
        self.pipeline_name = pipeline_name


class RepositoryNotFoundError(AzureDevOpsError):
    """Raised when a repository cannot be found in Azure DevOps."""
    
    def __init__(self, repository_name: str):
        super().__init__(
            message=f"Repository '{repository_name}' not found in Azure DevOps",
            error_code="REPOSITORY_NOT_FOUND",
            status_code=404,
            details=f"The repository may have been deleted or you may not have access to it"
        )
        self.repository_name = repository_name


class BranchNotFoundError(AzureDevOpsError):
    """Raised when a required branch cannot be found."""
    
    def __init__(self, branch_name: str, repository_name: str):
        super().__init__(
            message=f"Branch '{branch_name}' not found in repository '{repository_name}'",
            error_code="BASE_BRANCH_NOT_FOUND",
            status_code=404,
            details=f"Neither 'main' nor 'master' branch found to create branch from"
        )
        self.branch_name = branch_name
        self.repository_name = repository_name


class StageAlreadyExistsError(AzureDevOpsError):
    """
    Raised when a stage already exists and mode is 'fail_if_exists'.
    
    This is not necessarily an error in other modes (ensure, replace),
    but when the user explicitly wants to fail on existing stages,
    we raise this exception.
    """
    
    def __init__(self, stage_name: str, pipeline_name: str):
        super().__init__(
            message=f"Stage '{stage_name}' already exists in pipeline '{pipeline_name}'",
            error_code="STAGE_ALREADY_EXISTS",
            status_code=409,  # Conflict
            details=f"Use mode='ensure' to skip existing stages or mode='replace' to overwrite"
        )
        self.stage_name = stage_name
        self.pipeline_name = pipeline_name


class DevStageNotFoundError(AzureDevOpsError):
    """
    Raised when the DEV stage cannot be found to clone from.
    
    The DEV stage is required as a template for creating new squad stages,
    so if it doesn't exist, we cannot proceed.
    """
    
    def __init__(self, pipeline_name: str):
        super().__init__(
            message=f"DEV stage not found in pipeline '{pipeline_name}'",
            error_code="DEV_STAGE_NOT_FOUND",
            status_code=404,
            details=f"A DEV stage must exist in the pipeline to serve as a template for new stages"
        )
        self.pipeline_name = pipeline_name


class VariableGroupNotFoundError(AzureDevOpsError):
    """Raised when a required Variable Group cannot be found."""
    
    def __init__(self, group_name: str):
        super().__init__(
            message=f"Variable Group '{group_name}' not found",
            error_code="VARIABLE_GROUP_NOT_FOUND",
            status_code=404,
            details=f"The DEV Variable Group must exist to copy variables from"
        )
        self.group_name = group_name


class PermissionDeniedError(AzureDevOpsError):
    """Raised when the PAT doesn't have sufficient permissions."""
    
    def __init__(self, operation: str, details: Optional[str] = None):
        message = f"Permission denied for operation: {operation}"
        super().__init__(
            message=message,
            error_code="PERMISSION_DENIED",
            status_code=403,
            details=details or "Please ensure your PAT has the required permissions: Build (Read & Execute), Release (Read, Write & Execute), Code (Read, Write & Manage)"
        )
        self.operation = operation


def handle_azure_devops_response(response, operation: str = "API call"):
    """
    Handle responses from Azure DevOps API and raise appropriate exceptions.
    
    This helper function checks the HTTP status code from Azure DevOps API
    responses and raises appropriate exceptions for error cases.
    
    Args:
        response: The httpx.Response object from Azure DevOps API
        operation: Description of the operation (for error messages)
        
    Raises:
        PermissionDeniedError: For 401/403 status codes
        AzureDevOpsError: For other error status codes
    """
    if response.status_code == 401:
        raise PermissionDeniedError(
            operation=operation,
            details="Invalid or expired Personal Access Token"
        )
    
    if response.status_code == 403:
        raise PermissionDeniedError(
            operation=operation,
            details="PAT does not have sufficient permissions for this operation"
        )
    
    if response.status_code == 404:
        # 404 errors need context-specific handling, so we just raise a generic error
        # The calling code should catch this and re-raise with more specific information
        raise AzureDevOpsError(
            message=f"Resource not found during {operation}",
            error_code="RESOURCE_NOT_FOUND",
            status_code=404,
            details=response.text
        )
    
    if response.status_code >= 400:
        error_message = f"Azure DevOps API error during {operation}"
        try:
            error_detail = response.json()
            if "message" in error_detail:
                error_message = error_detail["message"]
        except:
            error_message = response.text or error_message
        
        raise AzureDevOpsError(
            message=error_message,
            error_code="AZURE_DEVOPS_ERROR",
            status_code=response.status_code,
            details=response.text
        )
