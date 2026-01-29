"""
Request models for the Azure DevOps Stage Provisioner API.

These Pydantic models define the structure and validation rules for
API requests, ensuring data integrity before processing.
"""
from typing import Optional
from enum import Enum
from pydantic import BaseModel, Field, field_validator, model_validator
import re


class Mode(str, Enum):
    """
    Idempotency mode for stage provisioning.
    
    - ensure: Create if doesn't exist, skip if exists (default, safe)
    - fail_if_exists: Fail if stage already exists (strict validation)
    - replace: Replace existing stage with fresh clone from DEV (destructive)
    """
    ENSURE = "ensure"
    FAIL_IF_EXISTS = "fail_if_exists"
    REPLACE = "replace"


class CreateEnvironmentRequest(BaseModel):
    """
    Request model for creating a new squad environment.
    
    This model validates the input for provisioning a new isolated
    deployment environment for a squad across multiple pipelines.
    """
    
    environment_name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Name of the environment/squad. Must contain only letters, numbers, hyphens, and underscores.",
        examples=["SquadAuto", "Squad1", "Homolog-Cliente-XYZ"]
    )
    
    branch_name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Name of the branch to create or reuse. Must follow Git branch naming rules.",
        examples=["squad-auto", "feature/squad1-development", "hotfix/bug-123"]
    )
    
    pipelines: list[str] = Field(
        ...,
        min_items=1,
        max_items=50,
        description="List of release pipeline names to update. Each must exist in Azure DevOps.",
        examples=[
            ["FINANCEIRO.PAGAMENTOS.API.APP-5855"],
            ["FINANCEIRO.PAGAMENTOS.API.APP-5855", "FINANCEIRO.PAGAMENTOS.Frontend.APP-6012"]
        ]
    )
    
    mode: Optional[Mode] = Field(
        default=Mode.ENSURE,
        description="Default idempotency mode for all pipelines unless overridden in pipeline_modes"
    )
    
    pipeline_modes: Optional[dict[str, Mode]] = Field(
        default=None,
        description="Per-pipeline mode overrides. Keys must match entries in pipelines list.",
        examples=[{"FINANCEIRO.PAGAMENTOS.API.APP-5855": "replace"}]
    )
    
    @field_validator('environment_name')
    @classmethod
    def validate_environment_name(cls, v: str) -> str:
        """
        Validate that environment_name contains only allowed characters.
        
        Allowed: letters (a-z, A-Z), numbers (0-9), hyphens (-), underscores (_)
        This matches the OpenAPI pattern: ^[a-zA-Z0-9-_]+$
        """
        if not re.match(r'^[a-zA-Z0-9\-_]+$', v):
            raise ValueError(
                'Environment name can only contain letters, numbers, hyphens, and underscores'
            )
        return v
    
    @field_validator('pipelines')
    @classmethod
    def validate_pipelines_not_empty(cls, v: list[str]) -> list[str]:
        """
        Ensure pipelines list has at least one entry, no duplicates, and valid naming pattern.
        
        Pipeline names must follow the pattern: SYSTEM.MODULE.COMPONENT.APP-ID
        Example: FINANCEIRO.PAGAMENTOS.API.APP-5855
        
        Components:
        - SYSTEM: Starts with uppercase, then alphanumeric (any case) with underscores
        - MODULE: Starts with uppercase, then alphanumeric (any case) with underscores
        - COMPONENT: Starts with uppercase, then alphanumeric (any case) with underscores
        - APP-ID: APP- prefix followed by numeric ID (e.g., APP-5855, APP-1234)
        """
        if len(v) == 0:
            raise ValueError('At least one pipeline must be specified')
        
        # Check for duplicates
        if len(v) != len(set(v)):
            raise ValueError('Pipeline list contains duplicates')
        
        # Validate each pipeline name
        # Pattern allows: First letter uppercase, rest alphanumeric (any case) + underscores
        pattern = r'^[A-Z][A-Za-z0-9_]*\.[A-Z][A-Za-z0-9_]*\.[A-Z][A-Za-z0-9_]*\.APP-\d+$'
        
        for pipeline in v:
            if not pipeline or not pipeline.strip():
                raise ValueError('Pipeline names cannot be empty')
            
            if not re.match(pattern, pipeline):
                raise ValueError(
                    f"Pipeline '{pipeline}' doesn't follow required pattern. "
                    f"Expected: SYSTEM.MODULE.COMPONENT.APP-ID (e.g., FINANCEIRO.PAGAMENTOS.API.APP-5855). "
                    f"Each component must start with uppercase letter, followed by alphanumeric "
                    f"characters (any case) or underscores, and end with APP-<number>."
                )
        
        return v
    
    @model_validator(mode='after')
    def validate_pipeline_modes(self):
        """
        Validate that pipeline_modes keys match entries in pipelines list.
        
        This ensures we don't have mode overrides for pipelines that aren't
        being processed.
        """
        if self.pipeline_modes:
            invalid_keys = set(self.pipeline_modes.keys()) - set(self.pipelines)
            if invalid_keys:
                raise ValueError(
                    f'pipeline_modes contains keys not in pipelines list: {invalid_keys}'
                )
        return self
    
    def get_effective_mode(self, pipeline: str) -> Mode:
        """
        Get the effective mode for a specific pipeline.
        
        Returns the pipeline-specific mode if set, otherwise the default mode.
        
        Args:
            pipeline: The pipeline name to get mode for
            
        Returns:
            The effective Mode for this pipeline
        """
        if self.pipeline_modes and pipeline in self.pipeline_modes:
            return self.pipeline_modes[pipeline]
        return self.mode or Mode.ENSURE
    
    class Config:
        """Pydantic model configuration."""
        json_schema_extra = {
            "example": {
                "environment_name": "SquadAuto",
                "branch_name": "feature/squad-auto",
                "pipelines": [
                    "FINANCEIRO.PAGAMENTOS.API.APP-5855",
                    "FINANCEIRO.PAGAMENTOS.Frontend.APP-6012"
                ],
                "mode": "ensure"
            }
        }
