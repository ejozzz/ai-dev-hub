# MCP-Memory: Advanced Cognitive Memory System
## Full Team Assessment & Architectural Blueprint

**Prepared by:** Engineering Team (Pete, Rex, Bill, Sam, Mark, Jay, Mike)  
**Date:** October 2026  
**Status:** Approved for Implementation  
**Target Directory:** `/path/to/ai-mcp-assistant/mcp-memory`

---

## 1. Executive Summary & Verdict (Pete — Project Manager)

### Is it possible?
**Yes, 100% possible.** In fact, this is the holy grail of agentic AI systems. Moving beyond static instructions (`CLAUDE.md`, `GEMINI.md`, or prompts) into a dynamic, persistent cognitive engine allows the AI to:
1. **Never repeat the same mistake twice** (Episodic Error Memory).
2. **Remember all past projects, architectural decisions, and bug resolutions** (Cross-Project Semantic Memory).
3. **Autonomously learn and adapt to your personal coding style, communication nuances, and technical preferences** without you constantly re-explaining them (Procedural Habit Memory).

To accomplish this reliably without hallucinations, memory drift, or bloated context windows, we will not treat memory as a flat text log. Instead, we architect a **Multi-Tiered Cognitive Memory Architecture** powered by a dedicated Python-based Model Context Protocol (MCP) server.

---

## 2. Requirements & Cognitive Modeling (Rex — Requirements Analyst)

The system must satisfy four core pillars:

```mermaid
graph TD
    subgraph Cognitive Memory Model
        E[Episodic Memory: Mistakes & Experiences]
        S[Semantic Memory: Past Projects & Architecture]
        P[Procedural Memory: User Style & Habits]
        W[Working Memory: Active Task Scratchpad]
    end

    Input[User Prompts / Git Diffs / Agent Actions] --> Reflector[Autonomous Reflection Engine]
    Reflector --> E
    Reflector --> S
    Reflector --> P
    Reflector --> W

    E & S & P & W --> HybridRetriever[Hybrid RRF Retriever]
    HybridRetriever --> ContextInject[Prompt / MCP Context Injection]
```

### Pillar 1: Mistake & Anti-Pattern Memory (Episodic)
- **Goal:** Capture mistakes, failed builds, rejected code suggestions, and explicit corrections.
- **Structure:**
  - `trigger_context`: What task was being performed.
  - `mistake_description`: What went wrong or was incorrect.
  - `corrected_approach`: What worked and should be done instead.
  - `severity_level`: Critical guardrail vs. minor nuance.
  - `occurrence_count` & `last_validated`: Recency and frequency tracking.

### Pillar 2: Cross-Project & Historical Memory (Semantic)
- **Goal:** Remember past repositories, architecture patterns, tech stacks, and domain logic.
- **Structure:**
  - Project name, tech stack, directory conventions, key services, and external dependencies.
  - Historical architectural decisions ("Why we chose FastMCP over raw stdio", "Why Oracle DB queries need specific cursor handling").
  - Solutions catalog ("How we fixed the Windows path escape issue in RHEL-MCP").

### Pillar 3: Autonomous Style Learning (Procedural)
- **Goal:** The AI learns your personal style *automatically* without manual configuration.
- **Learning Signals:**
  - **Implicit signals:** Code diffs you write vs. code you reject; syntax choices (tabs/spaces, typing patterns, arrow functions vs named functions); architectural habits (modular vs single-file, functional vs OOP).
  - **Explicit signals:** When you say "don't use X, I prefer Y", or "always format like this".
  - **Confidence Evolution:** Each confirmed preference boosts confidence (`weight += 0.2`). Contradicted preferences decay or trigger reconciliation.

### Pillar 4: Working State & Contextual Synthesis (Working Memory)
- **Goal:** Session-level awareness and recent interaction traces, ensuring high relevance while avoiding context window overflow.

---

## 3. System Architecture & Lifecycle (Bill — System Architecture Planner)

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Agent as Coding Agent
    participant MCP as MCP-Memory Server
    participant DB as SQLite + sqlite-vec + FTS5
    participant Reflector as Reflection Engine

    User->>Agent: Sends prompt / task request
    Agent->>MCP: recall_relevant_memory(query, current_project, task_type)
    MCP->>DB: Hybrid search (Dense vector + BM25 FTS5 + Style filters)
    DB-->>MCP: Top relevant memories (Mistakes, Style rules, Project notes)
    MCP-->>Agent: Compact injected context (< 800 tokens)
    Agent->>User: Executes task adhering to style & avoiding past mistakes

    opt Autonomous Learning Trigger
        User->>Agent: "No, don't do that, use X instead" (Correction)
        Agent->>MCP: record_correction(action_taken, correction_received, context)
        MCP->>Reflector: Extract generalized rule & update confidence
        Reflector->>DB: Upsert memory node (Anti-pattern + Style rule)
    end
```

### The 5-Stage Memory Lifecycle
1. **Perception & Capture:** Listens to queries, outputs, file changes, and corrective user messages.
2. **Extraction & Synthesis:** LLM-assisted background extraction turns messy chat interactions into clean, structured memory items (Rule, Anti-Pattern, Preference, Project Fact).
3. **Storage & Hybrid Indexing:** Multi-representation storage combining dense vectors (`sentence-transformers`), full-text search (`FTS5`), and relational entity graphs.
4. **Contextual Retrieval & Scoring:** When a new prompt comes in, the agent queries the memory engine. Results are ranked by:
   $$\text{Score} = w_1 \cdot \text{VectorSim} + w_2 \cdot \text{BM25} + w_3 \cdot \text{Confidence} + w_4 \cdot \text{RecencyDecay}$$
5. **Memory Consolidation & Pruning:** Background consolidation merges duplicate rules, resolves conflicting preferences, and archives obsolete facts.

---

## 4. Data Engineering & Storage Engine (Sam — Database Specialist)

To guarantee high speed (<25ms local retrieval), privacy, and zero reliance on external SaaS databases, the engine uses **SQLite** with:
- `sqlite-vec`: High-performance vector embeddings for semantic similarity.
- `FTS5`: BM25 full-text keyword indexing for precise identifier and error message lookups.
- Relational schema with foreign keys for project, category, and audit tracking.

### Schema Design

```sql
-- 1. Projects Registry
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    root_path TEXT,
    tech_stack TEXT, -- JSON array: ["python", "fastmcp", "sqlite"]
    summary TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Core Memories (Mistakes, Project Facts, Solutions)
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    memory_type TEXT NOT NULL, -- 'mistake', 'project_fact', 'solution', 'rule'
    category TEXT NOT NULL,    -- 'architecture', 'syntax', 'testing', 'tooling'
    trigger_pattern TEXT,      -- When this memory applies
    content TEXT NOT NULL,     -- The actual insight / lesson
    correction TEXT,           -- What to do instead (for mistakes)
    severity INTEGER DEFAULT 1,-- 1: Info, 2: Warning, 3: Critical Guardrail
    confidence REAL DEFAULT 1.0,
    times_triggered INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE SET NULL
);

-- 3. User Style & Behavioral Patterns
CREATE TABLE IF NOT EXISTS user_styles (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,     -- 'code_style', 'architecture', 'communication'
    aspect TEXT NOT NULL,       -- e.g. 'css_framework', 'error_handling', 'typing'
    preferred_pattern TEXT NOT NULL,
    avoid_pattern TEXT,
    confidence REAL DEFAULT 0.5,-- 0.0 to 1.0 (grows with repeated reinforcement)
    evidence_count INTEGER DEFAULT 1,
    source TEXT DEFAULT 'implicit', -- 'implicit' (observed) or 'explicit' (stated)
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 4. Vector Embeddings Table (via sqlite-vec)
-- Embeddings stored for content + trigger_pattern for dense cosine retrieval
```

---

## 5. MCP Server Protocol & Tools (Mark — Implementation Specialist)

The `mcp-memory` server exposes standard Model Context Protocol endpoints:

### MCP Tools
1. `recall_memories(query: str, project?: str, limit?: int)`
   - Performs hybrid search across mistakes, style rules, and project facts.
   - Returns curated, prioritized memories formatted for immediate prompt injection.
2. `record_mistake(action: str, mistake: str, correction: str, project?: str, severity?: int)`
   - Saves an error/mistake with its root cause and the required future correction.
3. `learn_style(aspect: str, preferred: str, avoid?: str, category?: str)`
   - Explicitly or automatically registers a style preference.
4. `record_project_fact(project_name: str, fact_type: str, details: str)`
   - Stores architectural context, decisions, or conventions about a specific project.
5. `consolidate_session(summary: str, key_learnings: list[str])`
   - Summarizes a coding session, extracting durable lessons and updating confidence scores.

### MCP Resources
- `memory://style/profile`: Returns the active user style profile.
- `memory://projects/catalog`: Returns all registered projects and summaries.
- `memory://guardrails/critical`: Returns all high-severity anti-patterns.

---

## 6. Self-Learning & Quality Assurance (Jay — QC Agent)

### How the AI learns your style automatically:
1. **Diff & Correction Observation:**
   - When the user alters code generated by the agent or rejects a proposal, the delta is evaluated:
     *What did the agent propose?* $\rightarrow$ *What did the user replace it with?*
   - Example: Agent generates Tailwind utility classes; user replaces them with a clean BEM `.css` file $\rightarrow$ Engine infers: `prefer_vanilla_css: true`, increments confidence.
2. **Conflict Resolution:**
   - If a new observation contradicts an older memory, the newer observation triggers a soft confirmation or updates the context scope (e.g., "In Project A, use Vanilla CSS, but in Project B use Tailwind").
3. **Quality & Hallucination Defense:**
   - Strict schema validation.
   - Guardrails against saving transient noise (temporary debug statements are ignored; durable rules are retained).

---

## 7. Security, Privacy & Token Hygiene (Mike — Security Specialist)

1. **Local-Only Zero-Cloud Storage:** All database files, vectors, and memory logs stay 100% on the local disk inside the workspace.
2. **Automatic Secret Scrubbing:** Every text item passes through an automated regex scrubber before storage to strip API keys, Bearer tokens, private keys, database passwords, and PII.
3. **Token Conservation:** Retrieved memory snippets are compressed into dense markdown bullets, guaranteeing injected context rarely exceeds 400–800 tokens.

---

## 8. Rollout Plan & Milestones (Pete — Project Manager)

| Milestone | Deliverables | Target Timeline |
|---|---|---|
| **Phase 1: Project Scaffold & Database** | `pyproject.toml`, SQLite + `sqlite-vec` engine, schema migration, config | Day 1 |
| **Phase 2: MCP Core Server & Tools** | FastMCP server implementation, hybrid search (BM25 + vector), core tools | Day 2 |
| **Phase 3: Self-Learning & Style Ingestion** | Implicit pattern extraction, mistake recorder, confidence decay & boost | Day 3 |
| **Phase 4: Cross-Project Knowledge & Sync** | Project cataloging, past project indexer, CLI tool (`memory-cli`) | Day 4 |
| **Phase 5: Evaluation & Integration** | Integration with IDE agents, end-to-end memory recall test suite | Day 5 |

---
*Assessment concluded and approved for execution.*
