"""
Branch management service for Azure DevOps repositories.

This module handles all operations related to Git branches, including:
- Checking if branches exist
- Creating new branches from source branches
- Resolving source branches (main vs master)
"""
from typing import Optional, Dict, Any
from app.services.azure_devops import AzureDevOpsClient
from app.utils.errors import (
    RepositoryNotFoundError, 
    BranchNotFoundError,
    AzureDevOpsError
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class BranchService:
    """
    Service for managing Git branches in Azure DevOps repositories.
    
    This service provides high-level operations for working with branches,
    abstracting away the details of the Azure DevOps Git API.
    """
    
    def __init__(self, client: AzureDevOpsClient):
        """
        Initialize the branch service.
        
        Args:
            client: Authenticated Azure DevOps client
        """
        self.client = client
    
    def _format_ref_name(self, branch_name: str) -> str:
        """
        Format a branch name as a Git ref.
        
        Azure DevOps Git API requires full ref names like 'refs/heads/main'
        rather than just 'main'. This helper ensures consistent formatting.
        
        Args:
            branch_name: Simple branch name (e.g., 'main' or 'feature/my-branch')
            
        Returns:
            Full ref name (e.g., 'refs/heads/main')
        """
        if branch_name.startswith('refs/'):
            return branch_name
        return f"refs/heads/{branch_name}"
    
    def get_repository_id(self, repository_name: str) -> str:
        """
        Get the ID of a repository by name.
        
        Azure DevOps APIs often require repository IDs rather than names.
        This method looks up the ID for a given repository name.
        
        Args:
            repository_name: Name of the repository
            
        Returns:
            Repository ID (GUID)
            
        Raises:
            RepositoryNotFoundError: If repository doesn't exist
        """
        try:
            repos = self.client.get(
                "git/repositories",
                operation_name=f"get repository list"
            )
            
            for repo in repos.get('value', []):
                if repo.get('name') == repository_name:
                    repo_id = repo['id']
                    logger.info(
                        f"Found repository",
                        extra={
                            "repository_name": repository_name,
                            "repository_id": repo_id
                        }
                    )
                    return repo_id
            
            raise RepositoryNotFoundError(repository_name)
            
        except RepositoryNotFoundError:
            raise
        except AzureDevOpsError:
            raise
        except Exception as e:
            logger.error(
                f"Unexpected error finding repository",
                extra={"repository_name": repository_name, "error": str(e)}
            )
            raise AzureDevOpsError(
                message=f"Failed to find repository '{repository_name}': {str(e)}",
                error_code="REPOSITORY_LOOKUP_FAILED"
            )
    
    def branch_exists(self, repository_id: str, branch_name: str) -> bool:
        """
        Check if a branch exists in a repository.
        
        Args:
            repository_id: Repository ID (GUID)
            branch_name: Branch name to check
            
        Returns:
            True if branch exists, False otherwise
        """
        ref_name = self._format_ref_name(branch_name)
        
        try:
            # Get specific ref - will return 404 if it doesn't exist
            self.client.get(
                f"git/repositories/{repository_id}/refs",
                params={"filter": ref_name.replace('refs/', '')},
                operation_name=f"check if branch {branch_name} exists"
            )
            
            logger.debug(
                f"Branch exists",
                extra={"branch_name": branch_name, "repository_id": repository_id}
            )
            return True
            
        except AzureDevOpsError as e:
            if e.status_code == 404:
                logger.debug(
                    f"Branch does not exist",
                    extra={"branch_name": branch_name, "repository_id": repository_id}
                )
                return False
            raise
    
    def get_branch_commit(self, repository_id: str, branch_name: str) -> Optional[str]:
        """
        Get the commit ID (objectId) of a branch.
        
        When creating a new branch, we need to point it to a specific commit.
        This method retrieves the latest commit ID of a source branch.
        
        Args:
            repository_id: Repository ID (GUID)
            branch_name: Branch name to get commit for
            
        Returns:
            Commit ID (SHA) or None if branch doesn't exist
        """
        ref_name = self._format_ref_name(branch_name)
        
        try:
            response = self.client.get(
                f"git/repositories/{repository_id}/refs",
                params={"filter": ref_name.replace('refs/', '')},
                operation_name=f"get branch commit for {branch_name}"
            )
            
            refs = response.get('value', [])
            if refs:
                commit_id = refs[0].get('objectId')
                logger.debug(
                    f"Found branch commit",
                    extra={
                        "branch_name": branch_name,
                        "commit_id": commit_id
                    }
                )
                return commit_id
            
            return None
            
        except AzureDevOpsError as e:
            if e.status_code == 404:
                return None
            raise
    
    def find_source_branch(
        self, 
        repository_id: str, 
        preferred_branches: list[str] = None
    ) -> tuple[str, str]:
        """
        Find a suitable source branch to create new branches from.
        
        This method tries to find the best source branch following this priority:
        1. Branches in preferred_branches list (default: ['main', 'master'])
        2. Falls back to any other branch if none of the preferred exist
        
        Args:
            repository_id: Repository ID (GUID)
            preferred_branches: List of branch names to try in order
            
        Returns:
            Tuple of (branch_name, commit_id)
            
        Raises:
            BranchNotFoundError: If no suitable source branch is found
        """
        if preferred_branches is None:
            preferred_branches = ['main', 'master']
        
        # Try preferred branches in order
        for branch_name in preferred_branches:
            commit_id = self.get_branch_commit(repository_id, branch_name)
            if commit_id:
                logger.info(
                    f"Using source branch",
                    extra={
                        "source_branch": branch_name,
                        "commit_id": commit_id
                    }
                )
                return branch_name, commit_id
        
        # If no preferred branch found, raise error
        # We don't want to randomly pick a branch as it might be a feature branch
        raise BranchNotFoundError(
            branch_name=f"any of {preferred_branches}",
            repository_name=repository_id
        )
    
    def create_branch(
        self, 
        repository_id: str, 
        new_branch_name: str,
        source_branch_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Create a new branch in a repository.
        
        If source_branch_name is not provided, this method will automatically
        find a suitable source branch (preferring 'main' then 'master').
        
        The new branch will point to the same commit as the source branch,
        effectively creating a copy of the source branch at that point in time.
        
        Args:
            repository_id: Repository ID (GUID)
            new_branch_name: Name for the new branch
            source_branch_name: Optional source branch name (auto-detected if not provided)
            
        Returns:
            Response from Azure DevOps with branch creation details
            
        Raises:
            BranchNotFoundError: If source branch cannot be found
            AzureDevOpsError: If branch creation fails
        """
        # Check if branch already exists
        if self.branch_exists(repository_id, new_branch_name):
            logger.info(
                f"Branch already exists, skipping creation",
                extra={"branch_name": new_branch_name}
            )
            return {
                "name": self._format_ref_name(new_branch_name),
                "already_existed": True
            }
        
        # Find source branch if not provided
        if source_branch_name:
            source_commit = self.get_branch_commit(repository_id, source_branch_name)
            if not source_commit:
                raise BranchNotFoundError(source_branch_name, repository_id)
        else:
            source_branch_name, source_commit = self.find_source_branch(repository_id)
        
        # Create the new branch by creating a new ref pointing to the source commit
        new_ref_name = self._format_ref_name(new_branch_name)
        
        # Azure DevOps uses a "refs update" operation to create branches
        # We create a new ref with oldObjectId of all zeros (meaning it doesn't exist yet)
        update_data = [
            {
                "name": new_ref_name,
                "oldObjectId": "0000000000000000000000000000000000000000",
                "newObjectId": source_commit
            }
        ]
        
        try:
            response = self.client.post(
                f"git/repositories/{repository_id}/refs",
                data=update_data,
                operation_name=f"create branch {new_branch_name}"
            )
            
            logger.info(
                f"Branch created successfully",
                extra={
                    "new_branch": new_branch_name,
                    "source_branch": source_branch_name,
                    "commit_id": source_commit
                }
            )
            
            return {
                "name": new_ref_name,
                "objectId": source_commit,
                "source_branch": source_branch_name,
                "already_existed": False
            }
            
        except AzureDevOpsError as e:
            logger.error(
                f"Failed to create branch",
                extra={
                    "new_branch": new_branch_name,
                    "source_branch": source_branch_name,
                    "error": str(e)
                }
            )
            raise AzureDevOpsError(
                message=f"Failed to create branch '{new_branch_name}': {str(e)}",
                error_code="BRANCH_CREATION_FAILED",
                status_code=e.status_code if hasattr(e, 'status_code') else 500
            )
    
    def ensure_branch(
        self, 
        repository_name: str, 
        branch_name: str,
        source_branch_name: Optional[str] = None
    ) -> tuple[bool, str]:
        """
        Ensure a branch exists, creating it if necessary.
        
        This is a convenience method that combines repository lookup,
        branch existence checking, and branch creation into a single operation.
        It follows the "ensure" pattern of being idempotent - safe to call
        multiple times.
        
        Args:
            repository_name: Name of the repository
            branch_name: Name of the branch to ensure exists
            source_branch_name: Optional source branch for creation
            
        Returns:
            Tuple of (was_created, repository_id)
            where was_created is True if branch was created, False if it already existed
            
        Raises:
            RepositoryNotFoundError: If repository doesn't exist
            BranchNotFoundError: If source branch cannot be found for creation
            AzureDevOpsError: If any operation fails
        """
        repository_id = self.get_repository_id(repository_name)
        
        if self.branch_exists(repository_id, branch_name):
            logger.info(
                f"Branch already exists",
                extra={
                    "repository": repository_name,
                    "branch": branch_name
                }
            )
            return False, repository_id
        
        result = self.create_branch(repository_id, branch_name, source_branch_name)
        was_created = not result.get('already_existed', False)
        
        return was_created, repository_id
