from __future__ import annotations

from typing import Optional, Any

"""
GitHub Adapter.

Wraps PyGithub to provide 3 AI-callable tools (listDirectory, readFile, searchCode)
and a PR creation pipeline for the approval flow.
"""

import base64
import logging

from github import Github, GithubException

from app.domain.patch import PatchAction

logger = logging.getLogger(__name__)

# Security guard: max file size the AI is allowed to read (100 KB)
MAX_FILE_SIZE_BYTES = 100 * 1024


class GitHubAdapter:
    """Adapter for interacting with a GitHub repository with resilient offline fallback."""

    _REPO_MOCK_FILES = {
        "NamiraAulia/gopos-app": {
            "package.json": '{\n  "name": "gopos-app",\n  "version": "1.0.0",\n  "dependencies": {\n    "react": "^18.2.0",\n    "react-dom": "^18.2.0",\n    "tailwindcss": "^3.4.0"\n  }\n}',
            "tailwind.config.js": 'module.exports = {\n  content: ["./src/**/*.{js,ts,jsx,tsx}"],\n  theme: {\n    extend: {\n      fontSize: {\n        "pos-sm": "14px",\n        "pos-base": "16px",\n        "pos-lg": "20px",\n        "pos-xl": "28px"\n      }\n    }\n  }\n};',
            "src/index.css": ':root {\n  font-family: Inter, system-ui, -apple-system, sans-serif;\n  font-size: 14px;\n  line-height: 1.5;\n}\n\nbody {\n  margin: 0;\n  background-color: #f8fafc;\n  color: #0f172a;\n}',
            "src/App.tsx": 'import React from "react";\nimport { POSScreen } from "./components/POSScreen";\n\nexport default function App() {\n  return (\n    <div className="min-h-screen bg-slate-50">\n      <POSScreen />\n    </div>\n  );\n}',
            "src/components/POSScreen.tsx": 'import React, { useState } from "react";\n\nexport const POSScreen: React.FC = () => {\n  const [total] = useState(125000);\n\n  return (\n    <div className="pos-container p-4 max-w-5xl mx-auto">\n      <header className="flex justify-between items-center mb-6 pb-4 border-b border-slate-200">\n        <h1 className="text-base font-semibold text-slate-800">GoPOS Kasir</h1>\n        <div className="total-display text-lg font-bold text-slate-900">\n          Total: Rp {total.toLocaleString("id-ID")}\n        </div>\n      </header>\n\n      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">\n        <div className="product-card p-3 border border-slate-200 rounded-lg bg-white shadow-xs">\n          <h3 className="text-xs font-medium text-slate-800">Kopi Susu Aren</h3>\n          <p className="text-[11px] text-slate-500 mt-1">Rp 18.000</p>\n          <button className="mt-3 w-full py-1.5 px-3 bg-indigo-50 text-indigo-700 text-xs font-semibold rounded hover:bg-indigo-100">\n            + Tambah\n          </button>\n        </div>\n      </div>\n\n      <footer className="mt-8 pt-4 border-t border-slate-200 flex justify-end">\n        <button className="py-2.5 px-6 bg-emerald-600 text-white text-xs font-bold rounded-lg shadow hover:bg-emerald-700">\n          Bayar Sekarang\n        </button>\n      </footer>\n    </div>\n  );\n};',
        },
        "NamiraAulia/Virtual-dev-team": {
            "package.json": '{\n  "name": "virtual-dev-team",\n  "version": "1.0.0",\n  "private": true\n}',
            "README.md": '# Virtual Dev Team\nAutonomous AI-powered engineering team engine.',
            "backend/requirements.txt": 'fastapi\nuvicorn\npydantic\n',
            "frontend/package.json": '{\n  "name": "frontend",\n  "version": "1.0.0"\n}',
        },
        "NamiraAulia/architecture-frontend-benchmark": {
            "package.json": '{\n  "name": "architecture-frontend-benchmark",\n  "version": "1.0.0",\n  "dependencies": {\n    "react": "^18.2.0"\n  }\n}',
            "README.md": '# Architecture Frontend Benchmark\nBenchmark suites for frontend architectural patterns.',
            "src/App.tsx": 'import React from "react";\nexport default function App() { return <div>Benchmark Suite</div>; }',
        },
    }

    _MOCK_FILES = _REPO_MOCK_FILES["NamiraAulia/gopos-app"]

    @property
    def mock_files(self) -> dict[str, str]:
        target = (self.repo_full_name or "").strip().lower()
        for repo_key, files in self._REPO_MOCK_FILES.items():
            if repo_key.lower() == target:
                return files
        return {
            "README.md": f"# {self.repo_full_name}\nRepository offline fallback.",
        }

    def __init__(self, token: str, repo_full_name: str, read_only_mode: bool = False) -> None:
        self.repo_full_name = repo_full_name
        self.read_only_mode = read_only_mode
        self._file_cache: dict[str, dict] = {}
        self._offline_mode: bool = False
        self._repo = None

        try:
            self._github = Github(token)
            if token and token.strip() and not token.startswith("ghp_dummy"):
                self._repo = self._github.get_repo(repo_full_name)
            else:
                self._offline_mode = True
        except Exception as e:
            logger.warning(
                "GitHubAdapter: Unable to connect to GitHub repo '%s' (%s). Activating local offline fallback mode.",
                repo_full_name,
                e,
            )
            self._offline_mode = True

    def list_directory(self, path: str = "") -> list[dict]:
        """
        AI Tool: listDirectory
        List files and directories at the given path in the repository.

        Returns a list of dicts with 'name', 'type' ('file' | 'dir'), and 'path'.
        """
        clean_path = path.strip().strip("/")
        if self._offline_mode or not self._repo:
            items = []
            seen_dirs = set()
            prefix = f"{clean_path}/" if clean_path else ""

            for file_path in self.mock_files.keys():
                if file_path.startswith(prefix):
                    rel = file_path[len(prefix):]
                    parts = rel.split("/")
                    if len(parts) > 1:
                        dir_name = parts[0]
                        if dir_name not in seen_dirs:
                            seen_dirs.add(dir_name)
                            items.append({
                                "name": dir_name,
                                "type": "dir",
                                "path": f"{prefix}{dir_name}",
                                "size": 0,
                            })
                    else:
                        items.append({
                            "name": parts[0],
                            "type": "file",
                            "path": file_path,
                            "size": len(self.mock_files[file_path]),
                        })
            return items

        try:
            contents = self._repo.get_contents(clean_path)
            if not isinstance(contents, list):
                contents = [contents]

            return [
                {
                    "name": item.name,
                    "type": "dir" if item.type == "dir" else "file",
                    "path": item.path,
                    "size": item.size,
                }
                for item in contents
            ]
        except GithubException as e:
            logger.error("listDirectory failed for path='%s': %s", path, e)
            return [{"error": f"Failed to list directory '{path}': {e.data.get('message', str(e))}"}]

    def read_file(
        self,
        file_path: str,
        start_line: Optional[int] = None,
        end_line: Optional[int] = None,
    ) -> dict:
        """
        AI Tool: readFile
        Read the contents of a file from the repository, optionally limited to a line range.

        Enforces a 100KB size limit as a security guardrail.
        Supports line range (start_line, end_line) to conserve LLM tokens.
        """
        clean_path = file_path.strip().lstrip("/")
        cache_key = f"{clean_path}:{start_line}:{end_line}"
        if cache_key in self._file_cache:
            return self._file_cache[cache_key]

        if self._offline_mode or not self._repo:
            full_content = self.mock_files.get(clean_path)
            if full_content is None:
                # Fuzzy fallback matching
                for mock_path, mock_content in self.mock_files.items():
                    if mock_path.endswith(clean_path) or clean_path.endswith(mock_path):
                        full_content = mock_content
                        break
            if full_content is None:
                return {"error": f"File '{clean_path}' not found in repository."}

            lines = full_content.splitlines(keepends=True)
            total_lines = len(lines)
            s = max(1, start_line or 1)
            e = min(total_lines, end_line or total_lines)
            sliced = "".join(lines[s - 1 : e])
            res = {
                "path": clean_path,
                "content": sliced,
                "start_line": s,
                "end_line": e,
                "total_lines": total_lines,
                "size": len(sliced),
                "encoding": "utf-8",
            }
            self._file_cache[cache_key] = res
            return res
        clean_path = file_path.strip().lstrip("/")
        cache_key = f"{clean_path}:{start_line}:{end_line}"
        if cache_key in self._file_cache:
            return self._file_cache[cache_key]

        try:
            # Check if file is already in whole-file cache
            if clean_path in self._file_cache and "content" in self._file_cache[clean_path]:
                full_content = self._file_cache[clean_path]["content"]
                file_size = self._file_cache[clean_path].get("size", len(full_content))
            else:
                file_content = self._repo.get_contents(clean_path)

                # Guard: reject files larger than 100KB
                if file_content.size > MAX_FILE_SIZE_BYTES:
                    return {
                        "error": (
                            f"File '{clean_path}' is {file_content.size} bytes, "
                            f"exceeding the {MAX_FILE_SIZE_BYTES} byte limit. "
                            "Try reading a specific line range or smaller section."
                        )
                    }

                # Decode content from base64
                full_content = base64.b64decode(file_content.content).decode("utf-8")
                file_size = file_content.size
                self._file_cache[clean_path] = {
                    "path": clean_path,
                    "content": full_content,
                    "size": file_size,
                    "encoding": "utf-8",
                }

            lines = full_content.splitlines(keepends=True)
            total_lines = len(lines)

            # If line range specified, slice lines (1-indexed)
            if start_line is not None or end_line is not None:
                s = max(1, start_line or 1)
                e = min(total_lines, end_line or total_lines)
                if s > total_lines:
                    sliced_content = ""
                else:
                    sliced_content = "".join(lines[s - 1 : e])

                res = {
                    "path": clean_path,
                    "content": sliced_content,
                    "start_line": s,
                    "end_line": e,
                    "total_lines": total_lines,
                    "size": len(sliced_content),
                    "encoding": "utf-8",
                }
            elif total_lines > 300:
                # Token-saving guardrail: if file is large (> 300 lines) and no range specified,
                # return first 200 lines with pagination instructions
                s = 1
                e = 200
                sliced_content = "".join(lines[:200])
                res = {
                    "path": clean_path,
                    "content": sliced_content,
                    "start_line": s,
                    "end_line": e,
                    "total_lines": total_lines,
                    "truncated": True,
                    "size": len(sliced_content),
                    "notice": (
                        f"File has {total_lines} lines. Showing lines 1-200 to conserve tokens. "
                        f"To read subsequent lines, specify start_line and end_line."
                    ),
                    "encoding": "utf-8",
                }
            else:
                res = {
                    "path": clean_path,
                    "content": full_content,
                    "start_line": 1,
                    "end_line": total_lines,
                    "total_lines": total_lines,
                    "size": file_size,
                    "encoding": "utf-8",
                }

            self._file_cache[cache_key] = res
            return res
        except GithubException as e:
            logger.error("readFile failed for path='%s': %s", clean_path, e)
            return {"error": f"Failed to read file '{clean_path}': {e.data.get('message', str(e))}"}
        except UnicodeDecodeError:
            return {"error": f"File '{clean_path}' is not a valid UTF-8 text file (binary?)."}

    def prefetch_relevant_files(self, text: str) -> dict[str, str]:
        """
        Extract candidate file paths from stack traces or descriptions,
        and pre-fetch their contents to accelerate AI exploration.
        """
        import re

        # Regex to find typical repo file paths like backend/app/main.py, src/App.tsx, or root files like package.json
        pattern = r"(?:[\w\-.]+/)*[\w\-.]+\.(?:py|tsx|ts|js|jsx|json|html|css|yaml|yml|md|env|sql)"
        matches = set(re.findall(pattern, text))
        prefetched: dict[str, str] = {}

        for raw_path in matches:
            clean = raw_path.strip().lstrip("/")
            # Skip URLs or common false positives
            if any(clean.startswith(prefix) for prefix in ["http:", "https:", "git:", "node_modules/"]):
                continue

            file_res = self.read_file(clean)
            if "content" in file_res and not file_res.get("error"):
                prefetched[clean] = file_res["content"]
                continue

            # Try stripping leading segments (e.g. Virtual-dev-team/backend/app.py -> backend/app.py)
            parts = clean.split("/")
            if len(parts) > 1:
                subpath = "/".join(parts[1:])
                file_res2 = self.read_file(subpath)
                if "content" in file_res2 and not file_res2.get("error"):
                    prefetched[subpath] = file_res2["content"]

        return prefetched

    def read_project_context(self) -> Optional[str]:
        """
        Attempt to retrieve 'project_context.md' from repository or local filesystem
        to provide initial architectural context to the AI model.
        """
        import os

        # First check repo via read_file
        res = self.read_file("project_context.md")
        if "content" in res and not res.get("error"):
            return res["content"]

        # Check local filesystem if running in workspace
        for candidate in ["project_context.md", "../project_context.md"]:
            if os.path.exists(candidate):
                try:
                    with open(candidate, "r", encoding="utf-8") as f:
                        return f.read()
                except Exception as e:
                    logger.debug("Failed to read local context file %s: %s", candidate, e)

        return None

    def search_code(self, query: str) -> list[dict]:
        """
        AI Tool: searchCode
        Search for code matching a query within the repository using GitHub Search API.

        Returns a list of dicts with 'path', 'name', and 'html_url'.
        Limited to top 10 results.
        """
        if self._offline_mode or not self._repo:
            matches = []
            q_lower = query.lower()
            for path, content in self.mock_files.items():
                if q_lower in path.lower() or q_lower in content.lower():
                    matches.append({
                        "path": path,
                        "name": path.split("/")[-1],
                        "html_url": f"https://github.com/{self.repo_full_name}/blob/main/{path}",
                        "repository": self.repo_full_name,
                    })
            if not matches:
                return [{"message": f"No results found for query: '{query}'"}]
            return matches[:10]

        try:
            full_query = f"{query} repo:{self.repo_full_name}"
            results = self._github.search_code(full_query)

            items = []
            try:
                for idx, item in enumerate(results):
                    if idx >= 10:
                        break
                    items.append(
                        {
                            "path": item.path,
                            "name": item.name,
                            "html_url": item.html_url,
                            "repository": item.repository.full_name,
                        }
                    )
            except (IndexError, StopIteration):
                pass

            if not items:
                return [{"message": f"No results found for query: '{query}'"}]

            return items
        except GithubException as e:
            logger.error("searchCode failed for query='%s': %s", query, e)
            return [{"error": f"Search failed for '{query}': {e.data.get('message', str(e))}"}]
        except Exception as e:
            logger.error("searchCode unexpected error for query='%s': %s", query, e)
            return [{"message": f"No results found or search failed for '{query}': {str(e)}"}]

    #  PR Pipeline — used after human approval (Draft PR on ai-fix/* only)

    def create_branch(self, branch_name: str, base: str = "main") -> str:
        """Create a new 'ai-fix/*' branch from base (never touches main directly)."""
        if self.read_only_mode:
            raise PermissionError("Read-only mode (Mode Intip): create_branch is disabled.")
        if not branch_name.startswith(("ai-fix/", "ai-auto/")):
            raise ValueError("Safety guardrail: branch_name must start with 'ai-fix/' or 'ai-auto/'.")
        if self._offline_mode or not self._repo:
            return branch_name

        base_ref = self._repo.get_branch(base)
        ref_name = f"refs/heads/{branch_name}"
        try:
            self._repo.create_git_ref(ref=ref_name, sha=base_ref.commit.sha)
        except GithubException as e:
            if e.status != 422:  # 422 = reference already exists
                raise
        return branch_name

    def commit_changes(
        self,
        branch: str,
        patches: list[PatchAction],
        commit_message: str,
    ) -> str:
        """Commit PatchAction changes onto an 'ai-fix/*' branch."""
        if self.read_only_mode:
            raise PermissionError("Read-only mode (Mode Intip): commit_changes is disabled.")
        if not branch.startswith(("ai-fix/", "ai-auto/")):
            raise ValueError("Safety guardrail: commits are only allowed on 'ai-fix/*' or 'ai-auto/*' branches.")
        if self._offline_mode or not self._repo:
            return "mock-commit-sha"

        last_sha = ""
        for action in patches:
            clean_path = action.file_path.strip().lstrip("/")
            try:
                existing = self._repo.get_contents(clean_path, ref=branch)
                original = base64.b64decode(existing.content).decode("utf-8", errors="replace")
                updated = self._apply_search_replace(
                    original, action.search_block, action.replace_block
                )
                res = self._repo.update_file(
                    path=clean_path,
                    message=commit_message,
                    content=updated,
                    sha=existing.sha,
                    branch=branch,
                )
                last_sha = res["commit"].sha
            except GithubException as e:
                if e.status == 404 and not action.search_block.strip():
                    res = self._repo.create_file(
                        path=clean_path,
                        message=commit_message,
                        content=action.replace_block,
                        branch=branch,
                    )
                    last_sha = res["commit"].sha
                else:
                    raise
        return last_sha or "no-changes"

    def create_pull_request(
        self,
        branch: str,
        title: str,
        body: str,
        base: str = "main",
        draft: bool = True,
    ) -> str:
        """Open a Draft Pull Request from 'ai-fix/*' into base (never auto-merges)."""
        if self.read_only_mode:
            raise PermissionError("Read-only mode (Mode Intip): create_pull_request is disabled.")
        if not branch.startswith(("ai-fix/", "ai-auto/")):
            raise ValueError("Safety guardrail: PR head branch must start with 'ai-fix/' or 'ai-auto/'.")
        if self._offline_mode or not self._repo:
            return f"https://github.com/{self.repo_full_name}/pull/1"

        try:
            pr = self._repo.create_pull(
                title=title,
                body=body,
                head=branch,
                base=base,
                draft=draft,
            )
            return pr.html_url
        except GithubException as e:
            if e.status == 422:
                pulls = self._repo.get_pulls(state="open", head=f"{self._repo.owner.login}:{branch}")
                for existing_pr in pulls:
                    return existing_pr.html_url
            raise

    def merge_pull_request(
        self,
        pr_number: int,
        merge_method: str = "squash",
        commit_title: Optional[str] = None,
    ) -> dict[str, Any]:
        """Squash-and-merge an `ai-auto/*` Pull Request after CI & policy gates pass."""
        if self.read_only_mode:
            raise PermissionError("Read-only mode (Mode Intip): merge_pull_request is disabled.")
        if self._offline_mode or not self._repo:
            return {
                "merged": True,
                "sha": f"mock-merge-sha-{pr_number}",
                "branch": "ai-auto/offline",
                "message": "Offline mock squash merge",
            }

        pr = self._repo.get_pull(pr_number)
        head_ref = getattr(getattr(pr, "head", None), "ref", "") or ""
        if not head_ref.startswith("ai-auto/"):
            raise ValueError(
                f"Safety guardrail: auto-merge is only allowed for 'ai-auto/*' branches (got '{head_ref}')."
            )

        if getattr(pr, "draft", False) and hasattr(pr, "mark_ready_for_review"):
            pr.mark_ready_for_review()

        title = commit_title or f"chore(auto-merge): PR #{pr_number} ({head_ref})"
        result = pr.merge(merge_method=merge_method, commit_title=title)
        return {
            "merged": bool(getattr(result, "merged", False)),
            "sha": getattr(result, "sha", "") or "",
            "branch": head_ref,
            "message": getattr(result, "message", "") or "",
        }

    def revert_commit(
        self,
        commit_sha: str,
        base_branch: str = "main",
        reason: str = "",
    ) -> dict[str, Any]:
        """Revert a merged commit on base_branch by restoring each changed file to its parent state."""
        if self.read_only_mode:
            raise PermissionError("Read-only mode (Mode Intip): revert_commit is disabled.")
        if not commit_sha or not commit_sha.strip():
            raise ValueError("commit_sha is required for revert_commit.")
        if self._offline_mode or not self._repo:
            return {
                "reverted": True,
                "revert_sha": f"mock-revert-{commit_sha[:8]}",
                "files_reverted": 0,
                "base_branch": base_branch,
            }

        commit = self._repo.get_commit(commit_sha)
        parents = getattr(commit, "parents", None) or []
        if not parents:
            raise ValueError(f"Cannot revert commit '{commit_sha}': no parent commit found.")
        parent_sha = parents[0].sha
        commit_files = list(getattr(commit, "files", None) or [])
        if not commit_files:
            return {
                "reverted": False,
                "revert_sha": "",
                "files_reverted": 0,
                "base_branch": base_branch,
            }

        revert_msg = f"revert: auto-rollback {commit_sha[:8]}"
        if reason:
            revert_msg = f"{revert_msg} ({reason[:120]})"

        last_sha = ""
        files_reverted = 0
        for f in commit_files:
            file_path = f.filename
            status = getattr(f, "status", "modified")
            if status == "added":
                current = self._repo.get_contents(file_path, ref=base_branch)
                res = self._repo.delete_file(
                    path=file_path,
                    message=revert_msg,
                    sha=current.sha,
                    branch=base_branch,
                )
                last_sha = res["commit"].sha
                files_reverted += 1
            else:
                prev = self._repo.get_contents(file_path, ref=parent_sha)
                prev_content = base64.b64decode(prev.content).decode("utf-8", errors="replace")
                try:
                    current = self._repo.get_contents(file_path, ref=base_branch)
                    res = self._repo.update_file(
                        path=file_path,
                        message=revert_msg,
                        content=prev_content,
                        sha=current.sha,
                        branch=base_branch,
                    )
                except GithubException as e:
                    if e.status == 404:
                        res = self._repo.create_file(
                            path=file_path,
                            message=revert_msg,
                            content=prev_content,
                            branch=base_branch,
                        )
                    else:
                        raise
                last_sha = res["commit"].sha
                files_reverted += 1

        return {
            "reverted": files_reverted > 0,
            "revert_sha": last_sha,
            "files_reverted": files_reverted,
            "base_branch": base_branch,
        }

    def get_head_commit_sha(self, branch: str = "main") -> str:
        """Return the latest commit SHA on the target branch (or mock SHA offline)."""
        if self._offline_mode or not self._repo:
            return "mock-head-sha"
        try:
            return self._repo.get_branch(branch).commit.sha
        except Exception as e:
            logger.warning("GitHubAdapter: Failed to fetch HEAD SHA for '%s': %s", branch, e)
            return "mock-head-sha"

    def get_changed_files_since(
        self,
        base_sha: Optional[str],
        head_sha: str,
        max_cold_start_files: int = 20,
    ) -> list[str]:
        """
        Return changed file paths between base_sha and head_sha.

        - If base_sha == head_sha: returns [] (0-token fast exit).
        - If base_sha is None (cold start): returns at most max_cold_start_files
          prioritized application source files instead of scanning the entire repo.
        """
        if base_sha and base_sha == head_sha:
            return []

        if self._offline_mode or not self._repo:
            files = list(self.mock_files.keys())
            return files[:max_cold_start_files] if not base_sha else files

        if not base_sha:
            # Cold-start guardrail: inspect prioritized app source files, skipping boilerplate/tests/vendor
            _skip_parts = (
                "node_modules/",
                ".next/",
                "vendor/",
                "venv/",
                ".venv/",
                "dist/",
                "build/",
                ".git/",
                "__pycache__/",
                "/tests/",
                "tests/",
                "__tests__/",
                "migrations/",
            )
            _priority_parts = (
                "cmd/",
                "internal/",
                "pkg/",
                "handler",
                "handlers/",
                "repository/",
                "service/",
                "services/",
                "src/",
                "app/",
                "backend/",
                "frontend/",
                "api/",
                "use_cases/",
                "components/",
                "routes/",
                "controllers/",
                "pages/",
                "lib/",
            )
            try:
                tree = self._repo.get_git_tree(head_sha, recursive=True)
                prioritized: list[str] = []
                secondary: list[str] = []
                for item in tree.tree:
                    if item.type != "blob":
                        continue
                    p = item.path
                    if not p.endswith((".py", ".go", ".ts", ".tsx", ".js", ".jsx")):
                        continue
                    lower_p = p.lower()
                    if any(skip in lower_p for skip in _skip_parts):
                        continue
                    if (
                        lower_p.endswith("__init__.py")
                        or lower_p.endswith("_test.go")
                        or lower_p.endswith(".pb.go")
                        or ".test." in lower_p
                        or ".spec." in lower_p
                        or lower_p.endswith(".d.ts")
                    ):
                        continue
                    if any(pri in lower_p for pri in _priority_parts):
                        prioritized.append(p)
                    else:
                        secondary.append(p)
                candidates = prioritized + secondary
                return candidates[:max_cold_start_files]
            except Exception as e:
                logger.warning("GitHubAdapter: Cold-start tree fetch failed: %s", e)
                return []

        try:
            comparison = self._repo.compare(base_sha, head_sha)
            return [
                f.filename
                for f in (comparison.files or [])
                if getattr(f, "status", "") != "removed"
            ]
        except Exception as e:
            logger.warning("GitHubAdapter: Failed to compare %s..%s: %s", base_sha, head_sha, e)
            return []

    #  Internal helpers                                                  

    @staticmethod
    def _apply_search_replace(
        source: str, search_block: str, replace_block: str
    ) -> str:
        """
        Apply search-and-replace with whitespace normalization.

        First tries an exact match. If that fails, falls back to a
        normalized comparison (collapsing runs of whitespace) to handle
        minor formatting differences between AI output and actual file.
        """
        # Fast path: exact match
        if search_block in source:
            return source.replace(search_block, replace_block, 1)

        # Slow path: normalize whitespace and try again
        import re

        def normalize(text: str) -> str:
            return re.sub(r"\s+", " ", text.strip())

        normalized_search = normalize(search_block)
        lines = source.split("\n")

        # Sliding window over lines to find the matching block
        search_line_count = search_block.count("\n") + 1
        for i in range(len(lines) - search_line_count + 1):
            window = "\n".join(lines[i : i + search_line_count])
            if normalize(window) == normalized_search:
                # Replace this window with the replace_block
                before = "\n".join(lines[:i])
                after = "\n".join(lines[i + search_line_count :])
                parts = [p for p in [before, replace_block, after] if p]
                return "\n".join(parts)

        # No match found — return original
        return source
