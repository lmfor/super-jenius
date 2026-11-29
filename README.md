# super-jenius

`sleuth` finds missing lead contacts and checks if a lead qualifies. `foreman` is one AI supervising another AI's build until the checks pass.

## Install

Mac or Linux. Open a new terminal afterward.

```bash
curl -fsSL https://raw.githubusercontent.com/lmfor/super-jenius/main/bootstrap.sh | sh
```

## Try it

```bash
sleuth demo
foreman demo
```

No keys. Output: `sleuth-demo/leads.xlsx` and `foreman-demo/`.

## Add keys

`sleuth keys` opens `~/super-jenius-keys.env`. PDL or Apollo for headcount and age. An LLM key (xAI, Anthropic, or OpenAI) for foreman. Serper or Brave for search.

## Set your requirements

`sleuth search` opens `~/super-jenius-search.yaml`. Niche, staff size, max owner age, and states. Empty states means anywhere.

## Find new leads

```bash
sleuth hunt --limit 50
```

Writes `sleuth-hunt/leads.xlsx`. With no search key, hunt stops and tells you to add `SERPER_API_KEY` (free tier at serper.dev).

## Fill gaps in your own list

CSV needs `company` and `website`. It also reads owner name, email, phone, age, and employees. `Company`, `Website`, and `Owner Name` are fine.

```bash
sleuth enrich your-leads.csv
```

Writes `sleuth-enrich/leads.xlsx`. Cells you already filled stay filled.

## Run foreman on your own project

Needs an LLM key, plus Claude Code, Codex, or the Cursor CLI. The spec is a markdown file.

```bash
foreman run spec.md
```

The build lands in `builds/<name>/`. `foreman demo` was run here. A real Claude, Codex, or Cursor build was not.

Something off? Run `sleuth doctor`.

More detail: [docs/DETAILS.md](docs/DETAILS.md)
