"""
Orchestrator service for environment provisioning.

This module coordinates the various services (branch, variable group, release)
to provision complete squad environments. It handles the overall workflow and
error handling for processing multiple pipelines.
"""
from typing import List
from datetime import datetime
from app.services.azure_devops import AzureDevOpsClient
from app.services.branch import BranchService
from app.services.variable_group import VariableGroupService
from app.services.release import ReleaseService
from app.models.requests import CreateEnvironmentRequest, Mode
from app.models.responses import (
    EnvironmentResponse,
    PipelineResult,
    PipelineStatus,
    Status,
    VariableGroupInfo,
    AlreadyExistedFlags,
    ErrorCode
)
from app.utils.errors import AzureDevOpsError
from app.utils.logging import get_logger
from app.config import get_settings

logger = get_logger(__name__)


class EnvironmentOrchestrator:
    """
    Orchestrates the provisioning of squad environments across multiple pipelines.
    
    This service brings together all the individual services (branch, variable group,
    release) to execute the complete workflow for creating a squad environment.
    It handles errors gracefully, ensuring that failures in one pipeline don't
    prevent processing of others.
    """
    
    def __init__(self, pat: str):
        """
        Initialize the orchestrator with necessary services.
        
        Args:
            pat: Personal Access Token for Azure DevOps authentication
        """
        self.settings = get_settings()
        self.client = AzureDevOpsClient(pat)
        self.branch_service = BranchService(self.client)
        self.variable_group_service = VariableGroupService(
            self.client, 
            self.settings.azure_devops_project
        )
        self.release_service = ReleaseService(self.client)
    
    def process_pipeline(
        self,
        pipeline_name: str,
        environment_name: str,
        branch_name: str,
        variable_group_id: int,
        missing_secrets: List[str],
        mode: Mode
    ) -> PipelineResult:
        """
        Process a single pipeline to provision the squad environment.
        
        This method executes the following steps:
        1. Create/ensure branch exists
        2. Provision stage in Release pipeline
        
        Note: Variable Group is shared across all pipelines and is created
        separately before processing individual pipelines.
        
        Args:
            pipeline_name: Name of the pipeline to process
            environment_name: Name of the environment/stage
            branch_name: Name of the branch to create/use
            variable_group_id: ID of the Variable Group to link
            missing_secrets: List of secret variable names that need manual filling
            mode: Idempotency mode for this pipeline
            
        Returns:
            PipelineResult with the outcome of processing
        """
        logger.info(
            f"Processing pipeline",
            extra={
                "pipeline": pipeline_name,
                "environment": environment_name,
                "branch": branch_name,
                "mode": mode.value
            }
        )
        
        # Assume repository name matches pipeline name (common convention)
        # This can be customized if needed
        repository_name = pipeline_name
        
        already_existed = AlreadyExistedFlags()
        errors = []
        
        try:
            # Step 1: Ensure branch exists
            logger.info(
                f"Ensuring branch exists",
                extra={"repository": repository_name, "branch": branch_name}
            )
            
            branch_created, repo_id = self.branch_service.ensure_branch(
                repository_name=repository_name,
                branch_name=branch_name
            )
            
            already_existed.branch = not branch_created
            
            logger.info(
                f"Branch {'created' if branch_created else 'already exists'}",
                extra={"branch": branch_name, "repository": repository_name}
            )
            
            # Step 2: Provision stage in Release pipeline
            logger.info(
                f"Provisioning stage in Release pipeline",
                extra={"pipeline": pipeline_name, "stage": environment_name}
            )
            
            updated_definition, stage_created = self.release_service.provision_stage(
                pipeline_name=pipeline_name,
                stage_name=environment_name,
                branch_name=branch_name,
                variable_group_id=variable_group_id,
                mode=mode
            )
            
            already_existed.stage = not stage_created
            
            logger.info(
                f"Stage {'created' if stage_created else 'already exists'}",
                extra={"stage": environment_name, "pipeline": pipeline_name}
            )
            
            # Success!
            return PipelineResult(
                pipeline=pipeline_name,
                repository=repository_name,
                status=PipelineStatus.SUCCESS,
                branch_created=branch_created,
                branch_already_exists=not branch_created,
                branch_name=branch_name,
                stage_added=stage_created,
                stage_name=environment_name,
                effective_mode=mode.value,
                already_existed=already_existed,
                missing_secrets=missing_secrets if missing_secrets else None,
                errors=[]
            )
            
        except AzureDevOpsError as e:
            # Catch and log Azure DevOps errors, but return a failed result
            # rather than raising, so we can continue with other pipelines
            logger.error(
                f"Error processing pipeline",
                extra={
                    "pipeline": pipeline_name,
                    "error": str(e),
                    "error_code": e.error_code if hasattr(e, 'error_code') else 'UNKNOWN'
                }
            )
            
            return PipelineResult(
                pipeline=pipeline_name,
                repository=repository_name,
                status=PipelineStatus.FAILED,
                error=str(e),
                error_code=e.error_code if hasattr(e, 'error_code') else ErrorCode.AZURE_DEVOPS_ERROR,
                errors=[str(e)],
                effective_mode=mode.value,
                already_existed=already_existed
            )
            
        except Exception as e:
            # Catch any other unexpected errors
            logger.error(
                f"Unexpected error processing pipeline",
                extra={"pipeline": pipeline_name, "error": str(e)},
                exc_info=True
            )
            
            return PipelineResult(
                pipeline=pipeline_name,
                repository=repository_name,
                status=PipelineStatus.FAILED,
                error=f"Unexpected error: {str(e)}",
                error_code=ErrorCode.INTERNAL_ERROR,
                errors=[str(e)],
                effective_mode=mode.value,
                already_existed=already_existed
            )
    
    def provision_environment(
        self, 
        request: CreateEnvironmentRequest
    ) -> EnvironmentResponse:
        """
        Provision a complete squad environment across multiple pipelines.
        
        This is the main entry point for environment provisioning. It:
        1. Creates/ensures the shared Variable Group exists
        2. Processes each pipeline individually
        3. Aggregates results and determines overall status
        
        The operation is designed to be as resilient as possible - failures
        in individual pipelines are isolated and reported, but don't prevent
        processing of other pipelines.
        
        Args:
            request: Environment provisioning request
            
        Returns:
            Complete response with results for all pipelines
        """
        logger.info(
            f"Starting environment provisioning",
            extra={
                "environment": request.environment_name,
                "branch": request.branch_name,
                "pipeline_count": len(request.pipelines)
            }
        )
        
        results: List[PipelineResult] = []
        variable_group_info = None
        
        # Step 1: Create/ensure Variable Group
        # Variable Groups are shared across all pipelines for a squad
        # We use the first pipeline to derive the Variable Group names
        try:
            logger.info(f"Ensuring Variable Group exists")
            
            vg_data, missing_secrets, vg_created = (
                self.variable_group_service.ensure_squad_variable_group(
                    pipeline_name=request.pipelines[0],
                    environment_name=request.environment_name
                )
            )
            
            variable_group_id = vg_data['id']
            
            # Derive the VG names for response
            dev_vg_name, squad_vg_name = (
                self.variable_group_service.derive_variable_group_names(
                    request.pipelines[0],
                    request.environment_name
                )
            )
            
            variable_group_info = VariableGroupInfo(
                name=squad_vg_name,
                created=vg_created,
                copied_from=dev_vg_name if vg_created else None,
                missing_secrets=missing_secrets
            )
            
            logger.info(
                f"Variable Group {'created' if vg_created else 'already exists'}",
                extra={
                    "variable_group": squad_vg_name,
                    "missing_secrets_count": len(missing_secrets)
                }
            )
            
        except AzureDevOpsError as e:
            # If Variable Group creation fails, we can't proceed with any pipelines
            logger.error(
                f"Failed to create/ensure Variable Group",
                extra={"error": str(e)}
            )
            
            # Return a failed response for all pipelines
            for pipeline_name in request.pipelines:
                mode = request.get_effective_mode(pipeline_name)
                results.append(
                    PipelineResult(
                        pipeline=pipeline_name,
                        repository=pipeline_name,
                        status=PipelineStatus.FAILED,
                        error=f"Variable Group creation failed: {str(e)}",
                        error_code=ErrorCode.VARIABLE_GROUP_CREATION_FAILED,
                        errors=[str(e)],
                        effective_mode=mode.value
                    )
                )
            
            return EnvironmentResponse(
                environment_name=request.environment_name,
                branch_name=request.branch_name,
                status=Status.FAILED,
                total_pipelines=len(request.pipelines),
                successful=0,
                failed=len(request.pipelines),
                variable_group=None,
                results=results,
                created_at=datetime.utcnow()
            )
        
        # Step 2: Process each pipeline
        for pipeline_name in request.pipelines:
            mode = request.get_effective_mode(pipeline_name)
            
            result = self.process_pipeline(
                pipeline_name=pipeline_name,
                environment_name=request.environment_name,
                branch_name=request.branch_name,
                variable_group_id=variable_group_id,
                missing_secrets=missing_secrets,
                mode=mode
            )
            
            results.append(result)
        
        # Step 3: Aggregate results and determine overall status
        successful_count = sum(1 for r in results if r.status == PipelineStatus.SUCCESS)
        failed_count = sum(1 for r in results if r.status == PipelineStatus.FAILED)
        
        if failed_count == 0:
            overall_status = Status.SUCCESS
        elif successful_count == 0:
            overall_status = Status.FAILED
        else:
            overall_status = Status.PARTIAL_SUCCESS
        
        logger.info(
            f"Environment provisioning completed",
            extra={
                "environment": request.environment_name,
                "status": overall_status.value,
                "successful": successful_count,
                "failed": failed_count
            }
        )
        
        return EnvironmentResponse(
            environment_name=request.environment_name,
            branch_name=request.branch_name,
            status=overall_status,
            total_pipelines=len(request.pipelines),
            successful=successful_count,
            failed=failed_count,
            variable_group=variable_group_info,
            results=results,
            created_at=datetime.utcnow()
        )
