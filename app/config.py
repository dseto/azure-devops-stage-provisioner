"""
Configuration module for Azure DevOps Stage Provisioner API.

This module uses Pydantic Settings to manage environment variables
and provide type-safe configuration throughout the application.
"""
from functools import lru_cache
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.
    
    This uses Pydantic's BaseSettings to automatically load and validate
    configuration from environment variables or .env file.
    """
    
    # Azure DevOps Server Configuration
    azure_devops_url: str
    azure_devops_project: str
    azure_devops_pat: Optional[str] = None  # Can also come from request header
    azure_devops_api_version: str = "6.0"
    
    # HTTP Timeout Settings
    azure_devops_timeout_total: int = 120  # Total timeout in seconds
    azure_devops_timeout_connect: int = 10  # Connection timeout in seconds
    
    # API Server Configuration
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_title: str = "Azure DevOps Squad Environment API"
    api_version: str = "1.0.0"
    api_description: str = "API for automating squad environment provisioning in Azure DevOps"
    
    # Logging Configuration
    log_level: str = "INFO"
    log_format: str = "json"  # json or text
    
    # Default branch names for fallback
    default_source_branches: list[str] = ["main", "master"]
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )
    
    @property
    def azure_devops_base_url(self) -> str:
        """Construct the base URL for Azure DevOps REST API calls."""
        return f"{self.azure_devops_url}/{self.azure_devops_project}/_apis"
    
    def get_api_url(self, endpoint: str, api_version: Optional[str] = None) -> str:
        """
        Construct a full API URL for a given endpoint.
        
        Args:
            endpoint: The API endpoint path (e.g., 'release/definitions')
            api_version: Optional API version override, defaults to configured version
            
        Returns:
            Complete URL with api-version parameter
        """
        version = api_version or self.azure_devops_api_version
        base = self.azure_devops_base_url
        separator = "&" if "?" in endpoint else "?"
        return f"{base}/{endpoint}{separator}api-version={version}"


@lru_cache()
def get_settings() -> Settings:
    """
    Get cached settings instance.
    
    Using lru_cache ensures we only create one Settings instance,
    improving performance and consistency across the application.
    """
    return Settings()
