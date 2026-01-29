#!/bin/bash
# Example bash script showing how to use the Azure DevOps Stage Provisioner API with curl
# 
# This demonstrates how to make API calls from shell scripts, which is useful for:
# - CI/CD pipelines
# - Automation scripts
# - Quick testing and debugging

set -e  # Exit on error

# Configuration
API_URL="${API_URL:-http://localhost:8000}"
PAT="${AZURE_DEVOPS_PAT}"

if [ -z "$PAT" ]; then
    echo "ERROR: AZURE_DEVOPS_PAT environment variable not set"
    echo "Please export your Azure DevOps Personal Access Token:"
    echo "  export AZURE_DEVOPS_PAT='your-token-here'"
    exit 1
fi

# Encode PAT for HTTP Basic Auth (format is ":PAT")
AUTH_HEADER=$(echo -n ":${PAT}" | base64)

echo "==================================================================="
echo "Azure DevOps Stage Provisioner API - Curl Examples"
echo "==================================================================="
echo ""

# Example 1: Health Check
echo "Example 1: Health Check"
echo "-------------------------------------------------------------------"
curl -s "${API_URL}/health" | jq '.'
echo ""
echo ""

# Example 2: Create environment with ensure mode (default)
echo "Example 2: Create Environment (Ensure Mode)"
echo "-------------------------------------------------------------------"
curl -s -X POST "${API_URL}/environments" \
  -H "Authorization: Basic ${AUTH_HEADER}" \
  -H "Content-Type: application/json" \
  -d '{
    "environment_name": "SquadAuto",
    "branch_name": "feature/squad-auto",
    "pipelines": [
      "FINANCEIRO.PAGAMENTOS.API.APP-5855",
      "FINANCEIRO.PAGAMENTOS.Frontend.APP-6012"
    ],
    "mode": "ensure"
  }' | jq '.'
echo ""
echo ""

# Example 3: Create environment with per-pipeline modes
echo "Example 3: Create Environment (Per-Pipeline Modes)"
echo "-------------------------------------------------------------------"
curl -s -X POST "${API_URL}/environments" \
  -H "Authorization: Basic ${AUTH_HEADER}" \
  -H "Content-Type: application/json" \
  -d '{
    "environment_name": "SquadBeta",
    "branch_name": "feature/squad-beta",
    "pipelines": [
      "FINANCEIRO.PAGAMENTOS.API.APP-5855",
      "FINANCEIRO.PAGAMENTOS.Frontend.APP-6012"
    ],
    "mode": "ensure",
    "pipeline_modes": {
      "FINANCEIRO.PAGAMENTOS.Frontend.APP-6012": "replace"
    }
  }' | jq '.'
echo ""
echo ""

# Example 4: Extract specific information from response
echo "Example 4: Extract Variable Group Information"
echo "-------------------------------------------------------------------"
RESPONSE=$(curl -s -X POST "${API_URL}/environments" \
  -H "Authorization: Basic ${AUTH_HEADER}" \
  -H "Content-Type: application/json" \
  -d '{
    "environment_name": "SquadGamma",
    "branch_name": "feature/squad-gamma",
    "pipelines": ["FINANCEIRO.PAGAMENTOS.API.APP-5855"]
  }')

echo "Overall Status: $(echo $RESPONSE | jq -r '.status')"
echo "Variable Group: $(echo $RESPONSE | jq -r '.variable_group.name')"
echo "Missing Secrets: $(echo $RESPONSE | jq -r '.variable_group.missing_secrets | join(", ")')"
echo ""
echo ""

# Example 5: Check for errors
echo "Example 5: Error Handling"
echo "-------------------------------------------------------------------"
RESPONSE=$(curl -s -w "\n%{http_code}" -X POST "${API_URL}/environments" \
  -H "Authorization: Basic ${AUTH_HEADER}" \
  -H "Content-Type: application/json" \
  -d '{
    "environment_name": "TestError",
    "branch_name": "feature/test",
    "pipelines": ["INVALID.PIPELINE.APP-9999"]
  }')

HTTP_CODE=$(echo "$RESPONSE" | tail -n1)
BODY=$(echo "$RESPONSE" | sed '$d')

echo "HTTP Status Code: $HTTP_CODE"

if [ "$HTTP_CODE" = "200" ]; then
    STATUS=$(echo "$BODY" | jq -r '.status')
    echo "Operation Status: $STATUS"
    
    if [ "$STATUS" = "failed" ] || [ "$STATUS" = "partial_success" ]; then
        echo ""
        echo "Failed Pipelines:"
        echo "$BODY" | jq -r '.results[] | select(.status=="failed") | "  - \(.pipeline): \(.error)"'
    fi
else
    echo "Request failed with HTTP $HTTP_CODE"
    echo "$BODY" | jq '.'
fi

echo ""
echo "==================================================================="
echo "Examples completed!"
echo "==================================================================="
