---
name: cloudbox-rules
version: v1.0.0
type: rule
enabled: true
mode: [standard, creator]
updated: 2026-11-16
description: Cloud desktop (InstaBox) access and development workflow rules (RULE-059)
applies_to:
  agents: ['all']
  phases: ['implementation', 'testing', 'deploy']
  project_types: ['all']
  tech_stacks: ['all']
---

# Cloud Desktop (InstaBox) Access and Development Workflow Rules

> **This file implements**: RULE-059 (cloud desktop access follows cloudbox-rules.md)

> **Version**: v1.0.0 | **Updated**: 2026-11-16

---

## 0. Scope

This rule applies to all development, testing, deployment, and data processing tasks performed on cloud desktops via instabox.sh. It applies to templates such as `agent-browser`, `universal`, `t3`, `android`, `omarchy`, `ci`, etc.; it does not govern local development environments.

> **Important**: All cloud environment facts — including machine names, hardware specifications, region/IP information, directory paths, account identifiers, and usage limits — must be documented in private project configuration files. They must never be hardcoded in shared public rules. The following section provides generic guidance only.

---

## 1. Suitable / Unsuitable Tasks (Assess Before Starting)

| Type | Suitable for cloud desktop | Not suitable for cloud desktop |
|------|---------------------------|-------------------------------|
| AI Coding Agent (Claude Code / Codex / OpenCode) | ✅ Suitable when the required agent runtime is installed and configured | |
| Remote development (clone code, install dependencies, run tests, build) | ✅ Suitable after verifying and installing the project's required toolchain | |
| Web frontend development + preview (port publishing with HTTPS URL) | ✅ `instabox port publish` provides public URL | |
| Browser automation (Playwright / Puppeteer / Selenium) | ✅ Suitable when browser binaries and runtime dependencies are installed | |
| Tasks requiring specific geographic IP (overseas API testing) | ✅ Only when the selected region and network egress are verified for the task | |
| Temporary/one-time compute (`instabox run`, run then delete) | ✅ Subject to the provider's current plan and resource limits | |
| Environment isolation experiments | ✅ Safe to rebuild if needed | |
| OS-specific desktop software | | ❌ Unsuitable when the required operating system or GUI is unavailable |
| AAA games / game streaming | | ❌ No dedicated GPU, limited graphics |
| Nested virtualization / Android emulators | | ❌ Unsuitable unless the provider explicitly supports the required virtualization features |
| 24/7 always-on server | | ❌ Unsuitable unless the selected plan explicitly guarantees continuous availability |
| Large model training / GPU-intensive tasks | | ❌ Unsuitable unless required GPU and memory resources are verified |
| Long-term large file storage | | ❌ Unsuitable unless storage durability, capacity, and backup guarantees are verified |

---

## 2. Connecting to the Cloud Desktop (Standard Process)

### 2.1 Prerequisites: Verify Machine Exists and Is Reachable

```powershell
# Execute from a machine with instabox CLI installed
instabox whoami
instabox ls
```

Expect to see a machine listed with state `suspended` or `running`.

### 2.2 Wake / Start the Machine

```powershell
instabox wake INSTANCE_NAME    # Wake an auto-paused machine
# Or if the machine is stopped/suspended and not manually paused:
instabox resume INSTANCE_NAME
instabox start INSTANCE_NAME
```

### 2.3 Access Desktop (Recommended)

1. Open [dashboard.instabox.sh](https://dashboard.instabox.sh)
2. Navigate to the machine details → **Computer** tab
3. Click the screen to take control of mouse/keyboard
4. Open required web services in the desktop browser

### 2.4 Access Terminal (Scripting / API)

```powershell
instabox ssh INSTANCE_NAME          # Interactive shell
instabox ssh INSTANCE_NAME -- uname -a   # Execute a command
instabox exec INSTANCE_NAME -- "curl -s https://api.ipify.org"  # No SSH client needed
```

### 2.5 Port Forwarding / Publishing

```powershell
# Access services on the machine privately
instabox port-forward INSTANCE_NAME 5901    # Local 5901 ↔ Machine 5901

# Publish a public HTTPS URL for a web service on the machine
instabox port publish INSTANCE_NAME 3000 --name "Web app"
```

> **Security**: Do not publish VNC or remote desktop ports as public URLs — this exposes the desktop to the internet.

---

## 3. Standard Development Process on the Cloud Desktop

### 3.1 Access the Machine and Prepare Workspace

```bash
# Execute inside the machine (after SSH)
# Set WORKSPACE_DIR in private local configuration for this environment.
: "${WORKSPACE_DIR:?Set WORKSPACE_DIR in the private environment configuration}"
mkdir -p "$WORKSPACE_DIR"
cd "$WORKSPACE_DIR"
```

### 3.2 Clone / Push Code

Verify that `git` and, if needed, the GitHub CLI (`gh`) are installed and authenticated before use:

```bash
git clone REPO_URL          # or git pull / git fetch
# After commits and pushes (machine git requires credentials, use personal access tokens, never hardcode passwords)
git push origin BRANCH_NAME
```

### 3.3 Install Dependencies and Build

```bash
# Example: Node.js project
npm install
npm run build
npm run typecheck
npm test
```

### 3.4 Preview Frontend (Port Publishing)

```bash
# Start frontend service on the machine (listening on 3000)
npm run dev -- --host 0.0.0.0 --port 3000

# From another terminal (local), publish a public URL
instabox port publish INSTANCE_NAME 3000 --name "Frontend Preview"
```

### 3.5 Commit and Cleanup

1. All code changes must pass `typecheck` + tests (consistent with local development standards)
2. Commit messages follow shared rules `rules/git-conventions.md`, with `Agent: TOOL-ROLE` trailer (if submitted by AI tools)
3. `git push` is for code backup only; deployment still follows each project's `deploy/deploy.ps1`

---

## 4. Provider Limits and Environment-Specific Constraints

| Limit | Description | Workaround |
|-------|-------------|------------|
| Lifecycle / auto-pause | Behavior depends on provider, plan, and machine configuration | Read current provider documentation and verify the machine state before relying on persistence |
| Runtime / session duration | Limits vary by plan and service | Check current plan limits; split work into resumable tasks where appropriate |
| Concurrent machine count | Limits vary by account and plan | Check account quotas before creating or deleting resources |
| Storage capacity and persistence | Capacity, durability, and expansion options vary | Keep durable project data in approved version control or storage; verify backup and retention |
| Desktop and port exposure | Binding and public exposure depend on provider configuration | Verify listening address, authentication, TLS, and firewall policy before publishing |
| Virtualization features | Nested virtualization support varies by provider | Verify support explicitly; do not assume nested Docker or emulators are available |

---

## 5. Security and Compliance

1. **Never hardcode secrets**: API keys, tokens, and credentials must not be written to code. Use environment variables or private `.env` files excluded via `.gitignore`; keep machine-specific values in private configuration.
2. **Account-region consistency**: If your service terms require account region to match usage location, ensure your cloud desktop region is compatible. Misalignment may trigger verification or风控 — handle at your own risk.
3. **No sensitive data transfer**: Do not process personal privacy, trade secrets, or export-controlled data on cloud desktops unless compliance review is completed.
4. **Pause/stop when done**: Use `instabox suspend INSTANCE_NAME` or `instabox stop INSTANCE_NAME` when not in use to avoid wasting free tier minutes.

---

## 6. Enforcement (Checkpoints)

| Checkpoint | How to Execute | Consequence of Failure |
|------------|---------------|----------------------|
| Task suitability before starting | Manual review against §1 suitable/unsuitable list | Unsuitable tasks must not run on cloud desktop |
| Desktop/terminal accessibility after connecting | `instabox exec INSTANCE_NAME -- curl example.com` returns HTTP 200 | If unreachable, do not proceed with further development tasks |
| Code change verification | `npm run typecheck` + `npm test` (or project equivalent) | Any FAIL means task is not considered complete |
| Commit conventions | Commit message includes `Agent:` trailer (for AI tool submissions) | Missing trailer is considered missing attribution, requires manual logging |

---

## 7. Related References

- InstaBox official docs: https://instabox.sh/docs (`/docs/llms.txt` is the full index)
- CLI reference: https://instabox.sh/docs/reference/cli.md
- Desktop / ports: https://instabox.sh/docs/desktop.md, https://instabox.sh/docs/access/ports.md
- Shared rules entry: `AGENTS.md`
- Project deployment discipline: Each project's `deploy/cloudflare/deploy.ps1` or `deploy/deploy.ps1`
