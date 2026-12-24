"""Pydantic data schemas for MCP-Memory."""

from __future__ import annotations
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field
import datetime


class MemoryType(str, Enum):
    MISTAKE = "mistake"
    PROJECT_FACT = "project_fact"
    SOLUTION = "solution"
    RULE = "rule"
    EPISODE = "episode"
    PROCEDURE = "procedure"


class MemoryCategory(str, Enum):
    ARCHITECTURE = "architecture"
    SYNTAX = "syntax"
    TESTING = "testing"
    TOOLING = "tooling"
    SECURITY = "security"
    DATABASE = "database"
    GENERAL = "general"


class StyleCategory(str, Enum):
    CODE_STYLE = "code_style"
    ARCHITECTURE = "architecture"
    COMMUNICATION = "communication"
    WORKFLOW = "workflow"


class MemoryItem(BaseModel):
    id: str = Field(..., description="Unique memory identifier")
    project_name: Optional[str] = Field(None, description="Associated project or global if null")
    memory_type: MemoryType = Field(..., description="Type of cognitive memory")
    category: MemoryCategory = Field(default=MemoryCategory.GENERAL, description="Domain category")
    trigger_pattern: str = Field(..., description="Context or trigger when this memory is relevant")
    content: str = Field(..., description="Core lesson, decision, or fact")
    correction: Optional[str] = Field(None, description="What to do instead (for mistakes)")
    severity: int = Field(default=1, ge=1, le=3, description="1=Info, 2=Warning, 3=Critical Guardrail")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence score")
    times_triggered: int = Field(default=0, description="Number of times retrieved")
    status: str = 'active'
    source: str = 'agent'
    evidence_id: Optional[str] = None
    version: int = 1
    verified_at: Optional[str] = None
    created_at: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())


class UserStyleItem(BaseModel):
    id: str = Field(..., description="Unique style entry ID")
    category: StyleCategory = Field(default=StyleCategory.CODE_STYLE)
    aspect: str = Field(..., description="Specific aspect, e.g. 'css_framework', 'typing'")
    preferred_pattern: str = Field(..., description="What the user prefers")
    avoid_pattern: Optional[str] = Field(None, description="What the user avoids")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0, description="Learned confidence")
    evidence_count: int = Field(default=1, description="Number of supporting observations")
    source: str = Field(default="implicit", description="'implicit' (observed) or 'explicit' (instructed)")
    project_name: Optional[str] = None
    updated_at: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())


class ProjectItem(BaseModel):
    id: str = Field(..., description="Unique project slug or ID")
    name: str = Field(..., description="Readable project name")
    root_path: Optional[str] = Field(None, description="Root directory of the project")
    tech_stack: List[str] = Field(default_factory=list, description="List of technologies")
    summary: str = Field(..., description="High-level project summary and purpose")
    core_functionality: List[str] = Field(default_factory=list, description="Key features and business capabilities")
    key_modules: List[str] = Field(default_factory=list, description="Main entrypoints, modules, or services")
    architecture_notes: Optional[str] = Field(None, description="Key design patterns, database choices, or trade-offs")
    last_active_at: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    created_at: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())


class AgentPersonaItem(BaseModel):
    name: str = Field(..., description="Unique agent identifier, lowercase, e.g. 'archie', 'rex'")
    role: str = Field(..., description="Human-readable title, e.g. 'Lead Onboarding Architect'")
    description: str = Field(..., description="What this agent does and when to invoke it")
    system_prompt: str = Field(..., description="Full system prompt and behavioral guidelines")
    tools_required: List[str] = Field(default_factory=list, description="Required MCP or native tools")
    project_name: Optional[str] = Field(None, description="Scoped project or None for global/universal roster")
    is_active: bool = Field(default=True, description="Whether this agent is active in the roster")
    created_at: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
