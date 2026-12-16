
# Orbit — Project Instructions

## Primary Source of Truth

- `ORBIT_SPEC.md` is the primary source of truth for Orbit's product requirements, architecture, security model, features, scenarios, validation logic, and implementation decisions.
- Read `ORBIT_SPEC.md` before planning or implementing any feature.
- Follow its finalized decisions. Do not independently redesign, replace, or contradict approved architecture.
- If a requirement is unclear, ask before making a significant architectural decision.
- If a new decision changes the spec, update `ORBIT_SPEC.md` to reflect the agreed decision.

## Design System

- Before implementing frontend UI, read `.agent/skills/design-system/SKILL.md`.
- Follow that skill as the source of truth for UI design and component conventions.
- Do not create a competing design system.

## Development Approach

- Build incrementally using vertical slices.
- Each slice must include working functionality, controlled vulnerability behaviour where applicable, telemetry, automated validation, tests, and Developer Console visibility.
- Do not implement all vulnerabilities first and validation later.
- Keep the application runnable throughout development.
- Prefer implementation over unnecessary planning.

## Engineering Principles

- Enforce authentication, authorization, and permissions server-side.
- Never trust LLM output as authoritative security evidence.
- Keep the application local-first and self-contained.
- Follow the security and sandbox isolation requirements in `ORBIT_SPEC.md`.
- Add tests for new functionality and regression coverage for existing functionality.
