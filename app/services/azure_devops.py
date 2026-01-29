"""
Azure DevOps API client for interacting with Azure DevOps Server 2020.

This module provides a client class that handles all HTTP communication with
Azure DevOps, including authentication, request/response handling, and error management.
The client is designed to work with Azure DevOps Server 2020, which supports
API versions up to 6.0.
"""
import httpx
from typing import Optional, Dict, Any
from app.config import get_settings
from app.utils.auth import encode_pat
from app.utils.errors import handle_azure_devops_response, AzureDevOpsError
from app.utils.logging import get_logger

logger = get_logger(__name__)


class AzureDevOpsClient:
    """
    Client for interacting with Azure DevOps Server 2020 REST APIs.
    
    This client handles authentication, builds proper URLs with API versions,
    and provides methods for common HTTP operations (GET, POST, PUT, PATCH).
    
    All methods automatically handle error responses from Azure DevOps and
    raise appropriate exceptions with detailed error information.
    """
    
    def __init__(self, pat: str):
        """
        Initialize the Azure DevOps client.
        
        Args:
            pat: Personal Access Token for authentication
        """
        self.settings = get_settings()
        self.pat = pat
        
        # Set up HTTP client with authentication
        # Azure DevOps uses HTTP Basic Auth with PAT as the password
        encoded_pat = encode_pat(pat)
        self.headers = {
            "Authorization": f"Basic {encoded_pat}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }
        
        # Create httpx client with timeout settings
        # Timeouts are configurable to accommodate different network conditions
        # and server response times in on-premises environments
        self.client = httpx.Client(
            headers=self.headers,
            timeout=httpx.Timeout(
                self.settings.azure_devops_timeout_total,
                connect=self.settings.azure_devops_timeout_connect
            ),
            follow_redirects=True
        )
        
        logger.info(
            "Azure DevOps client initialized",
            extra={
                "azure_devops_url": self.settings.azure_devops_url,
                "project": self.settings.azure_devops_project,
                "api_version": self.settings.azure_devops_api_version
            }
        )
    
    def __del__(self):
        """Clean up HTTP client when object is destroyed."""
        if hasattr(self, 'client'):
            self.client.close()
    
    def _build_url(self, endpoint: str, api_version: Optional[str] = None) -> str:
        """
        Build a complete URL for an API endpoint.
        
        This helper constructs the full URL including the base URL, project,
        endpoint path, and API version query parameter.
        
        Args:
            endpoint: The API endpoint path (e.g., 'release/definitions')
            api_version: Optional API version override
            
        Returns:
            Complete URL for the API request
        """
        return self.settings.get_api_url(endpoint, api_version)
    
    def get(
        self, 
        endpoint: str, 
        params: Optional[Dict[str, Any]] = None,
        api_version: Optional[str] = None,
        operation_name: str = "GET request"
    ) -> Dict[str, Any]:
        """
        Make a GET request to Azure DevOps API.
        
        Args:
            endpoint: API endpoint path
            params: Optional query parameters (in addition to api-version)
            api_version: Optional API version override
            operation_name: Description of operation for error messages
            
        Returns:
            Parsed JSON response as dictionary
            
        Raises:
            AzureDevOpsError: If the request fails
        """
        url = self._build_url(endpoint, api_version)
        
        logger.debug(
            f"GET {operation_name}",
            extra={"url": url, "params": params}
        )
        
        response = self.client.get(url, params=params)
        handle_azure_devops_response(response, operation_name)
        
        return response.json()
    
    def post(
        self, 
        endpoint: str, 
        data: Dict[str, Any],
        params: Optional[Dict[str, Any]] = None,
        api_version: Optional[str] = None,
        operation_name: str = "POST request"
    ) -> Dict[str, Any]:
        """
        Make a POST request to Azure DevOps API.
        
        Args:
            endpoint: API endpoint path
            data: Request body data
            params: Optional query parameters
            api_version: Optional API version override
            operation_name: Description of operation for error messages
            
        Returns:
            Parsed JSON response as dictionary
            
        Raises:
            AzureDevOpsError: If the request fails
        """
        url = self._build_url(endpoint, api_version)
        
        logger.debug(
            f"POST {operation_name}",
            extra={"url": url, "params": params}
        )
        
        response = self.client.post(url, json=data, params=params)
        handle_azure_devops_response(response, operation_name)
        
        return response.json()
    
    def put(
        self, 
        endpoint: str, 
        data: Dict[str, Any],
        params: Optional[Dict[str, Any]] = None,
        api_version: Optional[str] = None,
        operation_name: str = "PUT request"
    ) -> Dict[str, Any]:
        """
        Make a PUT request to Azure DevOps API.
        
        PUT requests are used to update existing resources in Azure DevOps,
        particularly for updating Release Definitions which require sending
        the complete definition back.
        
        Args:
            endpoint: API endpoint path
            data: Complete resource data
            params: Optional query parameters
            api_version: Optional API version override
            operation_name: Description of operation for error messages
            
        Returns:
            Parsed JSON response as dictionary
            
        Raises:
            AzureDevOpsError: If the request fails
        """
        url = self._build_url(endpoint, api_version)
        
        logger.debug(
            f"PUT {operation_name}",
            extra={"url": url, "params": params}
        )
        
        response = self.client.put(url, json=data, params=params)
        handle_azure_devops_response(response, operation_name)
        
        return response.json()
    
    def patch(
        self, 
        endpoint: str, 
        data: Dict[str, Any],
        params: Optional[Dict[str, Any]] = None,
        api_version: Optional[str] = None,
        operation_name: str = "PATCH request"
    ) -> Dict[str, Any]:
        """
        Make a PATCH request to Azure DevOps API.
        
        PATCH requests allow partial updates of resources. This is useful
        when we only need to update specific fields without sending the
        entire resource.
        
        Args:
            endpoint: API endpoint path
            data: Partial resource data to update
            params: Optional query parameters
            api_version: Optional API version override
            operation_name: Description of operation for error messages
            
        Returns:
            Parsed JSON response as dictionary
            
        Raises:
            AzureDevOpsError: If the request fails
        """
        url = self._build_url(endpoint, api_version)
        
        logger.debug(
            f"PATCH {operation_name}",
            extra={"url": url, "params": params}
        )
        
        response = self.client.patch(url, json=data, params=params)
        handle_azure_devops_response(response, operation_name)
        
        return response.json()
    
    def test_connection(self) -> bool:
        """
        Test connectivity to Azure DevOps.
        
        Makes a simple API call to verify that the PAT is valid and
        we can communicate with Azure DevOps.
        
        Returns:
            True if connection is successful, False otherwise
        """
        try:
            # Try to get project information - this is a simple, low-cost operation
            # that verifies both connectivity and authentication
            project_name = self.settings.azure_devops_project
            self.get(
                f"projects/{project_name}",
                operation_name="connection test"
            )
            logger.info("Azure DevOps connection test successful")
            return True
        except Exception as e:
            logger.error(
                "Azure DevOps connection test failed",
                extra={"error": str(e)}
            )
            return False
