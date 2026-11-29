# super-jenius

`sleuth` finds missing lead contacts and owner info, and checks if a lead qualifies. `foreman` is one AI supervising another AI's build until the checks pass.

## 1. Install

Mac or Linux. One line. Open a new terminal window afterward.

```bash
curl -fsSL https://raw.githubusercontent.com/lmfor/super-jenius/main/bootstrap.sh | sh
```

## 2. Try it with no keys

```bash
sleuth demo
foreman demo
```

## 3. Add API keys (optional, for more data)

Keys go in `~/super-jenius-keys.env`. Run `sleuth keys` to open that file.

PDL or Apollo matter most for headcount and age. An LLM key (xAI, Anthropic, or OpenAI) matters most for foreman. Serper or Brave matters most for search.

## 4. Run on your own leads

```bash
sleuth enrich your-leads.csv
```

The spreadsheet lands in `sleuth-enrich/leads.xlsx` in the folder where you ran the command.

Something off? Run `sleuth doctor`.

More detail: [docs/DETAILS.md](docs/DETAILS.md)
