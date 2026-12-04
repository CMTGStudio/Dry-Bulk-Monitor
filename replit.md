# Dry Bulk Monitor

A static dashboard and preserved Python Streamlit app covering dry bulk exports,
China imports and shipping routes using IMF PortWatch.

## Run & Operate

- Run button — serves the generated `site/` folder on port 8000 in Preview.
- `python build_site.py` — regenerate static HTML, JSON, favicons and the social image.
- `cd site && python -m http.server 8000` — serve the static build manually.
- The original Streamlit app remains available at `/streamlit/` in Preview.
- `python3 -m streamlit run app.py --server.port 5000` — run the web app manually.
- `python3 main.py` — run the original console report.
- Python metadata and dependencies are defined in `pyproject.toml`.
- `pnpm --filter @workspace/api-server run dev` — run the API server (port 5000)
- `pnpm run typecheck` — full typecheck across all packages
- `pnpm run build` — typecheck + build all packages
- `pnpm --filter @workspace/api-spec run codegen` — regenerate API hooks and Zod schemas from the OpenAPI spec
- `pnpm --filter @workspace/db run push` — push DB schema changes (dev only)
- Required env: `DATABASE_URL` — Postgres connection string

## Stack

- pnpm workspaces, Node.js 24, TypeScript 5.9
- API: Express 5
- DB: PostgreSQL + Drizzle ORM
- Validation: Zod (`zod/v4`), `drizzle-zod`
- API codegen: Orval (from OpenAPI spec)
- Build: esbuild (CJS bundle)

## Where things live

_Populate as you build — short repo map plus pointers to the source-of-truth file for DB schema, API contracts, theme files, etc._

## Architecture decisions

_Populate as you build — non-obvious choices a reader couldn't infer from the code (3-5 bullets)._

## Product

_Describe the high-level user-facing capabilities of this app once they exist._

## User preferences

_Populate as you build — explicit user instructions worth remembering across sessions._

## Gotchas

_Populate as you build — sharp edges, "always run X before Y" rules._

## Pointers

- See the `pnpm-workspace` skill for workspace structure, TypeScript setup, and package details
