"""
Logging configuration for the Azure DevOps Stage Provisioner API.

This module sets up structured logging using JSON format for easy parsing
and integration with log aggregation systems.
"""
import logging
import sys
from pythonjsonlogger import jsonlogger
from app.config import get_settings


def setup_logging():
    """
    Configure application-wide logging.
    
    Sets up structured JSON logging with appropriate handlers and formatters.
    This makes it easy to parse logs in log aggregation systems like ELK,
    Splunk, or CloudWatch.
    """
    settings = get_settings()
    
    # Create logger
    logger = logging.getLogger()
    logger.setLevel(getattr(logging, settings.log_level.upper()))
    
    # Remove existing handlers to avoid duplicates
    logger.handlers = []
    
    # Create console handler
    console_handler = logging.StreamHandler(sys.stdout)
    
    if settings.log_format.lower() == "json":
        # JSON formatter for structured logging
        formatter = jsonlogger.JsonFormatter(
            fmt='%(asctime)s %(levelname)s %(name)s %(message)s',
            datefmt='%Y-%m-%dT%H:%M:%SZ'
        )
    else:
        # Simple text formatter for development
        formatter = logging.Formatter(
            fmt='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
    
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    
    return logger


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger instance for a specific module.
    
    This provides a consistent way to get loggers throughout the application,
    ensuring they all use the configured format and level.
    
    Args:
        name: Name of the logger (typically __name__ from the calling module)
        
    Returns:
        Configured logger instance
    """
    return logging.getLogger(name)
