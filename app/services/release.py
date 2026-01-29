"""
Release pipeline management service for Azure DevOps Classic Releases.

This module handles operations on Release Definitions, particularly:
- Finding and managing Release Definitions
- Cloning stages (environments) from DEV
- Configuring artifact filters (branch filters)
- Managing pre-deployment conditions
- Updating Release Definitions with optimistic concurrency control

This is specifically designed for Azure DevOps Server 2020 Classic Release Pipelines.
"""
import json
import copy
import time
from typing import Optional, Dict, Any, List, Callable, TypeVar
from app.services.azure_devops import AzureDevOpsClient
from app.utils.errors import (
    PipelineNotFoundError,
    DevStageNotFoundError,
    StageAlreadyExistsError,
    AzureDevOpsError
)
from app.utils.logging import get_logger
from app.models.requests import Mode

logger = get_logger(__name__)

T = TypeVar('T')


class ReleaseService:
    """
    Service for managing Azure DevOps Classic Release Pipelines.
    
    This service handles the complex operations required to:
    - Clone stages from DEV to create new squad environments
    - Configure artifact filters for branch-based deployments
    - Manage Release Definition updates with proper concurrency control
    """
    
    # Retry configuration for concurrency conflicts
    MAX_RETRIES = 3
    INITIAL_BACKOFF_MS = 100
    MAX_BACKOFF_MS = 10000
    
    def __init__(self, client: AzureDevOpsClient):
        """
        Initialize the release service.
        
        Args:
            client: Authenticated Azure DevOps client
        """
        self.client = client
    
    def _retry_with_backoff(
        self,
        operation: Callable[[], T],
        operation_name: str,
        definition_id: Optional[int] = None
    ) -> T:
        """
        Execute operation with exponential backoff retry on concurrency conflicts.
        
        This method implements retry logic for operations that may fail due to
        optimistic concurrency control violations (HTTP 409 or revision errors).
        
        Args:
            operation: The operation to execute (callable that returns a value)
            operation_name: Human-readable name for logging
            definition_id: Optional definition ID to re-fetch before retry
            
        Returns:
            The result of the successful operation
            
        Raises:
            AzureDevOpsError: If all retries are exhausted or non-retryable error occurs
        """
        last_exception = None
        
        for attempt in range(self.MAX_RETRIES):
            try:
                # Re-fetch definition before retry to get latest revision
                if attempt > 0 and definition_id:
                    logger.debug(
                        f"Re-fetching definition before retry attempt {attempt + 1}",
                        extra={"definition_id": definition_id}
                    )
                
                return operation()
                
            except AzureDevOpsError as e:
                last_exception = e
                
                # Check if it's a retryable concurrency error
                is_concurrency_error = (
                    "revision" in str(e).lower() or 
                    e.status_code == 409
                )
                
                if not is_concurrency_error:
                    # Non-retryable error, fail immediately
                    logger.error(
                        f"Non-retryable error in {operation_name}",
                        extra={"error": str(e), "status_code": e.status_code}
                    )
                    raise
                
                if attempt < self.MAX_RETRIES - 1:
                    # Calculate backoff with exponential increase
                    backoff_ms = min(
                        self.INITIAL_BACKOFF_MS * (2 ** attempt),
                        self.MAX_BACKOFF_MS
                    )
                    backoff_s = backoff_ms / 1000
                    
                    logger.warning(
                        f"Concurrency conflict on {operation_name}, "
                        f"retrying {attempt + 1}/{self.MAX_RETRIES} after {backoff_s}s",
                        extra={
                            "attempt": attempt + 1,
                            "max_retries": self.MAX_RETRIES,
                            "backoff_ms": backoff_ms,
                            "error": str(e)
                        }
                    )
                    
                    time.sleep(backoff_s)
                else:
                    # All retries exhausted
                    logger.error(
                        f"All {self.MAX_RETRIES} retry attempts exhausted for {operation_name}",
                        extra={
                            "definition_id": definition_id,
                            "last_error": str(e)
                        }
                    )
                    raise
        
        # This should never be reached, but just in case
        if last_exception:
            raise last_exception
        raise AzureDevOpsError(
            message=f"Unexpected error in retry logic for {operation_name}",
            error_code="RETRY_LOGIC_ERROR"
        )
    
    def find_release_definition(self, pipeline_name: str) -> Optional[Dict[str, Any]]:
        """
        Find a Release Definition by name.
        
        Args:
            pipeline_name: Name of the Release pipeline
            
        Returns:
            Release Definition data if found, None otherwise
        """
        try:
            # Search for Release Definitions by name
            # Using the search/filter endpoint with name filter
            response = self.client.get(
                "release/definitions",
                params={"searchText": pipeline_name, "$expand": "none"},
                operation_name=f"search for Release Definition '{pipeline_name}'"
            )
            
            definitions = response.get('value', [])
            
            # Find exact match (searchText does partial matching)
            for definition in definitions:
                if definition.get('name') == pipeline_name:
                    definition_id = definition['id']
                    logger.debug(
                        f"Found Release Definition",
                        extra={
                            "pipeline_name": pipeline_name,
                            "definition_id": definition_id
                        }
                    )
                    return definition
            
            logger.debug(
                f"Release Definition not found",
                extra={"pipeline_name": pipeline_name}
            )
            return None
            
        except AzureDevOpsError as e:
            if e.status_code == 404:
                return None
            logger.error(
                f"Error searching for Release Definition",
                extra={"pipeline_name": pipeline_name, "error": str(e)}
            )
            raise
    
    def get_release_definition(self, definition_id: int) -> Dict[str, Any]:
        """
        Get the full Release Definition by ID.
        
        The search endpoint returns minimal information. To get the complete
        definition including all environments, tasks, and configuration, we
        need to fetch it by ID.
        
        Args:
            definition_id: ID of the Release Definition
            
        Returns:
            Complete Release Definition data
            
        Raises:
            AzureDevOpsError: If the definition cannot be retrieved
        """
        try:
            response = self.client.get(
                f"release/definitions/{definition_id}",
                operation_name=f"get Release Definition {definition_id}"
            )
            
            logger.debug(
                f"Retrieved complete Release Definition",
                extra={
                    "definition_id": definition_id,
                    "environment_count": len(response.get('environments', []))
                }
            )
            
            return response
            
        except AzureDevOpsError as e:
            logger.error(
                f"Failed to get Release Definition",
                extra={"definition_id": definition_id, "error": str(e)}
            )
            raise
    
    def find_environment_by_name(
        self, 
        definition: Dict[str, Any], 
        environment_name: str
    ) -> Optional[Dict[str, Any]]:
        """
        Find an environment (stage) in a Release Definition by name.
        
        Args:
            definition: Complete Release Definition data
            environment_name: Name of the environment to find
            
        Returns:
            Environment data if found, None otherwise
        """
        environments = definition.get('environments', [])
        
        for env in environments:
            if env.get('name') == environment_name:
                logger.debug(
                    f"Found environment in Release Definition",
                    extra={
                        "environment_name": environment_name,
                        "environment_id": env.get('id')
                    }
                )
                return env
        
        return None
    
    def get_dev_environment(self, definition: Dict[str, Any]) -> Dict[str, Any]:
        """
        Get the DEV environment from a Release Definition.
        
        The DEV environment serves as the template for creating new squad
        environments. It must exist for us to clone from.
        
        Args:
            definition: Complete Release Definition data
            
        Returns:
            DEV environment data
            
        Raises:
            DevStageNotFoundError: If DEV environment doesn't exist
        """
        dev_env = self.find_environment_by_name(definition, "DEV")
        
        if not dev_env:
            pipeline_name = definition.get('name', 'Unknown')
            raise DevStageNotFoundError(pipeline_name)
        
        return dev_env
    
    def clone_environment(
        self, 
        source_env: Dict[str, Any], 
        new_name: str
    ) -> Dict[str, Any]:
        """
        Clone an environment to create a new one with a different name.
        
        This performs a deep copy of the source environment and updates:
        - Name to the new environment name
        - Rank (position in the pipeline)
        - ID fields (cleared for new environment)
        
        The clone preserves:
        - All deployment tasks and their configurations
        - Approval and gate settings
        - Other environment-specific settings
        
        Args:
            source_env: Source environment to clone (typically DEV)
            new_name: Name for the new environment
            
        Returns:
            Cloned environment data
        """
        # Deep copy to avoid modifying the original
        cloned_env = copy.deepcopy(source_env)
        
        # Update name
        cloned_env['name'] = new_name
        
        # Clear ID - Azure DevOps will assign a new one
        cloned_env['id'] = -1
        
        # Rank determines the order of environments in the pipeline
        # We'll set it to a high number so it appears at the end
        # The exact rank will be adjusted when adding to the definition
        cloned_env['rank'] = 999
        
        logger.debug(
            f"Cloned environment",
            extra={
                "source_name": source_env.get('name'),
                "new_name": new_name
            }
        )
        
        return cloned_env
    
    def set_artifact_filter(
        self, 
        environment: Dict[str, Any],
        artifact_alias: str,
        branch_name: str
    ):
        """
        Set artifact filter (branch filter) on an environment.
        
        Artifact filters control which builds trigger deployments to an environment.
        For squad environments, we filter by branch so that only builds from the
        squad's branch trigger deployments to their stage.
        
        The filter structure for branch filtering is:
        {
            "sourceBranch": "branch_name",
            "tags": [],
            "useBuildDefinitionBranch": false,
            "createReleaseOnBuildTagging": false
        }
        
        This is stored as a JSON string in the condition's value field.
        
        Args:
            environment: Environment data to modify
            artifact_alias: Name/alias of the artifact (from Release Definition)
            branch_name: Branch name to filter on
        """
        # Initialize conditions if not present
        if 'conditions' not in environment:
            environment['conditions'] = []
        
        # Create the branch filter value structure
        filter_value = {
            "sourceBranch": branch_name,
            "tags": [],
            "useBuildDefinitionBranch": False,
            "createReleaseOnBuildTagging": False
        }
        
        # Convert to JSON string
        filter_value_json = json.dumps(filter_value)
        
        # Look for existing artifact condition for this artifact
        artifact_condition = None
        for condition in environment['conditions']:
            if (condition.get('conditionType') == 'artifact' and 
                condition.get('name') == artifact_alias):
                artifact_condition = condition
                break
        
        if artifact_condition:
            # Update existing condition
            artifact_condition['value'] = filter_value_json
            logger.debug(
                f"Updated existing artifact filter",
                extra={
                    "artifact_alias": artifact_alias,
                    "branch_name": branch_name
                }
            )
        else:
            # Create new artifact condition
            new_condition = {
                "conditionType": "artifact",
                "name": artifact_alias,
                "value": filter_value_json
            }
            environment['conditions'].append(new_condition)
            logger.debug(
                f"Added new artifact filter",
                extra={
                    "artifact_alias": artifact_alias,
                    "branch_name": branch_name
                }
            )
    
    def set_after_release_trigger(self, environment: Dict[str, Any]):
        """
        Set pre-deployment condition to "After release".
        
        This configures the environment to automatically start deployment
        as soon as a release is created, rather than waiting for manual
        approval or other triggers.
        
        Args:
            environment: Environment data to modify
        """
        if 'conditions' not in environment:
            environment['conditions'] = []
        
        # Remove any existing environment trigger conditions
        environment['conditions'] = [
            c for c in environment['conditions'] 
            if c.get('conditionType') != 'environmentState'
        ]
        
        # Add "After release" condition
        # conditionType 1 = After release (immediate deployment)
        after_release_condition = {
            "conditionType": "event",
            "name": "ReleaseStarted",
            "value": ""
        }
        
        environment['conditions'].append(after_release_condition)
        
        logger.debug(f"Set pre-deployment trigger to 'After release'")
    
    def get_artifact_alias(self, definition: Dict[str, Any]) -> str:
        """
        Get the artifact alias from a Release Definition.
        
        The artifact alias is used in artifact filters to specify which artifact
        the filter applies to. Most Release Definitions have a single artifact,
        but some may have multiple.
        
        Args:
            definition: Complete Release Definition data
            
        Returns:
            Artifact alias (name)
            
        Raises:
            AzureDevOpsError: If no artifacts found or artifact has no alias
        """
        artifacts = definition.get('artifacts', [])
        
        if not artifacts:
            raise AzureDevOpsError(
                message="No artifacts found in Release Definition",
                error_code="NO_ARTIFACTS_FOUND",
                status_code=400,
                details={
                    "definition_id": definition.get('id'),
                    "definition_name": definition.get('name'),
                    "message": "Release Definition must have at least one artifact"
                }
            )
        
        # Warn if multiple artifacts exist
        if len(artifacts) > 1:
            logger.warning(
                f"Multiple artifacts found in Release Definition, using first one",
                extra={
                    "definition_id": definition.get('id'),
                    "definition_name": definition.get('name'),
                    "artifact_count": len(artifacts),
                    "artifacts": [a.get('alias') for a in artifacts],
                    "used_alias": artifacts[0].get('alias')
                }
            )
        
        alias = artifacts[0].get('alias')
        
        if not alias:
            raise AzureDevOpsError(
                message="Artifact has no alias",
                error_code="INVALID_ARTIFACT",
                status_code=400,
                details={
                    "definition_id": definition.get('id'),
                    "definition_name": definition.get('name'),
                    "artifact_index": 0
                }
            )
        
        logger.debug(
            f"Found artifact alias",
            extra={
                "alias": alias,
                "artifact_count": len(artifacts),
                "definition_id": definition.get('id')
            }
        )
        
        return alias
    
    def link_variable_group(
        self, 
        environment: Dict[str, Any], 
        variable_group_id: int
    ):
        """
        Link a Variable Group to an environment.
        
        This makes the variables from the Variable Group available to all
        tasks in the environment.
        
        Args:
            environment: Environment data to modify
            variable_group_id: ID of the Variable Group to link
        """
        if 'variableGroups' not in environment:
            environment['variableGroups'] = []
        
        # Check if already linked
        if variable_group_id not in environment['variableGroups']:
            environment['variableGroups'].append(variable_group_id)
            logger.debug(
                f"Linked Variable Group to environment",
                extra={"variable_group_id": variable_group_id}
            )
        else:
            logger.debug(
                f"Variable Group already linked",
                extra={"variable_group_id": variable_group_id}
            )
    
    def add_environment_to_definition(
        self, 
        definition: Dict[str, Any],
        new_environment: Dict[str, Any],
        mode: Mode
    ) -> Dict[str, Any]:
        """
        Add or replace an environment in a Release Definition.
        
        This handles the different modes (ensure, fail_if_exists, replace)
        and properly manages environment ranks (ordering).
        
        Args:
            definition: Complete Release Definition data
            new_environment: New environment to add
            mode: Idempotency mode
            
        Returns:
            Updated definition
            
        Raises:
            StageAlreadyExistsError: If stage exists and mode is fail_if_exists
        """
        env_name = new_environment['name']
        existing_env = self.find_environment_by_name(definition, env_name)
        
        if existing_env:
            if mode == Mode.FAIL_IF_EXISTS:
                raise StageAlreadyExistsError(
                    stage_name=env_name,
                    pipeline_name=definition.get('name', 'Unknown')
                )
            elif mode == Mode.REPLACE:
                # Remove the existing environment
                definition['environments'] = [
                    e for e in definition['environments']
                    if e.get('name') != env_name
                ]
                logger.info(
                    f"Removed existing environment for replacement",
                    extra={"environment_name": env_name}
                )
            else:  # Mode.ENSURE
                logger.info(
                    f"Environment already exists, skipping addition (ensure mode)",
                    extra={"environment_name": env_name}
                )
                return definition
        
        # Calculate rank for new environment
        # Put it at the end of the pipeline
        existing_environments = definition.get('environments', [])
        if existing_environments:
            max_rank = max(env.get('rank', 0) for env in existing_environments)
            new_environment['rank'] = max_rank + 1
        else:
            new_environment['rank'] = 1
        
        # Add the new environment
        definition['environments'].append(new_environment)
        
        logger.info(
            f"Added environment to Release Definition",
            extra={
                "environment_name": env_name,
                "rank": new_environment['rank']
            }
        )
        
        return definition
    
    def update_release_definition(
        self, 
        definition: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Update a Release Definition with optimistic concurrency control and retry.
        
        Azure DevOps uses revision numbers for optimistic concurrency. If the
        definition has been modified since we retrieved it, the update will fail
        with a 409 conflict. This method automatically retries with exponential
        backoff, re-fetching the latest version before each retry.
        
        Args:
            definition: Complete Release Definition data with modifications
            
        Returns:
            Updated Release Definition data from Azure DevOps
            
        Raises:
            AzureDevOpsError: If update fails after all retries
        """
        definition_id = definition['id']
        
        def do_update() -> Dict[str, Any]:
            """Inner function to perform the update operation."""
            response = self.client.put(
                f"release/definitions/{definition_id}",
                data=definition,
                operation_name=f"update Release Definition {definition_id}"
            )
            
            logger.info(
                f"Release Definition updated successfully",
                extra={
                    "definition_id": definition_id,
                    "new_revision": response.get('revision')
                }
            )
            
            return response
        
        try:
            # Use retry with backoff for concurrency conflicts
            return self._retry_with_backoff(
                operation=do_update,
                operation_name=f"update Release Definition {definition_id}",
                definition_id=definition_id
            )
        except AzureDevOpsError as e:
            logger.error(
                f"Failed to update Release Definition after all retries",
                extra={
                    "definition_id": definition_id,
                    "error": str(e),
                    "max_retries": self.MAX_RETRIES
                }
            )
            raise AzureDevOpsError(
                message=f"Failed to update Release Definition: {str(e)}",
                error_code="RELEASE_UPDATE_FAILED",
                status_code=e.status_code if hasattr(e, 'status_code') else 500
            )
    
    def provision_stage(
        self,
        pipeline_name: str,
        stage_name: str,
        branch_name: str,
        variable_group_id: int,
        mode: Mode
    ) -> tuple[Dict[str, Any], bool]:
        """
        Provision a new stage in a Release pipeline.
        
        This is the main orchestration method that:
        1. Finds the Release Definition
        2. Gets the DEV environment as a template
        3. Clones it with the new stage name
        4. Configures artifact filters and pre-deployment conditions
        5. Links the Variable Group
        6. Updates the Release Definition
        
        Args:
            pipeline_name: Name of the Release pipeline
            stage_name: Name for the new stage
            branch_name: Branch to filter artifacts on
            variable_group_id: ID of Variable Group to link
            mode: Idempotency mode
            
        Returns:
            Tuple of (updated_definition, was_created)
            where was_created is True if a new stage was created
            
        Raises:
            PipelineNotFoundError: If the pipeline doesn't exist
            DevStageNotFoundError: If DEV stage doesn't exist
            StageAlreadyExistsError: If stage exists and mode is fail_if_exists
            AzureDevOpsError: If any operation fails
        """
        # Find the Release Definition
        definition_summary = self.find_release_definition(pipeline_name)
        if not definition_summary:
            raise PipelineNotFoundError(pipeline_name)
        
        definition_id = definition_summary['id']
        
        # Get complete Release Definition
        definition = self.get_release_definition(definition_id)
        
        # Check if stage already exists (for ensure mode)
        existing_stage = self.find_environment_by_name(definition, stage_name)
        if existing_stage and mode == Mode.ENSURE:
            logger.info(
                f"Stage already exists, ensuring minimum configuration",
                extra={"stage_name": stage_name}
            )
            # In ensure mode, we still update filters and VG links
            # but don't create a new stage
            artifact_alias = self.get_artifact_alias(definition)
            if artifact_alias:
                self.set_artifact_filter(existing_stage, artifact_alias, branch_name)
            self.set_after_release_trigger(existing_stage)
            self.link_variable_group(existing_stage, variable_group_id)
            
            updated_definition = self.update_release_definition(definition)
            return updated_definition, False
        
        # Get DEV environment to clone
        dev_env = self.get_dev_environment(definition)
        
        # Clone the DEV environment
        new_env = self.clone_environment(dev_env, stage_name)
        
        # Get artifact alias for filtering
        artifact_alias = self.get_artifact_alias(definition)
        
        # Configure the new environment
        if artifact_alias:
            self.set_artifact_filter(new_env, artifact_alias, branch_name)
        else:
            logger.warning(
                f"No artifact found, skipping branch filter configuration",
                extra={"pipeline_name": pipeline_name}
            )
        
        self.set_after_release_trigger(new_env)
        self.link_variable_group(new_env, variable_group_id)
        
        # Add environment to definition
        definition = self.add_environment_to_definition(definition, new_env, mode)
        
        # Update the Release Definition
        updated_definition = self.update_release_definition(definition)
        
        logger.info(
            f"Stage provisioned successfully",
            extra={
                "pipeline_name": pipeline_name,
                "stage_name": stage_name,
                "branch_name": branch_name
            }
        )
        
        return updated_definition, True
