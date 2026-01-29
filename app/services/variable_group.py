"""
Variable Group management service for Azure DevOps.

This module handles all operations related to Variable Groups, including:
- Finding Variable Groups by name
- Creating new Variable Groups based on templates (DEV)
- Copying variables while handling secret values properly
- Deriving Variable Group names from pipeline naming conventions
"""
from typing import Optional, Dict, Any, List
from app.services.azure_devops import AzureDevOpsClient
from app.utils.errors import VariableGroupNotFoundError, AzureDevOpsError
from app.utils.logging import get_logger

logger = get_logger(__name__)


class VariableGroupService:
    """
    Service for managing Variable Groups in Azure DevOps.
    
    Variable Groups in Azure DevOps store collections of variables that can be
    shared across multiple pipelines. This service handles the creation and
    management of environment-specific Variable Groups for squads.
    """
    
    def __init__(self, client: AzureDevOpsClient, project_name: str):
        """
        Initialize the variable group service.
        
        Args:
            client: Authenticated Azure DevOps client
            project_name: Name of the Azure DevOps project
        """
        self.client = client
        self.project_name = project_name
    
    def derive_variable_group_names(
        self, 
        pipeline_name: str, 
        environment_name: str
    ) -> tuple[str, str]:
        """
        Derive Variable Group names from pipeline and environment names.
        
        Following the naming convention from requirements:
        - Pipeline format: SYSTEM.MODULE.COMPONENT.TYPE-ID
        - DEV VG: VG-{SYSTEM}-{MODULE}.DEV
        - Squad VG: VG-{SYSTEM}-{MODULE}.{ENVIRONMENT}
        
        For example, pipeline "FINANCEIRO.PAGAMENTOS.API.APP-5855" with
        environment "SquadAuto" produces:
        - DEV VG: VG-FINANCEIRO-PAGAMENTOS.DEV
        - Squad VG: VG-FINANCEIRO-PAGAMENTOS.SQUADAUTO
        
        Args:
            pipeline_name: Full pipeline name (e.g., "FINANCEIRO.PAGAMENTOS.API.APP-5855")
            environment_name: Environment/squad name (e.g., "SquadAuto")
            
        Returns:
            Tuple of (dev_vg_name, squad_vg_name)
        """
        parts = pipeline_name.split('.')
        
        if len(parts) < 2:
            logger.warning(
                f"Pipeline name doesn't follow expected pattern, using full name as prefix",
                extra={"pipeline_name": pipeline_name}
            )
            prefix = pipeline_name
        else:
            system = parts[0]
            module = parts[1]
            prefix = f"{system}-{module}"
        
        # Environment name normalized: uppercase, no spaces
        env_normalized = environment_name.upper().replace(" ", "")
        
        dev_vg_name = f"VG-{prefix}.DEV"
        squad_vg_name = f"VG-{prefix}.{env_normalized}"
        
        logger.debug(
            f"Derived Variable Group names",
            extra={
                "pipeline": pipeline_name,
                "environment": environment_name,
                "dev_vg": dev_vg_name,
                "squad_vg": squad_vg_name
            }
        )
        
        return dev_vg_name, squad_vg_name
    
    def find_variable_group(self, group_name: str) -> Optional[Dict[str, Any]]:
        """
        Find a Variable Group by name.
        
        Args:
            group_name: Name of the Variable Group to find
            
        Returns:
            Variable Group data if found, None if not found
        """
        try:
            # Azure DevOps allows filtering Variable Groups by name
            response = self.client.get(
                "distributedtask/variablegroups",
                params={"groupName": group_name},
                operation_name=f"find Variable Group '{group_name}'"
            )
            
            groups = response.get('value', [])
            if groups:
                # Variable Groups are unique by name within a project
                group = groups[0]
                logger.debug(
                    f"Found Variable Group",
                    extra={
                        "group_name": group_name,
                        "group_id": group.get('id'),
                        "variable_count": len(group.get('variables', {}))
                    }
                )
                return group
            
            logger.debug(
                f"Variable Group not found",
                extra={"group_name": group_name}
            )
            return None
            
        except AzureDevOpsError as e:
            if e.status_code == 404:
                return None
            logger.error(
                f"Error searching for Variable Group",
                extra={"group_name": group_name, "error": str(e)}
            )
            raise
    
    def get_variable_group(self, group_name: str) -> Dict[str, Any]:
        """
        Get a Variable Group by name, raising an error if not found.
        
        This is a stricter version of find_variable_group that requires
        the group to exist.
        
        Args:
            group_name: Name of the Variable Group
            
        Returns:
            Variable Group data
            
        Raises:
            VariableGroupNotFoundError: If the group doesn't exist
        """
        group = self.find_variable_group(group_name)
        if not group:
            raise VariableGroupNotFoundError(group_name)
        return group
    
    def copy_variables(
        self, 
        source_variables: Dict[str, Any]
    ) -> tuple[Dict[str, Any], List[str]]:
        """
        Copy variables from source, handling secret variables appropriately.
        
        Azure DevOps doesn't return the values of secret variables through
        the API (they come back as null). When copying variables, we:
        1. Copy non-secret variables with their values
        2. Create secret variables as placeholders (without values)
        3. Track which secrets need manual filling
        
        Args:
            source_variables: Dictionary of variables from source Variable Group
            
        Returns:
            Tuple of (copied_variables, missing_secrets_list)
            where copied_variables is the dict for the new group
            and missing_secrets_list contains names of secret variables
        """
        copied_variables = {}
        missing_secrets = []
        
        for var_name, var_data in source_variables.items():
            is_secret = var_data.get('isSecret', False)
            
            if is_secret:
                # For secret variables, we create a placeholder without a value
                # The value field will be empty/null, which is acceptable
                # The user must manually fill these in later
                copied_variables[var_name] = {
                    'isSecret': True,
                    'value': ''  # Placeholder - must be filled manually
                }
                missing_secrets.append(var_name)
                
                logger.debug(
                    f"Created secret variable placeholder",
                    extra={"variable_name": var_name}
                )
            else:
                # For non-secret variables, copy the value directly
                copied_variables[var_name] = {
                    'isSecret': False,
                    'value': var_data.get('value', '')
                }
                
                logger.debug(
                    f"Copied non-secret variable",
                    extra={"variable_name": var_name}
                )
        
        logger.info(
            f"Copied variables",
            extra={
                "total_variables": len(copied_variables),
                "secret_variables": len(missing_secrets),
                "non_secret_variables": len(copied_variables) - len(missing_secrets)
            }
        )
        
        return copied_variables, missing_secrets
    
    def create_variable_group(
        self, 
        group_name: str,
        description: str,
        variables: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Create a new Variable Group.
        
        Args:
            group_name: Name for the new Variable Group
            description: Description of the Variable Group
            variables: Dictionary of variables to include
            
        Returns:
            Created Variable Group data from Azure DevOps
            
        Raises:
            AzureDevOpsError: If creation fails
        """
        data = {
            'name': group_name,
            'description': description,
            'type': 'Vsts',  # Standard Variable Group type
            'variables': variables
        }
        
        try:
            response = self.client.post(
                "distributedtask/variablegroups",
                data=data,
                operation_name=f"create Variable Group '{group_name}'"
            )
            
            logger.info(
                f"Variable Group created successfully",
                extra={
                    "group_name": group_name,
                    "group_id": response.get('id'),
                    "variable_count": len(variables)
                }
            )
            
            return response
            
        except AzureDevOpsError as e:
            logger.error(
                f"Failed to create Variable Group",
                extra={
                    "group_name": group_name,
                    "error": str(e)
                }
            )
            raise AzureDevOpsError(
                message=f"Failed to create Variable Group '{group_name}': {str(e)}",
                error_code="VARIABLE_GROUP_CREATION_FAILED",
                status_code=e.status_code if hasattr(e, 'status_code') else 500
            )
    
    def ensure_squad_variable_group(
        self, 
        pipeline_name: str,
        environment_name: str
    ) -> tuple[Dict[str, Any], List[str], bool]:
        """
        Ensure a squad Variable Group exists, creating it from DEV if necessary.
        
        This is the main entry point for Variable Group provisioning. It:
        1. Derives Variable Group names from pipeline and environment
        2. Finds or creates the squad Variable Group
        3. Copies variables from DEV if creating new group
        4. Tracks secret variables that need manual filling
        
        Args:
            pipeline_name: Full pipeline name
            environment_name: Environment/squad name
            
        Returns:
            Tuple of (variable_group_data, missing_secrets, was_created)
            
        Raises:
            VariableGroupNotFoundError: If DEV Variable Group doesn't exist
            AzureDevOpsError: If any operation fails
        """
        dev_vg_name, squad_vg_name = self.derive_variable_group_names(
            pipeline_name, 
            environment_name
        )
        
        # Check if squad Variable Group already exists
        existing_squad_vg = self.find_variable_group(squad_vg_name)
        if existing_squad_vg:
            logger.info(
                f"Squad Variable Group already exists, reusing",
                extra={"squad_vg_name": squad_vg_name}
            )
            # When reusing, we don't know which secrets are missing
            # (we can't read secret values from API)
            # So we return an empty list for missing_secrets
            return existing_squad_vg, [], False
        
        # Squad VG doesn't exist, need to create it from DEV
        logger.info(
            f"Squad Variable Group does not exist, will create from DEV",
            extra={"squad_vg_name": squad_vg_name, "dev_vg_name": dev_vg_name}
        )
        
        # Get DEV Variable Group to copy from
        dev_vg = self.get_variable_group(dev_vg_name)
        
        # Copy variables, tracking secrets
        source_variables = dev_vg.get('variables', {})
        copied_variables, missing_secrets = self.copy_variables(source_variables)
        
        # Create the new Variable Group
        description = f"Variable Group for {environment_name} environment (copied from {dev_vg_name})"
        squad_vg = self.create_variable_group(
            group_name=squad_vg_name,
            description=description,
            variables=copied_variables
        )
        
        logger.info(
            f"Squad Variable Group created successfully",
            extra={
                "squad_vg_name": squad_vg_name,
                "dev_vg_name": dev_vg_name,
                "total_variables": len(copied_variables),
                "missing_secrets": missing_secrets
            }
        )
        
        return squad_vg, missing_secrets, True
