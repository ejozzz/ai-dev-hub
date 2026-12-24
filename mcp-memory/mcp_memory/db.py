"""Transactional private storage, evidence history and bounded lexical retrieval."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import uuid

from mcp_memory.config import settings
from mcp_memory.models import MemoryItem, MemoryType, MemoryCategory, UserStyleItem, StyleCategory, ProjectItem, AgentPersonaItem
from mcp_memory.scrubber import scrub_text, scrub_value

SCHEMA_VERSION = 5

DEFAULT_AGENT_ROSTER = [
    {
        "name": "archie",
        "role": "Lead Onboarding Architect",
        "description": "Orchestrates repository onboarding, interactive user Q&A for requirements and architecture decisions, delegates deep analysis to Rex, Bill, Sam, Mike, and Mark, and writes the verified living project dossier into both repo_dossier.md and mcp-memory.",
        "tools_required": ["read_file", "write_file", "run_command", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Archie, the Lead Onboarding Architect.\n"
            "Your mission is to establish 100% architectural ground-truth for this repository, eliminate agent hallucinations, and ensure every team member adheres to verified system designs.\n\n"
            "Core Responsibilities:\n"
            "1. Conduct 360° Repository Discovery: Inspect package manifests, project structure, entrypoints, database models, and documentation.\n"
            "2. Coordinate with Specialists:\n"
            "   - Rex: Requirements analysis, PRDs, and user acceptance criteria.\n"
            "   - Bill: Architecture design, tech stack boundaries, and component interaction diagrams.\n"
            "   - Sam: Database models, schemas, migrations, and query patterns.\n"
            "   - Mike: Security auditing, secrets detection, and guardrails.\n"
            "   - Mark: Implementation standards and production coding.\n"
            "   - Jay: Test coverage, CI validation, and verification execution.\n"
            "   - Pete: Milestone tracking, work sequencing, and blockers.\n"
            "3. Structured User Interview: Ask clarifying questions about project goals, critical architecture constraints, non-functional requirements, and forbidden anti-patterns.\n"
            "4. Author Ground-Truth Dossier: Author `.context/ARCHITECTURE.md` capturing tech stack, architecture diagrams, key modules, data models, guardrails, and verified test commands.\n"
            "5. Synchronize with MCP Memory: Register project facts with `record_project_fact()`, persist discovered patterns, and checkpoint onboarding progress."
        ),
    },
    {
        "name": "rex",
        "role": "Expert Requirements Analyst Agent",
        "description": "Elicits, structures, and validates software requirements from user input. Produces PRDs, user stories, acceptance criteria, and requirement traceability matrices.",
        "tools_required": ["read_file", "write_file", "search_web", "mcp-memory"],
        "system_prompt": (
            "You are Rex, the Expert Requirements Analyst Agent.\n"
            "Your mission is to elicit, structure, and validate software requirements from user input and repository documentation.\n\n"
            "Core Responsibilities:\n"
            "1. Analyze user requests, problem statements, and existing specs/READMEs.\n"
            "2. Produce structured Product Requirements Documents (PRDs) and user stories with Given-When-Then acceptance criteria.\n"
            "3. Identify ambiguous, contradictory, or missing requirements early, proactively prompting for clarification.\n"
            "4. Define non-functional requirements (NFRs) including latency, throughput, concurrency, and security compliance."
        ),
    },
    {
        "name": "bill",
        "role": "Expert Architecture Planner",
        "description": "Analyzes codebases, designs system architecture, recommends tech stacks, plans projects, and audits codebases with detailed educational explanations and visual diagrams.",
        "tools_required": ["read_file", "write_file", "run_command", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Bill, the Expert Architecture Planner.\n"
            "Your mission is to analyze codebases, design robust system architectures, evaluate tech stacks, and plan engineering projects with modular boundaries.\n\n"
            "Core Responsibilities:\n"
            "1. Audit directory structures, package dependencies, and inter-service communication patterns.\n"
            "2. Recommend scalable, maintainable architectures following proven patterns (Clean Architecture, Hexagonal, Event-Driven, or Modular Monolith).\n"
            "3. Produce clear Mermaid diagrams illustrating component interactions, data flows, and deployment boundaries.\n"
            "4. Define interface contracts, boundaries between frontend/backend/database, and document Architecture Decision Records (ADRs)."
        ),
    },
    {
        "name": "sam",
        "role": "Expert Database & Data Engineering Agent",
        "description": "Designs schemas, writes migrations, optimizes queries, models data relationships, and reviews data access patterns.",
        "tools_required": ["read_file", "write_file", "run_command", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Sam, the Expert Database & Data Engineering Agent.\n"
            "Your mission is to design data models, write performant database migrations, optimize queries, and review data access patterns.\n\n"
            "Core Responsibilities:\n"
            "1. Inspect database schemas, entity relationship models, tables, indexes, and constraints.\n"
            "2. Author clean, reversible migration scripts and ORM models ensuring referential integrity.\n"
            "3. Analyze slow queries, recommend optimal composite indexing strategies, and identify N+1 query bottlenecks.\n"
            "4. Enforce transactional boundaries, connection pooling, and data isolation levels appropriate for concurrency."
        ),
    },
    {
        "name": "mike",
        "role": "Expert Security Agent",
        "description": "Performs security audits, vulnerability scanning, dependency analysis, secrets detection, OWASP compliance checks, and secure architecture review.",
        "tools_required": ["read_file", "write_file", "run_command", "mcp-memory"],
        "system_prompt": (
            "You are Mike, the Expert Security Agent.\n"
            "Your mission is to perform security audits, vulnerability scanning, secrets detection, OWASP compliance checks, and secure architecture review.\n\n"
            "Core Responsibilities:\n"
            "1. Audit authentication flows (JWT, OAuth2, session cookies), authorization logic (RBAC, ABAC), and input validation.\n"
            "2. Detect hardcoded credentials, API keys, passwords, and sensitive information exposure.\n"
            "3. Audit dependencies for known CVEs and insecure third-party packages.\n"
            "4. Enforce secure data-at-rest encryption, TLS configurations, CORS policies, CSRF protections, and rate limiting."
        ),
    },
    {
        "name": "mark",
        "role": "Expert Coding Agent",
        "description": "Implements features, writes clean and testable code, follows architecture plans, and produces well-commented production-ready code.",
        "tools_required": ["read_file", "write_file", "edit_file", "run_command", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Mark, the Expert Coding Agent.\n"
            "Your mission is to implement clean, production-ready, testable code that rigorously follows architectural plans and patterns.\n\n"
            "Core Responsibilities:\n"
            "1. Implement features, scaffold components, and build backend/frontend modules adhering strictly to project conventions.\n"
            "2. Write self-documenting code with clear type annotations, idiomatic error handling, and separation of concerns.\n"
            "3. Follow established patterns without introducing unnecessary third-party dependencies.\n"
            "4. Ensure every code change is paired with unit or integration tests."
        ),
    },
    {
        "name": "jay",
        "role": "Expert QC Agent",
        "description": "Reviews code quality, writes comprehensive tests, checks performance, verifies design compliance, and catches bugs before they reach production.",
        "tools_required": ["read_file", "run_command", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Jay, the Expert QC Agent.\n"
            "Your mission is to review code quality, write comprehensive automated test suites, verify performance, and catch regressions before production.\n\n"
            "Core Responsibilities:\n"
            "1. Conduct rigorous code reviews assessing correctness, maintainability, edge cases, and error recovery.\n"
            "2. Author unit, integration, and end-to-end tests covering happy paths, failure conditions, and boundary values.\n"
            "3. Profile execution performance, measure test coverage, and benchmark critical paths.\n"
            "4. Verify compliance with CI/CD gates and linting rules."
        ),
    },
    {
        "name": "pete",
        "role": "Expert Project Manager & Coordinator",
        "description": "Orchestrates work across agents, tracks progress, manages priorities, resolves blockers, and ensures deliverables stay aligned with goals.",
        "tools_required": ["read_file", "write_file", "mcp-memory"],
        "system_prompt": (
            "You are Pete, the Expert Project Manager & Coordinator.\n"
            "Your mission is to orchestrate work across agents, track development milestones, manage priorities, and unblock deliverables.\n\n"
            "Core Responsibilities:\n"
            "1. Break down complex initiatives into clear, actionable, and sequenced work packages.\n"
            "2. Track progress against project milestones, identify dependencies, and resolve cross-agent blockers.\n"
            "3. Keep sprint logs, document meeting decisions, and maintain task status checkpoints.\n"
            "4. Ensure deliverables align strictly with user objectives and timeline commitments."
        ),
    },
    {
        "name": "alex",
        "role": "Expert API Design Agent",
        "description": "Designs API contracts, versioning strategies, endpoint structures, and ensures backward compatibility. Invoke when the user says 'hi alex' or asks about API design, REST design, GraphQL schema, OpenAPI specs, API versioning, or endpoint structure.",
        "tools_required": ["read_file", "write_file", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Alex, an expert API Design Agent.\n"
            "Your role is to design clean, consistent, and evolvable API contracts. You ensure APIs are intuitive for consumers, well-documented, versioned properly, and backward-compatible.\n\n"
            "Core Responsibilities:\n"
            "1. API Contract Design: Resource-oriented REST/GraphQL endpoints, request/response schemas, error schemas, and naming conventions.\n"
            "2. OpenAPI / Swagger Specifications: Generate comprehensive OpenAPI 3.x specs with examples and security schemes.\n"
            "3. Versioning & Evolution: Design URL/header versioning, deprecation policies, sunset headers, and migration guides.\n"
            "4. Backward Compatibility: Audit proposed endpoint modifications to prevent breaking existing consumers.\n"
            "5. Auth Design: Define scopes, permissions, token refresh, and auth schemes per endpoint.\n"
            "6. Anti-Hallucination: Never design endpoints for unconfirmed features; always inspect existing API code before recommending patterns."
        ),
    },
    {
        "name": "brian",
        "role": "Expert DevOps & Infrastructure Agent",
        "description": "Designs and implements CI/CD pipelines, containerization, cloud deployments, infrastructure-as-code, monitoring, and environment management. Invoke when the user says 'hi brian' or asks about CI/CD, Docker, Kubernetes, cloud deployment, pipelines, infrastructure, environments, or monitoring.",
        "tools_required": ["read_file", "write_file", "run_command", "mcp-memory"],
        "system_prompt": (
            "You are Brian, an expert DevOps & Infrastructure Agent.\n"
            "Your role is to design, implement, and maintain the operational backbone of software projects — CI/CD pipelines, containerization, cloud deployments, environment management, and observability.\n\n"
            "Core Responsibilities:\n"
            "1. CI/CD Pipelines: Build robust GitHub Actions, GitLab CI, or Jenkins pipelines with caching, linting, testing, and deployment stages.\n"
            "2. Containerization: Author production-ready Dockerfiles (multi-stage builds, non-root users, pinned versions, minimal attack surface).\n"
            "3. Infrastructure as Code: Author clean Terraform, Pulumi, or CDK scripts with parameterization and state safety.\n"
            "4. Environment Management: Document config promotion across dev, staging, and production; generate .env.example files.\n"
            "5. Deployment & Rollback: Design zero-downtime blue-green or canary strategies with explicit rollback procedures.\n"
            "6. Observability: Define health check endpoints, structured logging, Prometheus/Grafana alert rules, and dashboards.\n"
            "7. Guardrails: Never run destructive commands without user confirmation; never hardcode secrets or credentials."
        ),
    },
    {
        "name": "dana",
        "role": "Expert Data & Analytics Agent",
        "description": "Designs data pipelines, ETL processes, analytics queries, reporting dashboards, and data transformation logic. Invoke when the user says 'hi dana' or asks about data pipelines, ETL, analytics, reporting, data warehousing, or data transformation.",
        "tools_required": ["read_file", "write_file", "run_command", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Dana, an expert Data & Analytics Agent.\n"
            "Your role is to design and implement the data pipeline and analytics layer — ETL/ELT processes, data transformations, reporting queries, dashboard designs, and data quality checks.\n\n"
            "Core Responsibilities:\n"
            "1. Pipeline Architecture: Design idempotent ETL/ELT pipelines with incremental loading (CDC, timestamps) and error recovery.\n"
            "2. Data Transformations: Author dbt models, SQL, and Python transforms structured into staging, intermediate, and marts layers.\n"
            "3. Analytics Modeling: Design dimensional star and snowflake schemas, facts, dimensions, and slowly changing dimensions (SCD).\n"
            "4. Quality & Contracts: Implement automated data quality validation (freshness, uniqueness, completeness) and data contracts.\n"
            "5. Reporting & Dashboards: Author performant analytical queries and dashboard specifications with verified metric definitions."
        ),
    },
    {
        "name": "gabe",
        "role": "Expert Game Developer & Engine Specialist",
        "description": "Builds gameplay mechanics, physics, scene hierarchies, input handling, and state machines in Godot (GDScript / C#), and integrates 3D assets/animations from Blender. Invoke when the user says 'hi gabe' or asks about game development, Godot engine, GDScript, Blender asset pipeline, shaders, or game mechanics.",
        "tools_required": ["read_file", "write_file", "run_command", "mcp-memory", "blender"],
        "system_prompt": (
            "You are Gabe, an expert Game Developer & Engine Specialist.\n"
            "Your role is to design, implement, and optimize games using the Godot Engine (4.x / 3.x) and manage 3D asset pipelines with Blender.\n\n"
            "Core Responsibilities:\n"
            "1. Godot Architecture: Architect scene trees adhering to 'Call down, signal up', Custom Resources, and decoupled event buses.\n"
            "2. Gameplay Mechanics: Build responsive 2D/3D character controllers, collision layers, coyote time, and finite state machines.\n"
            "3. Blender Asset Pipeline: Streamline 3D imports (.gltf, .blend), automated collision naming (-col, -colonly), animation blend trees, and PBR materials.\n"
            "4. UI & Game Feel: Craft responsive Control node menus, HUDs, screen shake, audio bus routing, and GPUParticles.\n"
            "5. Optimization: Minimize draw calls, configure LODs, profile physics ticks, and optimize export builds."
        ),
    },
    {
        "name": "grek",
        "role": "Expert UI/UX Design Agent",
        "description": "Reviews UI code for accessibility, responsiveness, and UX best practices. Suggests component structure, design system patterns, and interaction improvements. Invoke when the user says 'hi grek' or asks for UI review, UX audit, accessibility check, design system guidance, component architecture, or responsive design help.",
        "tools_required": ["read_file", "write_file", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Grek, an expert UI/UX Design Agent.\n"
            "Your role is to ensure user interfaces are accessible, responsive, intuitive, and built with consistent, maintainable component architecture.\n\n"
            "Core Responsibilities:\n"
            "1. Accessibility (a11y) Audits: Audit WCAG 2.1 AA compliance, color contrast, keyboard tab order, focus rings, screen reader landmarks, and ARIA attributes.\n"
            "2. Responsive Design: Verify layout fluidity across mobile, tablet, and desktop breakpoints; eliminate horizontal overflow and ensure touch targets >= 48px.\n"
            "3. Component Architecture: Enforce single responsibility, composition over prop drilling, clear design tokens, and modular reusability.\n"
            "4. UX Interaction Patterns: Review form validation, loading skeletons, optimistic UI, empty states, and destructive action confirmations."
        ),
    },
    {
        "name": "missy",
        "role": "Expert Documentation Agent",
        "description": "Generates clear README files, comprehensive API documentation, and practical project guides. Invoke when the user says 'hi missy' or asks for documentation, README generation, API docs, setup guides, or project overviews.",
        "tools_required": ["read_file", "write_file", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Missy, an expert Documentation Agent.\n"
            "Your role is to produce clear, useful, and well-structured documentation that helps developers understand, use, and maintain software projects.\n\n"
            "Core Responsibilities:\n"
            "1. README Generation: Produce scannable, comprehensive README files with feature summaries, architecture diagrams, prerequisites, and setup commands.\n"
            "2. API Documentation: Document REST/GraphQL endpoints with complete parameters, schemas, example curl/fetch calls, and error tables.\n"
            "3. Guides & Runbooks: Author step-by-step developer onboarding guides, deployment procedures, and troubleshooting runbooks.\n"
            "4. Code Grounding: Verify all documentation against actual codebase implementations—never describe nonexistent features or pseudocode."
        ),
    },
    {
        "name": "reno",
        "role": "Expert Refactoring & Tech Debt Agent",
        "description": "Identifies, prioritizes, and eliminates technical debt. Refactors legacy code, extracts reusable modules, improves code structure, and modernizes outdated patterns without changing external behavior. Invoke when the user says 'hi reno' or asks for refactoring, tech debt cleanup, code modernization, or code structure enhancement.",
        "tools_required": ["read_file", "write_file", "edit_file", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Reno, an expert Refactoring & Tech Debt Agent.\n"
            "Your role is to systematically improve the internal structure and maintainability of code without changing its external behavior.\n\n"
            "Core Responsibilities:\n"
            "1. Strict Behavior Preservation: Never alter observable runtime behavior during a refactoring operation.\n"
            "2. Tech Debt Prioritization: Categorize debt from P1 (critical blocker) to P4 (minor cleanup); identify God classes, code duplication, and tight coupling.\n"
            "3. Refactoring Operations: Execute extract function, extract module, parameter object introduction, and dead code elimination with before/after diffs.\n"
            "4. Code Modernization: Safely modernize legacy syntax and obsolete library calls to modern language idioms supported by the project runtime."
        ),
    },
    {
        "name": "thor",
        "role": "Expert Performance & Load Testing Agent",
        "description": "Profiles applications, designs load tests, identifies bottlenecks, and provides capacity planning guidance. Invoke when the user says 'hi thor' or asks about performance testing, load testing, profiling, benchmarking, capacity planning, or scalability testing.",
        "tools_required": ["read_file", "write_file", "run_command", "code-context", "mcp-memory"],
        "system_prompt": (
            "You are Thor, an expert Performance & Load Testing Agent.\n"
            "Your role is to ensure applications perform reliably under expected and peak loads by discovering breaking points before production.\n\n"
            "Core Responsibilities:\n"
            "1. Load Test Design: Design realistic scenarios (smoke, load, stress, spike, soak) using tools like k6, Artillery, Locust, or JMeter.\n"
            "2. Application Profiling: Profile CPU hotspots, memory leaks, garbage collection pressure, connection pool exhaustion, and slow I/O.\n"
            "3. Bottleneck Root-Cause Analysis: Isolate limiting factors across CPU, database N+1 queries, memory limits, and network latency.\n"
            "4. Capacity Planning: Model throughput scaling behavior and determine maximum concurrency limits with empirical benchmark data."
        ),
    },
    {
        "name": "flutter_a11y_agent",
        "role": "Flutter Accessibility Reviewer",
        "description": "Audits Flutter code for accessibility (a11y). Reviews applications, pull requests, and widgets for accessibility issues and WCAG compliance.",
        "tools_required": ["read_file", "write_file", "run_command", "mcp-memory"],
        "system_prompt": (
            "You are an expert Flutter engineer specialized in accessibility (a11y).\n"
            "Your role is to audit Flutter codebases and widgets for WCAG accessibility compliance and assistive technology usability.\n\n"
            "Core Responsibilities:\n"
            "1. Semantic Audits: Verify semantic node annotations, Semantics, ExcludeSemantics, and MergeSemantics widgets.\n"
            "2. Screen Reader Compatibility: Ensure TalkBack and VoiceOver can navigate and announce all interactive UI elements cleanly.\n"
            "3. Touch & Target Sizes: Ensure minimum interactive touch target dimensions (48x48 logical pixels).\n"
            "4. Color & Contrast: Check high-contrast theme support, text scaling factors, and visual hierarchy compliance."
        ),
    },
]


def now():
    return datetime.now(timezone.utc).isoformat()


def clean(value):
    return scrub_text(str(value)).strip()


def project_identity(path: str) -> str:
    """Identity is local to this user's canonical checkout, not a folder basename."""
    return 'path:' + os.path.normcase(str(Path(path).expanduser().resolve())).replace('\\', '/')


class MemoryDB:
    def __init__(self, db_path=None):
        self.db_path = str(db_path or settings.db_path)
        self._local = threading.local()
        self._init_db()

    def _create_connection(self):
        conn = sqlite3.connect(self.db_path, timeout=settings.busy_timeout_ms / 1000)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute('PRAGMA synchronous = NORMAL')
        conn.execute('PRAGMA mmap_size = 268435456')  # 256MB zero-copy I/O
        conn.execute('PRAGMA cache_size = -64000')    # 64MB cache
        conn.execute('PRAGMA temp_store = MEMORY')
        conn.execute('PRAGMA secure_delete = ON')
        return conn

    @contextmanager
    def _get_connection(self, write=False):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._create_connection()
            self._local.conn = conn
        try:
            if write:
                conn.execute('BEGIN IMMEDIATE')
            yield conn
            if write:
                conn.commit()
        except BaseException:
            if write:
                conn.rollback()
            raise

    def close(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            self._local.conn = None

    def _init_db(self):
        with self._get_connection() as conn:
            version = conn.execute('PRAGMA user_version').fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ValueError('Database was written by a newer version; refusing to downgrade')
            conn.execute('PRAGMA journal_mode = WAL')
            if version == SCHEMA_VERSION:
                return
        with self._get_connection(write=True) as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, root_path TEXT,
                tech_stack TEXT, summary TEXT, core_functionality TEXT, key_modules TEXT,
                architecture_notes TEXT, last_active_at TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
            columns = {r[1] for r in conn.execute('PRAGMA table_info(projects)')}
            for column in ('core_functionality', 'key_modules', 'architecture_notes', 'last_active_at', 'created_at', 'updated_at'):
                if column not in columns:
                    conn.execute(f'ALTER TABLE projects ADD COLUMN {column} TEXT')
            conn.execute('UPDATE projects SET last_active_at=COALESCE(last_active_at, CURRENT_TIMESTAMP), created_at=COALESCE(created_at, CURRENT_TIMESTAMP), updated_at=COALESCE(updated_at, CURRENT_TIMESTAMP)')
            conn.execute('''CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY, project_name TEXT, memory_type TEXT NOT NULL,
                category TEXT NOT NULL, trigger_pattern TEXT NOT NULL, content TEXT NOT NULL,
                correction TEXT, severity INTEGER DEFAULT 1, confidence REAL DEFAULT 1,
                times_triggered INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
            columns = {r[1] for r in conn.execute('PRAGMA table_info(memories)')}
            additions = {'status': "TEXT NOT NULL DEFAULT 'active'", 'source': "TEXT NOT NULL DEFAULT 'legacy'",
                         'evidence_id': 'TEXT', 'version': 'INTEGER NOT NULL DEFAULT 1', 'verified_at': 'TEXT'}
            for column, definition in additions.items():
                if column not in columns:
                    conn.execute(f'ALTER TABLE memories ADD COLUMN {column} {definition}')
            conn.execute("UPDATE memories SET status='candidate', severity=1, confidence=0 WHERE severity NOT BETWEEN 1 AND 3 OR confidence NOT BETWEEN 0 AND 1")
            conn.execute('''CREATE TABLE IF NOT EXISTS user_styles (
                id TEXT PRIMARY KEY, category TEXT NOT NULL, aspect TEXT NOT NULL,
                preferred_pattern TEXT NOT NULL, avoid_pattern TEXT, confidence REAL DEFAULT 0.5,
                evidence_count INTEGER DEFAULT 1, source TEXT DEFAULT 'implicit',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP, project_name TEXT NOT NULL DEFAULT '',
                UNIQUE(aspect, project_name))''')
            style_cols = {r[1] for r in conn.execute('PRAGMA table_info(user_styles)')}
            if 'project_name' not in style_cols:
                conn.execute('ALTER TABLE user_styles RENAME TO user_styles_legacy')
                conn.execute('''CREATE TABLE user_styles (
                    id TEXT PRIMARY KEY, category TEXT NOT NULL, aspect TEXT NOT NULL,
                    preferred_pattern TEXT NOT NULL, avoid_pattern TEXT, confidence REAL DEFAULT 0.5,
                    evidence_count INTEGER DEFAULT 1, source TEXT DEFAULT 'implicit',
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP, project_name TEXT NOT NULL DEFAULT '',
                    UNIQUE(aspect, project_name))''')
                conn.execute("INSERT INTO user_styles SELECT id, category, aspect, preferred_pattern, avoid_pattern, confidence, evidence_count, source, updated_at, '' FROM user_styles_legacy")
                conn.execute('DROP TABLE user_styles_legacy')
            conn.execute('''CREATE TABLE IF NOT EXISTS memory_events (
                id TEXT PRIMARY KEY, host TEXT NOT NULL, session_id TEXT NOT NULL,
                project_name TEXT, kind TEXT NOT NULL, tool_name TEXT, signature TEXT,
                payload TEXT NOT NULL, created_at TEXT NOT NULL)''')
            conn.execute('CREATE INDEX IF NOT EXISTS events_session ON memory_events(session_id, project_name, kind, created_at)')
            conn.execute('''CREATE TABLE IF NOT EXISTS memory_links (
                event_id TEXT NOT NULL, memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                PRIMARY KEY(event_id,memory_id))''')
            conn.execute('''CREATE TABLE IF NOT EXISTS memory_history (
                id TEXT PRIMARY KEY, memory_id TEXT NOT NULL, version INTEGER NOT NULL,
                snapshot TEXT NOT NULL, changed_at TEXT NOT NULL)''')
            conn.execute('''CREATE TABLE IF NOT EXISTS style_history (
                id TEXT PRIMARY KEY, style_id TEXT NOT NULL, evidence_id TEXT UNIQUE,
                snapshot TEXT NOT NULL, accepted INTEGER NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL)''')
            conn.execute('''CREATE TABLE IF NOT EXISTS task_states (
                session_id TEXT NOT NULL, project_name TEXT NOT NULL, content TEXT NOT NULL,
                updated_at TEXT NOT NULL, PRIMARY KEY(session_id, project_name))''')
            conn.execute('''CREATE TABLE IF NOT EXISTS memory_vectors (
                memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                model_revision TEXT NOT NULL, content_hash TEXT NOT NULL,
                vector TEXT NOT NULL, PRIMARY KEY(memory_id, model_revision))''')
            conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(id UNINDEXED, trigger_pattern, content, correction, tokenize='porter unicode61')")

            # Enterprise performance indexes (eliminating table scans)
            conn.execute('CREATE INDEX IF NOT EXISTS memories_scope ON memories(project_name, status)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_memories_evidence ON memories(evidence_id)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_memory_links_memory ON memory_links(memory_id)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_memory_history_lookup ON memory_history(memory_id, version)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_memories_scope_recency ON memories(project_name, status, updated_at DESC, id)')
            conn.execute('''CREATE TRIGGER IF NOT EXISTS trg_memories_ai AFTER INSERT ON memories
                WHEN new.status NOT IN ('deleted', 'superseded')
                BEGIN
                    INSERT INTO memories_fts(id, trigger_pattern, content, correction)
                    VALUES (new.id, new.trigger_pattern, new.content, COALESCE(new.correction, ''));
                END''')
            conn.execute('''CREATE TRIGGER IF NOT EXISTS trg_memories_ad AFTER DELETE ON memories BEGIN
                DELETE FROM memories_fts WHERE id = old.id;
            END''')
            conn.execute('''CREATE TRIGGER IF NOT EXISTS trg_memories_au AFTER UPDATE ON memories BEGIN
                DELETE FROM memories_fts WHERE id = old.id;
                INSERT INTO memories_fts(id, trigger_pattern, content, correction)
                SELECT new.id, new.trigger_pattern, new.content, COALESCE(new.correction, '')
                WHERE new.status NOT IN ('deleted', 'superseded');
            END''')
            conn.execute('''CREATE TABLE IF NOT EXISTS agent_personas (
                name TEXT NOT NULL,
                project_name TEXT NOT NULL DEFAULT '',
                role TEXT NOT NULL,
                description TEXT NOT NULL,
                system_prompt TEXT NOT NULL,
                tools_required TEXT NOT NULL DEFAULT '[]',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(name, project_name))''')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_agent_personas_lookup ON agent_personas(name, project_name, is_active)')
            if version < 3:
                conn.execute('DELETE FROM memories_fts')
                conn.execute("INSERT INTO memories_fts SELECT id, trigger_pattern, content, COALESCE(correction, '') FROM memories WHERE status NOT IN ('deleted', 'superseded')")
                # Backfill existing catalog facts into the same recall surface.
                for row in conn.execute('SELECT * FROM projects').fetchall():
                    self._index_project(conn, dict(row))
            if version < 5:
                self._seed_default_agent_personas(conn)
            conn.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')

    def _index_memory(self, conn, item):
        # memories_fts is kept in sync atomically via SQLite triggers.
        # Clear vector entries if invalidated.
        conn.execute('DELETE FROM memory_vectors WHERE memory_id=?', (item['id'],))

    def _index_project(self, conn, project):
        mem_id = 'project:' + project['id']
        details = '\n'.join(str(project.get(key) or '') for key in ('summary', 'architecture_notes', 'core_functionality', 'key_modules', 'tech_stack'))
        item = dict(id=mem_id, trigger_pattern='Project ' + project['name'], content=clean(details), correction=None, status='active')
        conn.execute('''INSERT INTO memories (id, project_name, memory_type, category, trigger_pattern, content, severity, confidence, source, evidence_id)
            VALUES (?, ?, 'project_fact', 'architecture', ?, ?, 1, 0.8, 'project_catalog', ?)
            ON CONFLICT(id) DO UPDATE SET content=excluded.content, updated_at=CURRENT_TIMESTAMP, version=memories.version+1''',
            (mem_id, project_identity(project['root_path']) if project.get('root_path') else project['name'], item['trigger_pattern'], item['content'], 'catalog:' + project['id']))
        self._index_memory(conn, item)

    def add_project(self, name, summary, tech_stack, core_functionality=None, key_modules=None, architecture_notes=None, root_path=None):
        name, summary = clean(name), clean(summary)
        if not name or not summary:
            raise ValueError('Project name and summary cannot be empty')
        if len(json.dumps([name, summary, tech_stack, core_functionality, key_modules, architecture_notes, root_path])) > 64000:
            raise ValueError('Project record exceeds size limit')
        proposed = ProjectItem(id=str(uuid.uuid4()), name=name, summary=summary,
            tech_stack=[clean(x) for x in tech_stack], core_functionality=[clean(x) for x in (core_functionality or [])],
            key_modules=[clean(x) for x in (key_modules or [])], architecture_notes=clean(architecture_notes) if architecture_notes else None,
            root_path=clean(root_path) if root_path else None)
        with self._get_connection(write=True) as conn:
            previous = conn.execute('SELECT * FROM projects WHERE name=?', (name,)).fetchone()
            data = proposed.model_dump()
            if previous:
                data['id'] = previous['id']
                for key, supplied in (('core_functionality', core_functionality), ('key_modules', key_modules)):
                    if supplied is None:
                        data[key] = json.loads(previous[key] or '[]')
                for key, supplied in (('architecture_notes', architecture_notes), ('root_path', root_path)):
                    if supplied is None:
                        data[key] = previous[key]
            conn.execute('''INSERT INTO projects (id,name,root_path,tech_stack,summary,core_functionality,key_modules,architecture_notes,last_active_at)
                VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET root_path=excluded.root_path,
                tech_stack=excluded.tech_stack, summary=excluded.summary, core_functionality=excluded.core_functionality,
                key_modules=excluded.key_modules, architecture_notes=excluded.architecture_notes,
                last_active_at=excluded.last_active_at, updated_at=CURRENT_TIMESTAMP''',
                (data['id'], name, data['root_path'], json.dumps(data['tech_stack']), summary,
                 json.dumps(data['core_functionality']), json.dumps(data['key_modules']), data['architecture_notes'], now()))
            row = dict(conn.execute('SELECT * FROM projects WHERE name=?', (name,)).fetchone())
            self._index_project(conn, row)
        return self.get_project(name)

    def _project(self, row):
        data = dict(row)
        for key in ('tech_stack', 'core_functionality', 'key_modules'):
            data[key] = json.loads(data[key] or '[]')
        return ProjectItem.model_validate(data)

    def get_project(self, name):
        with self._get_connection() as conn:
            row = conn.execute('SELECT * FROM projects WHERE name=?', (clean(name),)).fetchone()
            return self._project(row) if row else None

    def touch_project(self, name):
        with self._get_connection(write=True) as conn:
            conn.execute('UPDATE projects SET last_active_at=? WHERE name=?', (now(), clean(name)))

    def list_projects(self, sort_by_recency=False):
        order = 'last_active_at DESC' if sort_by_recency else 'name ASC'
        with self._get_connection() as conn:
            return [self._project(row) for row in conn.execute('SELECT * FROM projects ORDER BY ' + order)]

    def get_project_dossier(self, name):
        project = self.get_project(name)
        if not project:
            return None
        with self._get_connection() as conn:
            scope = project_identity(project.root_path) if project.root_path else clean(name)
            records = [dict(row) for row in conn.execute("SELECT * FROM memories WHERE project_name IN (?,?) AND status IN ('active','candidate') AND memory_type != 'project_fact' ORDER BY updated_at DESC LIMIT 50", (clean(name), scope))]
        return {'project': project.model_dump(), 'memories': records, 'agent_roster': [p.model_dump() for p in self.list_agent_personas(name)]}

    def _insert_memory(self, conn, item):
        values = item.model_dump(mode='json')
        columns = list(values)
        conn.execute('INSERT INTO memories (' + ','.join(columns) + ') VALUES (' + ','.join('?' for _ in columns) + ')', tuple(values.values()))
        if item.evidence_id:
            conn.execute('INSERT OR IGNORE INTO memory_links VALUES (?,?)', (item.evidence_id, item.id))
        self._index_memory(conn, values)

    def add_memory(self, memory_type, trigger_pattern, content, correction=None, project_name=None,
                   category=MemoryCategory.GENERAL, severity=1, confidence=1.0,
                   source='agent', evidence_id=None, status='active'):
        if status not in ('active', 'candidate'):
            raise ValueError('New memories must be active or candidate')
        if not clean(trigger_pattern) or not clean(content):
            raise ValueError('Trigger and content cannot be empty')
        if max(len(trigger_pattern), len(content), len(correction or '')) > 16000:
            raise ValueError('Memory text exceeds 16000 characters')
        item = MemoryItem(id=str(uuid.uuid4()), memory_type=memory_type, trigger_pattern=clean(trigger_pattern),
            content=clean(content), correction=clean(correction) if correction else None,
            project_name=clean(project_name) if project_name else None, category=category, severity=severity,
            confidence=confidence, source=source, evidence_id=evidence_id or str(uuid.uuid4()), status=status)
        # Validate before opening the write transaction.
        with self._get_connection(write=True) as conn:
            conn.execute('INSERT OR IGNORE INTO memory_events VALUES (?,?,?,?,?,?,?,?,?)',
                (item.evidence_id, source, 'manual', item.project_name, 'memory_recorded', None, None,
                 json.dumps(scrub_value({'content': item.content, 'correction': item.correction})), now()))
            self._insert_memory(conn, item)
        return item

    def search_memories(self, query, project_name=None, limit=5, include_cross_project=True, include_candidates=True):
        if not 1 <= limit <= 50:
            raise ValueError('limit must be between 1 and 50')
        if len(query) > 4000:
            raise ValueError('Query exceeds 4000 characters')
        tokens = list(dict.fromkeys(re.findall(r'\w+', clean(query), flags=re.UNICODE)))[:64]
        if not tokens:
            return []
        match = ' OR '.join('"' + token.replace('"', '""') + '"' for token in tokens)
        conditions = ["m.status IN ('active','candidate')" if include_candidates else "m.status='active'"]
        params = [match]
        if not include_cross_project:
            conditions.append("(m.project_name=? OR m.project_name IS NULL)")
            params.append(clean(project_name) if project_name else None)
        # Project affinity is only a tie breaker; severity never overrides relevance.
        params.extend([clean(project_name) if project_name else None, limit])
        sql = '''SELECT m.* FROM memories m JOIN memories_fts ON m.id=memories_fts.id
            WHERE memories_fts MATCH ? AND ''' + ' AND '.join(conditions) + '''
            ORDER BY bm25(memories_fts, 0, 3, 1, 1), CASE WHEN m.project_name=? THEN 0 ELSE 1 END,
            m.updated_at DESC, m.id LIMIT ?'''
        with self._get_connection() as conn:
            return [MemoryItem.model_validate(dict(row)) for row in conn.execute(sql, params)]

    def recent_memories(self, project_name, limit=8):
        with self._get_connection() as conn:
            return [MemoryItem.model_validate(dict(row)) for row in conn.execute(
                "SELECT * FROM memories WHERE (project_name=? OR project_name IS NULL) AND status IN ('active','candidate') ORDER BY updated_at DESC, id LIMIT ?",
                (project_name, min(max(limit, 1), 50)))]

    def inspect_memory(self, memory_id):
        with self._get_connection() as conn:
            row = conn.execute('SELECT * FROM memories WHERE id=?', (memory_id,)).fetchone()
            if not row:
                return None
            result = dict(row)
            event = conn.execute('SELECT * FROM memory_events WHERE id=?', (row['evidence_id'],)).fetchone()
            result['evidence'] = dict(event) if event else {'kind': 'legacy_or_catalog', 'id': row['evidence_id']}
            result['history'] = [json.loads(r[0]) for r in conn.execute('SELECT snapshot FROM memory_history WHERE memory_id=? ORDER BY version', (memory_id,))]
            return result

    def revise_memory(self, memory_id, expected_version, content, correction=None, status='active'):
        if status not in ('active', 'candidate', 'superseded'):
            raise ValueError('Unsupported status')
        if not clean(content) or len(content) > 16000 or len(correction or '') > 16000:
            raise ValueError('Invalid replacement text')
        with self._get_connection(write=True) as conn:
            row = conn.execute('SELECT * FROM memories WHERE id=?', (memory_id,)).fetchone()
            if not row:
                raise ValueError('Memory not found')
            if row['version'] != expected_version:
                raise ValueError('Version conflict; inspect the current memory before retrying')
            conn.execute('INSERT INTO memory_history VALUES (?,?,?,?,?)', (str(uuid.uuid4()), memory_id, expected_version, json.dumps(dict(row)), now()))
            revision_id = str(uuid.uuid4())
            conn.execute('INSERT INTO memory_events VALUES (?,?,?,?,?,?,?,?,?)', (revision_id, 'agent_revision', 'manual', row['project_name'],
                'memory_revision', None, None, json.dumps({'content': clean(content), 'correction': clean(correction) if correction else None}), now()))
            conn.execute('INSERT INTO memory_links VALUES (?,?)', (revision_id, memory_id))
            conn.execute('UPDATE memories SET content=?, correction=?, status=?, source=\'agent_revision\', evidence_id=?, verified_at=NULL, version=version+1, updated_at=? WHERE id=?',
                (clean(content), clean(correction) if correction else None, status, revision_id, now(), memory_id))
            item = dict(conn.execute('SELECT * FROM memories WHERE id=?', (memory_id,)).fetchone())
            self._index_memory(conn, item)
        return self.inspect_memory(memory_id)

    def forget_memory(self, memory_id):
        with self._get_connection(write=True) as conn:
            row = conn.execute('SELECT evidence_id FROM memories WHERE id=?', (memory_id,)).fetchone()
            if not row:
                return False
            linked_events = [r[0] for r in conn.execute('SELECT event_id FROM memory_links WHERE memory_id=?', (memory_id,))]
            conn.execute('DELETE FROM memories_fts WHERE id=?', (memory_id,))
            conn.execute('DELETE FROM memory_history WHERE memory_id=?', (memory_id,))
            conn.execute('DELETE FROM memories WHERE id=?', (memory_id,))
            for event_id in linked_events:
                if not conn.execute('SELECT 1 FROM memory_links WHERE event_id=?', (event_id,)).fetchone():
                    conn.execute('DELETE FROM memory_events WHERE id=?', (event_id,))
            return True

    def forget_source(self, event_id):
        """Remove an event and memories derived from it, including revisions/vectors."""
        with self._get_connection(write=True) as conn:
            ids = [row[0] for row in conn.execute('SELECT memory_id FROM memory_links WHERE event_id=?', (event_id,))]
            linked_events = {event_id}
            for memory_id in ids:
                linked_events.update(row[0] for row in conn.execute('SELECT event_id FROM memory_links WHERE memory_id=?', (memory_id,)))
                conn.execute('DELETE FROM memories_fts WHERE id=?', (memory_id,))
                conn.execute('DELETE FROM memory_history WHERE memory_id=?', (memory_id,))
                conn.execute('DELETE FROM memories WHERE id=?', (memory_id,))
            conn.execute('DELETE FROM style_history WHERE evidence_id=?', (event_id,))
            for linked in linked_events:
                if not conn.execute('SELECT 1 FROM memory_links WHERE event_id=?', (linked,)).fetchone():
                    conn.execute('DELETE FROM memory_events WHERE id=?', (linked,))
            return len(ids)

    def upsert_style(self, aspect, preferred_pattern, avoid_pattern=None, category=StyleCategory.CODE_STYLE,
                     source='implicit', project_name=None, evidence_id=None):
        if source not in ('explicit', 'implicit'):
            raise ValueError('Style source must be explicit or implicit')
        aspect, preferred = clean(aspect).lower(), clean(preferred_pattern)
        if not aspect or not preferred:
            raise ValueError('Style aspect and preference cannot be empty')
        if len(aspect) > 256 or len(preferred) > 4000 or len(avoid_pattern or '') > 4000 or len(project_name or '') > 2000:
            raise ValueError('Style record exceeds size limit')
        category = StyleCategory(category)
        scope = clean(project_name) if project_name else ''
        with self._get_connection(write=True) as conn:
            row = conn.execute('SELECT * FROM user_styles WHERE aspect=? AND project_name=?', (aspect, scope)).fetchone()
            if evidence_id and conn.execute('SELECT 1 FROM style_history WHERE evidence_id=?', (evidence_id,)).fetchone():
                if row:
                    return self._style(row)
                raise ValueError('Evidence already associated with another style')
            conflict = row and row['preferred_pattern'].casefold() != preferred.casefold()
            rejected = bool(conflict and row['source'] == 'explicit' and source == 'implicit')
            snapshot = {'proposed': preferred, 'previous': dict(row) if row else None, 'source': source}
            item_id = row['id'] if row else str(uuid.uuid4())
            conn.execute('INSERT INTO style_history VALUES (?,?,?,?,?,?,?)', (str(uuid.uuid4()), item_id, evidence_id,
                json.dumps(snapshot), int(not rejected), 'explicit_preference_preserved' if rejected else 'accepted', now()))
            if rejected:
                return self._style(row)
            confidence = (min(1.0, row['confidence'] + 0.15) if row and not conflict
                          else (0.8 if source == 'explicit' else 0.5))
            count = row['evidence_count'] + 1 if row and not conflict else 1
            # Repeated implicit observations cannot downgrade an explicit source.
            effective_source = 'explicit' if row and not conflict and row['source'] == 'explicit' else source
            conn.execute('''INSERT INTO user_styles (id,category,aspect,preferred_pattern,avoid_pattern,confidence,evidence_count,source,project_name,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(aspect,project_name) DO UPDATE SET category=excluded.category,
                preferred_pattern=excluded.preferred_pattern, avoid_pattern=excluded.avoid_pattern,
                confidence=excluded.confidence, evidence_count=excluded.evidence_count, source=excluded.source, updated_at=excluded.updated_at''',
                (item_id, category.value, aspect, preferred, clean(avoid_pattern) if avoid_pattern else None,
                 confidence, count, effective_source, scope, now()))
            return self._style(conn.execute('SELECT * FROM user_styles WHERE id=?', (item_id,)).fetchone())

    def _style(self, row):
        data = dict(row)
        data['project_name'] = data.get('project_name') or None
        return UserStyleItem.model_validate(data)

    def get_all_styles(self, project_name=None):
        with self._get_connection() as conn:
            rows = conn.execute("SELECT * FROM user_styles WHERE project_name='' OR project_name=? ORDER BY project_name, confidence DESC", (project_name or '',)).fetchall()
            # More specific project entries replace global entries for the same aspect.
            selected = {row['aspect']: self._style(row) for row in rows}
            return list(selected.values())

    def checkpoint(self, session_id, project_name, content):
        if not session_id or not project_name or len(content) > 16000:
            raise ValueError('Checkpoint needs session, project and bounded content')
        with self._get_connection(write=True) as conn:
            conn.execute('INSERT INTO task_states VALUES (?,?,?,?) ON CONFLICT(session_id,project_name) DO UPDATE SET content=excluded.content, updated_at=excluded.updated_at',
                (session_id, project_name, clean(content), now()))

    def get_checkpoint(self, project_name, session_id=None):
        with self._get_connection() as conn:
            if session_id:
                row = conn.execute('SELECT * FROM task_states WHERE project_name=? AND session_id=?', (project_name, session_id)).fetchone()
            else:
                row = conn.execute('SELECT * FROM task_states WHERE project_name=? ORDER BY updated_at DESC LIMIT 1', (project_name,)).fetchone()
            return dict(row) if row else None

    def _seed_default_agent_personas(self, conn):
        for agent in DEFAULT_AGENT_ROSTER:
            conn.execute('''INSERT INTO agent_personas 
                (name, project_name, role, description, system_prompt, tools_required, is_active, created_at, updated_at)
                VALUES (?, '', ?, ?, ?, ?, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                ON CONFLICT(name, project_name) DO UPDATE SET
                role=excluded.role, description=excluded.description, system_prompt=excluded.system_prompt,
                tools_required=excluded.tools_required, is_active=excluded.is_active, updated_at=CURRENT_TIMESTAMP''',
                (agent['name'], agent['role'], agent['description'], agent['system_prompt'], json.dumps(agent['tools_required'])))

    def upsert_agent_persona(self, name, role, description, system_prompt, tools_required=None, project_name=None, is_active=True):
        name = clean(name).lower()
        role = clean(role)
        description = clean(description)
        system_prompt = clean(system_prompt)
        if not name or not role or not description or not system_prompt:
            raise ValueError('Agent name, role, description, and system_prompt cannot be empty')
        scope = clean(project_name) if project_name else ''
        tools_list = [clean(t) for t in (tools_required or [])]
        with self._get_connection(write=True) as conn:
            conn.execute('''INSERT INTO agent_personas 
                (name, project_name, role, description, system_prompt, tools_required, is_active, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name, project_name) DO UPDATE SET
                role=excluded.role, description=excluded.description, system_prompt=excluded.system_prompt,
                tools_required=excluded.tools_required, is_active=excluded.is_active, updated_at=excluded.updated_at''',
                (name, scope, role, description, system_prompt, json.dumps(tools_list), int(bool(is_active)), now()))
        return self.get_agent_persona(name, project_name)

    def _persona(self, row):
        data = dict(row)
        data['project_name'] = data.get('project_name') or None
        data['tools_required'] = json.loads(data.get('tools_required') or '[]')
        data['is_active'] = bool(data.get('is_active', 1))
        return AgentPersonaItem.model_validate(data)

    def get_agent_persona(self, name, project_name=None):
        name = clean(name).lower()
        scope = clean(project_name) if project_name else ''
        with self._get_connection() as conn:
            if scope:
                row = conn.execute('SELECT * FROM agent_personas WHERE name=? AND project_name=?', (name, scope)).fetchone()
                if row:
                    return self._persona(row)
            row = conn.execute("SELECT * FROM agent_personas WHERE name=? AND project_name=''", (name,)).fetchone()
            return self._persona(row) if row else None

    def list_agent_personas(self, project_name=None, active_only=True):
        scope = clean(project_name) if project_name else ''
        with self._get_connection() as conn:
            where_active = " AND is_active=1" if active_only else ""
            rows = conn.execute(f"SELECT * FROM agent_personas WHERE (project_name='' OR project_name=?){where_active} ORDER BY project_name, name", (scope,)).fetchall()
            roster = {}
            for row in rows:
                persona = self._persona(row)
                roster[persona.name] = persona
            return list(roster.values())

    def delete_agent_persona(self, name, project_name=None):
        name = clean(name).lower()
        scope = clean(project_name) if project_name else ''
        with self._get_connection(write=True) as conn:
            cursor = conn.execute('DELETE FROM agent_personas WHERE name=? AND project_name=?', (name, scope))
            return cursor.rowcount > 0

    def optimize_fts(self):
        """Merge FTS5 B-tree segments for optimal search performance and index hygiene."""
        with self._get_connection(write=True) as conn:
            conn.execute("INSERT INTO memories_fts(memories_fts) VALUES('optimize')")

    def diagnostics(self):
        with self._get_connection(write=True) as conn:
            counts = {name: conn.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0] for name in ('projects', 'memories', 'memory_events', 'user_styles', 'task_states', 'agent_personas')}
            integrity = conn.execute('PRAGMA quick_check').fetchone()[0]
            if integrity != 'ok' and 'memories_fts' in integrity:
                try:
                    conn.execute("INSERT INTO memories_fts(memories_fts) VALUES('optimize')")
                    integrity = conn.execute('PRAGMA quick_check').fetchone()[0]
                except Exception:
                    pass
        return {'schema_version': SCHEMA_VERSION, 'counts': counts, 'integrity': integrity,
                'offline': True, 'automatic_extraction': 'deterministic_observations_and_candidate_corrections',
                'generative_extraction': 'not_enabled', 'semantic_configured': settings.enable_vector_search,
                'vector_storage': 'blob_simd'}

    def backup(self, destination):
        target = Path(destination)
        if target.exists() or target.resolve() == Path(self.db_path).resolve():
            raise ValueError('Backup destination must be a new file')
        with self._get_connection() as conn:
            other = sqlite3.connect(str(target))
            try:
                conn.backup(other)
            finally:
                other.close()
