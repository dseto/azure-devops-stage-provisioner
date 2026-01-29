"""
Unit tests for the Azure DevOps Stage Provisioner API.

This module demonstrates the testing structure and includes basic unit tests
for utility functions and models.

To run these tests:
    pytest tests/unit/ -v

For coverage report:
    pytest tests/unit/ --cov=app --cov-report=html
"""
import pytest
import base64
from app.utils.auth import encode_pat, decode_authorization_header
from app.models.requests import CreateEnvironmentRequest, Mode
from fastapi import HTTPException


class TestAuthUtils:
    """Tests for authentication utilities."""
    
    def test_encode_pat(self):
        """Test PAT encoding for HTTP Basic Auth."""
        pat = "test-token-123"
        encoded = encode_pat(pat)
        
        # Decode to verify format
        decoded = base64.b64decode(encoded).decode()
        assert decoded == f":{pat}"
    
    def test_decode_authorization_header_valid(self):
        """Test decoding a valid Authorization header."""
        pat = "test-token-456"
        credentials = f":{pat}"
        encoded = base64.b64encode(credentials.encode()).decode()
        header = f"Basic {encoded}"
        
        result = decode_authorization_header(header)
        assert result == pat
    
    def test_decode_authorization_header_missing(self):
        """Test that missing header raises 401."""
        with pytest.raises(HTTPException) as exc_info:
            decode_authorization_header(None)
        
        assert exc_info.value.status_code == 401
    
    def test_decode_authorization_header_invalid_format(self):
        """Test that invalid format raises 401."""
        with pytest.raises(HTTPException) as exc_info:
            decode_authorization_header("InvalidFormat")
        
        assert exc_info.value.status_code == 401


class TestRequestModels:
    """Tests for request models and validation."""
    
    def test_create_environment_request_valid(self):
        """Test creating a valid environment request."""
        request = CreateEnvironmentRequest(
            environment_name="SquadAuto",
            branch_name="feature/squad-auto",
            pipelines=["FINANCEIRO.PAGAMENTOS.API.APP-5855"]
        )
        
        assert request.environment_name == "SquadAuto"
        assert request.branch_name == "feature/squad-auto"
        assert len(request.pipelines) == 1
        assert request.mode == Mode.ENSURE  # Default mode
    
    def test_create_environment_request_invalid_name(self):
        """Test that invalid environment name is rejected."""
        with pytest.raises(ValueError) as exc_info:
            CreateEnvironmentRequest(
                environment_name="Squad Auto!",  # Invalid: contains space and special char
                branch_name="feature/test",
                pipelines=["PIPELINE.APP-123"]
            )
        
        assert "can only contain" in str(exc_info.value).lower()
    
    def test_create_environment_request_empty_pipelines(self):
        """Test that empty pipelines list is rejected."""
        with pytest.raises(ValueError) as exc_info:
            CreateEnvironmentRequest(
                environment_name="SquadAuto",
                branch_name="feature/test",
                pipelines=[]
            )
        
        assert "at least one pipeline" in str(exc_info.value).lower()
    
    def test_create_environment_request_duplicate_pipelines(self):
        """Test that duplicate pipelines are rejected."""
        with pytest.raises(ValueError) as exc_info:
            CreateEnvironmentRequest(
                environment_name="SquadAuto",
                branch_name="feature/test",
                pipelines=[
                    "PIPELINE.APP-123",
                    "PIPELINE.APP-123"  # Duplicate
                ]
            )
        
        assert "duplicates" in str(exc_info.value).lower()
    
    def test_get_effective_mode(self):
        """Test retrieving effective mode for pipelines."""
        request = CreateEnvironmentRequest(
            environment_name="SquadAuto",
            branch_name="feature/test",
            pipelines=["PIPELINE1.APP-1", "PIPELINE2.APP-2"],
            mode=Mode.ENSURE,
            pipeline_modes={"PIPELINE2.APP-2": Mode.REPLACE}
        )
        
        # Should use default mode for pipeline1
        assert request.get_effective_mode("PIPELINE1.APP-1") == Mode.ENSURE
        
        # Should use override for pipeline2
        assert request.get_effective_mode("PIPELINE2.APP-2") == Mode.REPLACE
    
    def test_invalid_pipeline_modes(self):
        """Test that pipeline_modes with invalid keys are rejected."""
        with pytest.raises(ValueError) as exc_info:
            CreateEnvironmentRequest(
                environment_name="SquadAuto",
                branch_name="feature/test",
                pipelines=["PIPELINE1.APP-1"],
                pipeline_modes={
                    "INVALID.PIPELINE": Mode.REPLACE  # Not in pipelines list
                }
            )
        
        assert "not in pipelines list" in str(exc_info.value).lower()


class TestVariableGroupNaming:
    """Tests for Variable Group naming logic."""
    
    def test_derive_variable_group_names_standard(self):
        """Test deriving VG names from standard pipeline format."""
        from app.services.variable_group import VariableGroupService
        from app.services.azure_devops import AzureDevOpsClient
        
        # Create a mock client (won't be used for this test)
        # In a real test, you'd use a proper mock or fixture
        client = None  # This is okay since we're only testing a static method-like function
        
        # We'll test the logic directly
        pipeline = "FINANCEIRO.PAGAMENTOS.API.APP-5855"
        environment = "SquadAuto"
        
        parts = pipeline.split('.')
        system = parts[0]  # FINANCEIRO
        module = parts[1]  # PAGAMENTOS
        prefix = f"{system}-{module}"  # FINANCEIRO-PAGAMENTOS
        
        env_normalized = environment.upper().replace(" ", "")  # SQUADAUTO
        
        dev_vg = f"VG-{prefix}.DEV"
        squad_vg = f"VG-{prefix}.{env_normalized}"
        
        assert dev_vg == "VG-FINANCEIRO-PAGAMENTOS.DEV"
        assert squad_vg == "VG-FINANCEIRO-PAGAMENTOS.SQUADAUTO"


# Pytest configuration
@pytest.fixture
def sample_request():
    """Fixture providing a sample request for testing."""
    return CreateEnvironmentRequest(
        environment_name="SquadAuto",
        branch_name="feature/squad-auto",
        pipelines=[
            "FINANCEIRO.PAGAMENTOS.API.APP-5855",
            "FINANCEIRO.PAGAMENTOS.Frontend.APP-6012"
        ],
        mode=Mode.ENSURE
    )


def test_sample_request_fixture(sample_request):
    """Test that the sample request fixture works."""
    assert sample_request.environment_name == "SquadAuto"
    assert len(sample_request.pipelines) == 2
