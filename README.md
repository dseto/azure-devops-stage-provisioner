# Azure DevOps Stage Provisioner API

A Python API for automating the creation of squad environments in Azure DevOps Server 2020 (on-premises) Classic Release Pipelines.

## Overview

This API automates the provisioning of isolated deployment stages for development squads by:

- Creating dedicated branches in repositories
- Adding stages to existing Release pipelines (cloned from DEV)
- Creating or reusing Variable Groups with environment-specific configuration
- Applying artifact filters to ensure releases deploy from the correct branch

## Features

- **Batch Processing**: Process multiple pipelines in a single request
- **Idempotency Modes**: Control behavior when resources already exist (`ensure`, `fail_if_exists`, `replace`)
- **Smart Cloning**: Automatically clone DEV stage configuration including tasks, approvals, and gates
- **Variable Group Management**: Copy non-secret variables from DEV, track missing secrets
- **Artifact Filtering**: Automatically configure branch-based artifact filters
- **Detailed Results**: Comprehensive per-pipeline status reporting

## Documentation

This project includes comprehensive documentation to help you get started and use the API effectively:

- **README.md** (this file): Overview and installation instructions
- **QUICKSTART.md**: Get up and running in 5 minutes
- **API_REFERENCE.md**: Complete API endpoint documentation
- **PROJECT_SUMMARY.md**: Architecture and design decisions
- **SECRETS_GUIDE.md**: Detailed guide for managing secret variables
- **KNOWN_ISSUES.md**: Limitations, known problems, and future improvements
- **CONTRIBUTING.md**: Guide for developers wanting to contribute

## Requirements

- Python 3.9+
- Azure DevOps Server 2020 (on-premises)
- Personal Access Token (PAT) with permissions:
  - Build (Read & Execute)
  - Release (Read, Write & Execute)
  - Code (Read, Write & Manage)
  - Variable Groups (Read, Create, & Manage)

## Installation

1. Clone the repository:
```bash
git clone <repository-url>
cd azure-devops-stage-provisioner
```

2. Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Configure environment variables:
```bash
cp .env.example .env
# Edit .env with your Azure DevOps configuration
```

## Configuration

Edit the `.env` file with your Azure DevOps settings:

```env
AZURE_DEVOPS_URL=https://your-tfs-server/DefaultCollection
AZURE_DEVOPS_PROJECT=YourProjectName
AZURE_DEVOPS_PAT=your-pat-token
```

## Usage

### Starting the Server

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

The API will be available at `http://localhost:8000`

### API Documentation

Interactive API documentation is available at:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

### Example Request

```bash
curl -X POST "http://localhost:8000/environments" \
  -H "Content-Type: application/json" \
  -H "Authorization: Basic $(echo -n ':your-pat-token' | base64)" \
  -d '{
    "environment_name": "SquadAuto",
    "branch_name": "feature/squad-auto",
    "pipelines": [
      "FINANCEIRO.PAGAMENTOS.API.APP-5855",
      "FINANCEIRO.PAGAMENTOS.Frontend.APP-6012"
    ],
    "mode": "ensure"
  }'
```

### Response Example

```json
{
  "environment_name": "SquadAuto",
  "branch_name": "feature/squad-auto",
  "status": "success",
  "total_pipelines": 2,
  "successful": 2,
  "failed": 0,
  "variable_group": {
    "name": "VG-FINANCEIRO-PAGAMENTOS.SQUADAUTO",
    "created": true,
    "copied_from": "VG-FINANCEIRO-PAGAMENTOS.DEV",
    "missing_secrets": ["DB_PASSWORD", "API_KEY"]
  },
  "results": [
    {
      "pipeline": "FINANCEIRO.PAGAMENTOS.API.APP-5855",
      "repository": "FINANCEIRO.PAGAMENTOS.API.APP-5855",
      "status": "success",
      "branch_created": true,
      "stage_added": true,
      "stage_name": "SquadAuto",
      "effective_mode": "ensure"
    }
  ],
  "created_at": "2026-01-29T10:30:00Z"
}
```

## Idempotency Modes

### `ensure` (default)
- If resources already exist, reuse them without error
- Ensures minimum configuration (branch filters, variable groups)
- Safe for repeated execution

### `fail_if_exists`
- Fails if the stage already exists
- Useful for strict validation during initial setup

### `replace`
- Replaces existing stage with fresh clone from DEV
- Re-applies all filters and configuration
- Use with caution as it overwrites existing configuration

## Pipeline Naming Convention

Pipelines must follow the naming pattern:
```
SYSTEM.MODULE.COMPONENT.TYPE-ID
```

Example: `FINANCEIRO.PAGAMENTOS.API.APP-5855`

This pattern is used to derive Variable Group names:
- DEV Variable Group: `VG-FINANCEIRO-PAGAMENTOS.DEV`
- Squad Variable Group: `VG-FINANCEIRO-PAGAMENTOS.SQUADAUTO`

## Architecture

```
app/
├── main.py              # FastAPI application entry point
├── config.py            # Configuration management
├── models/              # Pydantic models
│   ├── requests.py      # API request schemas
│   └── responses.py     # API response schemas
├── services/            # Business logic
│   ├── azure_devops.py  # Azure DevOps API client
│   ├── branch.py        # Branch management
│   ├── release.py       # Release pipeline operations
│   └── variable_group.py # Variable Group operations
├── routers/             # API endpoints
│   └── environments.py  # Environment provisioning endpoints
└── utils/               # Utilities
    ├── auth.py          # Authentication helpers
    ├── logging.py       # Logging configuration
    └── errors.py        # Error handling
```

## Error Handling

The API uses structured error responses:

```json
{
  "error": "Validation failed",
  "error_code": "VALIDATION_ERROR",
  "details": [
    {
      "field": "environment_name",
      "message": "Environment name can only contain letters, numbers, hyphens and underscores"
    }
  ]
}
```

Common error codes:
- `VALIDATION_ERROR`: Invalid request format
- `UNAUTHORIZED`: Missing or invalid PAT
- `FORBIDDEN`: Insufficient permissions
- `PIPELINE_NOT_FOUND`: Pipeline doesn't exist
- `STAGE_ALREADY_EXISTS`: Stage exists (in `fail_if_exists` mode)

## Logging

Logs are output in JSON format for easy parsing:

```json
{
  "timestamp": "2026-01-29T10:30:00Z",
  "level": "INFO",
  "message": "Stage created successfully",
  "pipeline": "FINANCEIRO.PAGAMENTOS.API.APP-5855",
  "stage_name": "SquadAuto",
  "definition_id": 123
}
```

## Testing

Run tests with pytest:

```bash
pytest tests/ -v --cov=app
```

## Limitations

- Supports Azure DevOps Server 2020 (API version 6.0)
- Works with Classic Release Pipelines only (not YAML pipelines)
- Cannot retrieve secret values from Variable Groups (Azure DevOps limitation)
- Branch creation defaults to `main`, falls back to `master`

## Security Considerations

- PAT tokens should be stored securely (use environment variables or secret management)
- API should be deployed behind authentication/authorization layer in production
- Use HTTPS in production environments
- Rotate PAT tokens regularly

## Contributing

When contributing, please:
1. Follow PEP 8 style guidelines
2. Add tests for new features
3. Update documentation
4. Use meaningful commit messages

## License

Internal Use Only

## Support

For issues or questions, contact: devops@mycompany.com
