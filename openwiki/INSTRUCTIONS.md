# OpenWiki Repository Brief & Encyclopedia Charter (`INSTRUCTIONS.md`)

`openwiki/` is the **General Project Encyclopedia and Institutional Memory Single Source of Truth (SSOT)** for this repository.

## 1. Comprehensive Encyclopedic Scope

Unlike narrow code-only documentation, this OpenWiki must cover **EVERYTHING in the project that has relevant, durable knowledge impact** — functioning as a comprehensive encyclopedia for both humans and AI agents:

- **Domain Knowledge, Research & Subject Matter:** Core concepts, theories, scientific or domain findings, literature, events, conferences, sessions, people/speakers, organizations, datasets, experiments, and primary-source syntheses.
- **Ideas, Theses & Strategic Analysis:** Research hypotheses, critical analyses, personal observations, product/venture theses, and strategic insights developed in the project.
- **System & Codebase Knowledge:** Software architecture, data flows, components/modules, APIs, workflows, and verification/testing suites (when code exists in the repository).
- **Institutional Engineering Memory:** Architecture Decision Records (ADRs), non-obvious implementation caveats/invariants, and operational runbooks.

Never implicitly exclude non-code knowledge or force domain topics into software-only categories.

## 2. Adaptive Taxonomy & Organization

Organize `openwiki/` dynamically around the **actual knowledge domains of the project** rather than a fixed checklist of folders:
- Create domain-appropriate directories as needed (e.g., `concepts/`, `research/`, `conference/`, `speakers/`, `theses/`, `domain/`, `workflows/`, `architecture/`, `adr/`, `caveats/`, `runbooks/`).
- Include `openwiki/quickstart.md` as the high-level encyclopedia overview and topic router.
- Maintain `index.md` files (with `okf_version: "0.2"` at the root) so every directory and concept page is discoverable.

## 3. Page Format (OKF v0.2) & Knowledge Graph Linking

1. **OKF v0.2 Frontmatter:** Every factual Markdown page (except reserved `index.md`, `log.md`, and `INSTRUCTIONS.md`) must begin with YAML frontmatter:
   ```yaml
   ---
   type: <short descriptive concept type, e.g. Concept, Session Synthesis, Speaker Profile, Venture Thesis, Architecture, ADR, Caveat, Runbook>
   title: <human-readable display title>
   description: <one or two sentence summary optimized for search and retrieval>
   tags: [<tag1>, <tag2>, ...]
   ---
   ```
2. **Dense Cross-Linking for `openwiki visualize`:** Use relative Markdown links pointing directly to `.md` files (e.g., `[Topic](../concepts/topic.md)`) so `openwiki visualize` and retrieval tools build a rich, connected knowledge graph across all project domains.
3. **Grounded Evidence:** Ground all factual claims in repository files, notes, data, and tests, clearly distinguishing verified context from personal critiques or speculative ideas where applicable.

## 4. Multi-Archetype Quality Standards & Operational Protocols

Follow the standardized protocols defined in `.agents/skills/openwiki/SKILL.md`:
1. **Multi-Archetype Quality Contract:**
   - **Archetype A (System & Code Architecture):** Clear boundaries, entrypoints, mechanisms, state/lifecycle, failure invariants, and focused tests.
   - **Archetype B (Domain Research & Conceptual Syntheses):** Core thesis, primary sources, strict attribution hygiene (speaker vs. debate vs. author commentary), and lossless high-signal details.
   - **Archetype C (Strategic Ideas & Venture Theses):** Unmet friction, value hypothesis, operational mechanisms, failure modes, and validation milestones.
2. **Operational Protocols:**
   - **Mode A (Read / Consult):** Direct knowledge retrieval and routing without file mutations.
   - **Mode B (Write / Update):** Full update protocol responding to `/openwiki:update`, `/openwiki-update`, and lifecycle handoffs from `opsx-archive` / `opsx-bulk-archive`.

