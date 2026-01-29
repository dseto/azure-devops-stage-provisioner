"""
Authentication utilities for Azure DevOps API.

This module handles PAT (Personal Access Token) authentication
and provides helpers for extracting credentials from requests.
"""
import base64
from typing import Optional
from fastapi import HTTPException, status, Header


def encode_pat(pat: str) -> str:
    """
    Encode a PAT for HTTP Basic Authentication.
    
    Azure DevOps uses HTTP Basic Auth with the PAT as the password
    and an empty username. The format is ":PAT" encoded in base64.
    
    Args:
        pat: The Personal Access Token
        
    Returns:
        Base64-encoded string suitable for Authorization header
    """
    credentials = f":{pat}"
    encoded = base64.b64encode(credentials.encode()).decode()
    return encoded


def decode_authorization_header(authorization: str) -> Optional[str]:
    """
    Extract PAT from Authorization header.
    
    Expected format: "Basic <base64_encoded_credentials>"
    where credentials is ":PAT"
    
    Args:
        authorization: The Authorization header value
        
    Returns:
        The extracted PAT, or None if invalid format
        
    Raises:
        HTTPException: If authorization header is malformed
    """
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "Missing Authorization header",
                "error_code": "UNAUTHORIZED",
                "details": "Please provide a Personal Access Token in the Authorization header"
            }
        )
    
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "basic":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "Invalid Authorization header format",
                "error_code": "UNAUTHORIZED",
                "details": "Expected format: 'Authorization: Basic <base64_encoded_pat>'"
            }
        )
    
    try:
        decoded = base64.b64decode(parts[1]).decode()
        # Format should be ":PAT" (empty username, PAT as password)
        if not decoded.startswith(":"):
            raise ValueError("Invalid credentials format")
        
        pat = decoded[1:]  # Remove leading colon
        if not pat:
            raise ValueError("PAT is empty")
        
        return pat
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "Invalid Authorization credentials",
                "error_code": "UNAUTHORIZED",
                "details": f"Failed to decode PAT: {str(e)}"
            }
        )


async def get_pat_from_header(authorization: Optional[str] = Header(None)) -> str:
    """
    FastAPI dependency to extract PAT from request header.
    
    This can be used as a dependency in route handlers to automatically
    extract and validate the PAT.
    
    Args:
        authorization: The Authorization header (injected by FastAPI)
        
    Returns:
        The extracted PAT
        
    Raises:
        HTTPException: If authorization is missing or invalid
    """
    return decode_authorization_header(authorization)
