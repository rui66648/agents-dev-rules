---
name: repository-visibility
version: v1.0.0
type: rule
enabled: true
mode: [standard, creator]
updated: 2026-12-15
description: Repository visibility independence and public/private data boundary
applies_to:
  agents: ['all']
  phases: ['全程']
  project_types: ['全部']
  tech_stacks: ['全部']
---

# Repository Visibility Independence

## 1. Principle

The visibility of this shared rules repository does not determine the visibility of any repository that consumes these rules. Every repository owner independently decides whether each repository is **Public** or **Private**, based on its own business, security, legal, and operational requirements.

A public rules repository may be used by private business repositories. Reuse of public rules does not require publishing consumer source code, issues, project documentation, data, or deployment configuration.

## 2. Mandatory boundaries

AI agents and automation MUST:

1. Preserve the current visibility of every repository. Never change a repository between Public and Private unless the user explicitly requests that exact change.
2. Treat each repository's visibility as an independent owner-controlled setting; never infer it from another repository.
3. Keep private repository source code, business data, internal documents, customer information, credentials, tokens, secrets, private environment configuration, and infrastructure identifiers out of this public repository.
4. Use generic placeholders in public examples. Store machine names, account identifiers, IP addresses, paths, cloud regions, resource IDs, and environment-specific limits in private local or repository-specific configuration.
5. Before copying or deriving content from a private repository into a public repository, perform a disclosure review and obtain explicit user authorization for the specific content.
6. Never make a private repository public, or a public repository private, as a side effect of initialization, deployment, migration, or automation.

## 3. Safe reuse model

- Shared public rules: generic workflows, reusable templates, non-sensitive scripts, and public documentation.
- Private business repositories: product source, business requirements, customer data, internal architecture, and operational records.
- Private configuration: credentials, environment variables, machine-specific values, infrastructure identifiers, and deployment secrets.
- Public examples: synthetic values and clearly marked placeholders only.

## 4. Enforcement checklist

Before every write or sync into this public repository, verify:

- [ ] Target repository is the intended public rules repository.
- [ ] No private source, business data, customer data, or internal document is included.
- [ ] No credentials, tokens, secrets, or private environment values are included.
- [ ] Machine names, IPs, paths, regions, account IDs, and resource IDs are generic placeholders.
- [ ] No repository visibility setting is being changed.
- [ ] Any content derived from a private repository has explicit, scope-specific user authorization.

If any item cannot be verified, stop the publication and ask the user. Do not assume that content is safe merely because it was accessible to the agent.
