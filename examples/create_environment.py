#!/usr/bin/env python3
"""
Example script demonstrating how to use the Azure DevOps Stage Provisioner API.

This script shows how to:
1. Create a squad environment across multiple pipelines
2. Handle different idempotency modes
3. Parse and interpret the response
4. Handle errors gracefully

Usage:
    python examples/create_environment.py
"""

import os
import requests
import base64
import json
from typing import Optional


class AzureDevOpsStageProvisioner:
    """Client for interacting with the Stage Provisioner API."""
    
    def __init__(self, api_url: str, pat: str):
        """
        Initialize the client.
        
        Args:
            api_url: Base URL of the API (e.g., http://localhost:8000)
            pat: Personal Access Token for Azure DevOps
        """
        self.api_url = api_url.rstrip('/')
        
        # Encode PAT for HTTP Basic Auth
        credentials = f":{pat}"
        encoded_credentials = base64.b64encode(credentials.encode()).decode()
        
        self.headers = {
            'Authorization': f'Basic {encoded_credentials}',
            'Content-Type': 'application/json'
        }
    
    def health_check(self) -> dict:
        """Check API health status."""
        response = requests.get(f"{self.api_url}/health")
        response.raise_for_status()
        return response.json()
    
    def create_environment(
        self,
        environment_name: str,
        branch_name: str,
        pipelines: list[str],
        mode: str = "ensure",
        pipeline_modes: Optional[dict[str, str]] = None
    ) -> dict:
        """
        Create a squad environment across multiple pipelines.
        
        Args:
            environment_name: Name of the environment/squad
            branch_name: Branch name to create/use
            pipelines: List of pipeline names to update
            mode: Default idempotency mode (ensure/fail_if_exists/replace)
            pipeline_modes: Optional per-pipeline mode overrides
            
        Returns:
            API response with results for each pipeline
        """
        payload = {
            "environment_name": environment_name,
            "branch_name": branch_name,
            "pipelines": pipelines,
            "mode": mode
        }
        
        if pipeline_modes:
            payload["pipeline_modes"] = pipeline_modes
        
        response = requests.post(
            f"{self.api_url}/environments",
            headers=self.headers,
            json=payload
        )
        
        # API always returns 200 with status in body for well-formed requests
        if response.status_code == 200:
            return response.json()
        else:
            # Handle validation or authentication errors
            response.raise_for_status()


def main():
    """Main example demonstrating API usage."""
    
    # Configuration
    API_URL = os.getenv('API_URL', 'http://localhost:8000')
    PAT = os.getenv('AZURE_DEVOPS_PAT')
    
    if not PAT:
        print("ERROR: AZURE_DEVOPS_PAT environment variable not set")
        print("Please set it to your Azure DevOps Personal Access Token")
        return
    
    # Create client
    client = AzureDevOpsStageProvisioner(API_URL, PAT)
    
    # Check API health first
    print("Checking API health...")
    health = client.health_check()
    print(f"API Status: {health['status']}")
    print(f"Version: {health['version']}")
    
    if health.get('azure_devops_connection') == 'error':
        print("WARNING: Azure DevOps connection check failed")
        print("Continuing anyway (PAT will be validated during request)")
    
    print("\n" + "="*70)
    
    # Example 1: Create environment with default mode (ensure)
    print("\nExample 1: Creating environment 'SquadAuto' with ensure mode")
    print("-" * 70)
    
    result = client.create_environment(
        environment_name="SquadAuto",
        branch_name="feature/squad-auto",
        pipelines=[
            "FINANCEIRO.PAGAMENTOS.API.APP-5855",
            "FINANCEIRO.PAGAMENTOS.Frontend.APP-6012"
        ],
        mode="ensure"
    )
    
    print(f"Overall Status: {result['status']}")
    print(f"Total Pipelines: {result['total_pipelines']}")
    print(f"Successful: {result['successful']}")
    print(f"Failed: {result['failed']}")
    
    if result.get('variable_group'):
        vg = result['variable_group']
        print(f"\nVariable Group: {vg['name']}")
        print(f"  Created: {vg['created']}")
        if vg.get('copied_from'):
            print(f"  Copied from: {vg['copied_from']}")
        if vg.get('missing_secrets'):
            print(f"  Missing secrets (need manual input): {', '.join(vg['missing_secrets'])}")
    
    print("\nPipeline Results:")
    for pipeline_result in result['results']:
        print(f"\n  Pipeline: {pipeline_result['pipeline']}")
        print(f"    Status: {pipeline_result['status']}")
        print(f"    Branch created: {pipeline_result.get('branch_created', 'N/A')}")
        print(f"    Stage added: {pipeline_result.get('stage_added', 'N/A')}")
        
        if pipeline_result.get('error'):
            print(f"    Error: {pipeline_result['error']}")
    
    print("\n" + "="*70)
    
    # Example 2: Using per-pipeline modes
    print("\nExample 2: Creating environment with per-pipeline modes")
    print("-" * 70)
    
    result = client.create_environment(
        environment_name="SquadTest",
        branch_name="feature/squad-test",
        pipelines=[
            "FINANCEIRO.PAGAMENTOS.API.APP-5855",
            "FINANCEIRO.PAGAMENTOS.Frontend.APP-6012"
        ],
        mode="ensure",  # Default mode
        pipeline_modes={
            # Override mode for specific pipeline
            "FINANCEIRO.PAGAMENTOS.Frontend.APP-6012": "replace"
        }
    )
    
    print(f"Overall Status: {result['status']}")
    
    for pipeline_result in result['results']:
        print(f"\n  {pipeline_result['pipeline']}")
        print(f"    Effective mode: {pipeline_result.get('effective_mode', 'N/A')}")
        print(f"    Status: {pipeline_result['status']}")
    
    print("\n" + "="*70)
    
    # Example 3: Error handling
    print("\nExample 3: Handling errors (invalid pipeline name)")
    print("-" * 70)
    
    result = client.create_environment(
        environment_name="TestError",
        branch_name="feature/test-error",
        pipelines=[
            "INVALID.PIPELINE.NAME.APP-9999"
        ]
    )
    
    print(f"Overall Status: {result['status']}")
    
    for pipeline_result in result['results']:
        if pipeline_result['status'] == 'failed':
            print(f"\nExpected failure for: {pipeline_result['pipeline']}")
            print(f"  Error: {pipeline_result.get('error', 'Unknown error')}")
            print(f"  Error Code: {pipeline_result.get('error_code', 'N/A')}")


if __name__ == "__main__":
    main()
