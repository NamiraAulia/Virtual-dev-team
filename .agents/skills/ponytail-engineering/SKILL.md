---
name: ponytail-engineering
description: Minimalist YAGNI coding discipline (Ponytail) combined with Observation-First verification, Compact context usage, and Context7 API accuracy. Use when planning, fixing bugs, refactoring, or generating patches.
---

# Ponytail Engineering Skill

1. **Ponytail (YAGNI & Minimal Diff)**
   - *"The best code is the code you never wrote."*
   - Pick the simplest, most direct fix that resolves the root cause.
   - Avoid speculative abstractions, unused helpers, or rewriting unrelated code.
   - Keep patches compact (ideally <= 80 changed lines and <= 3 files) so they stay easy to review and pass risk policy gates.

2. **Observation-First**
   - Always inspect actual files, logs, and test outputs before proposing or applying changes.
   - Never assume a function, test, or file is missing or behaves a certain way without reading the relevant lines.

3. **Compact Context**
   - Search (`grep`/`rg`) before reading; read only the target line range.
   - Keep `search_block` and `replace_block` minimal (changed lines + 2-3 lines of context).

4. **API & Library Accuracy (Context7)**
   - Verify exact library/framework signatures via `context7` (`resolve-library-id` / `query-docs`) or existing repository usage instead of guessing.
