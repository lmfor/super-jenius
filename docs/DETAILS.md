# Details

The short steps are in the [README](../README.md). This page is the rest: what the tools do, every command, and the sample.

Keys live in `~/super-jenius-keys.env`. `sleuth keys` creates that file and opens it. A `.env` in the folder you run from overrides it. `sleuth doctor` shows the path and which keys are filled in. It does not print the values.

Requirements live in `~/super-jenius-search.yaml`. `sleuth search` creates that file and opens it. The knobs are niche phrases, `min_employees`, `max_employees`, `max_owner_age`, and `states` (two-letter codes; empty means anywhere). Sleuth maps that file onto the criteria it already uses. Frank does not edit criterion ids. Precedence, from any directory: `--criteria`, then `./config/*.yaml` if that folder has one, then the home file, then the built-in mortgage-protection file. `sleuth doctor` prints which file is active and a one-line summary. Labels use the numbers in the file. Spreadsheet column names stay `employees_criterion` and `age_criterion`.

When `states` is set, hunt adds those states to the search, and each lead gets a location check. It passes when the site, an address, or a license shows a listed state. It fails only when there is a clear home state somewhere else. Otherwise it stays unknown. With no states, that check is skipped.

`sleuth hunt --limit 50` looks for new agencies and writes `sleuth-hunt/leads.xlsx`. With no Serper or Brave key, if DuckDuckGo is blocked or returns nothing, hunt prints one line: add `SERPER_API_KEY` (free tier at serper.dev) via `sleuth keys`. It does not print a stack trace.

`sleuth enrich your-leads.csv` needs `company` and `website`. It also reads owner name, email, phone, age, and employees. Headers ignore case and spaces, so `Company`, `Website`, and `Owner Name` work. Filled cells stay filled. Output is `sleuth-enrich/leads.xlsx`.

`foreman run spec.md` supervises a real coding CLI. It needs an LLM key in the keys file and Claude Code, Codex, or the Cursor CLI installed. The spec is markdown. The build lands in `builds/<name>/`. `foreman demo` is the loop that has actually been run. A real Claude, Codex, or Cursor build has not been verified from this repo.

# super-jenius


Frank, you already find the agencies, scrape the sites, and screen them. Two things still hurt.

One: the contact. You run PDL, Enrich.so, FullEnrich, Apollo, the rest of the cascade, then Google dorking, and you still miss a lot. The miss is not random. Sometimes you have no owner. Sometimes you have the owner and no email. Sometimes you have the email and no phone. Sometimes you have no idea how old they are. Trying another vendor is the same search with a new invoice.

Two: building with AI. Ninety percent of it is waiting so you can click the "ok, do the next thing" button. You wanted one model supervising another until the thing actually works.

This repo is those two tools. The name is the joke. The tools are not.

- `sleuth` fills the holes in a lead, and it changes the search based on which hole it is. Unknown is kept. It is not thrown out as a no.
- `foreman` tells a coding agent what to do, runs your checks, and does not stop because the agent said "done." The checks say done.

No API key is required to see either one work.

## Three minutes

One line. Mac or Linux. It installs [uv](https://docs.astral.sh/uv/) if you don't have it, then installs both commands.

```bash
curl -fsSL https://raw.githubusercontent.com/lmfor/super-jenius/main/bootstrap.sh | sh
```

Already have uv or pipx:

```bash
uv tool install git+https://github.com/lmfor/super-jenius.git
# or
pipx install git+https://github.com/lmfor/super-jenius.git
```

Already have this folder (a clone or the zip):

```bash
./bootstrap.sh
```

Then, in the same terminal if `sleuth` is not found yet:

```bash
export PATH="$HOME/.local/bin:$PATH"
sleuth doctor
sleuth demo
foreman doctor
foreman demo
sleuth enrich --demo-csv
```

`sleuth doctor` tells you which sources are on and the exact line to add to `.env` for each one that isn't. `sleuth env-example > .env` writes the template.

`sleuth demo` reads a built-in list of real life agencies, with no key and no spreadsheet of yours, and writes `sleuth-demo/leads.xlsx`.

`foreman demo` runs the supervise loop on a toy spec. The supervisor and the builder are stubs, so it needs no key and no Claude/Codex/Cursor install. The checks and the git commits are real.

`sleuth enrich --demo-csv` is the other way you'll use it: a CSV you already have, blanks only. Cells you already filled are left alone.

## What sleuth is for

Your pipeline, in your order:

discover, scrape, screen with a script, and if the script isn't sure, send an agent to read the site. Then the enrichment cascade. Then dorking.

Sleuth is the piece after the cascade, and it can also run the whole mortgage-protection pass on its own.

```bash
sleuth enrich my-leads.csv --out runs/enrich
sleuth hunt --limit 20 --out runs/hunt
sleuth demo
```

`enrich` is the plug-in. Give it the CSV your cascade already produced (`company`, `website`, and whatever else you found). It fills only the empty fields.

`hunt` tries to discover sites, then does the rest. With no search key it uses DuckDuckGo's HTML results. That works until DuckDuckGo asks for a captcha, which it did from the machine that produced the sample below. A `SERPER_API_KEY` or `BRAVE_API_KEY` makes discovery reliable. Until then, `demo` and `enrich` don't need it.

The criteria live in a file, not in the code. `config/mortgage-protection.yaml` is the example: independent, not captive; specializes in mortgage protection; about 5 to 100 employees; owner, founder, or CEO under 50. Edit it for the next niche. If that file isn't in the current directory, the built-in copy is used.

### Pass, fail, and "we don't know"

Every criterion is `PASS`, `FAIL`, or `UNKNOWN`, with the reason and a URL when there is one.

- One `FAIL` and the row is `disqualified`. It stays in the sheet.
- No fails, but something is unknown, and the row is `needs_review`. It is not deleted. This is the false-negative problem you and Leo were talking about. A missing headcount is not "they have the wrong headcount."
- Every required criterion passes and the row is `qualified`. On the sample below, zero rows got there. Headcount and age are the holes. That's the honest result, not a shy one.

The `evidence` column is the actual sentence from the page that says "mortgage protection," plus the page URL. Not a summary of the sentence. The xlsx has a second sheet with one row per quote.

### The search changes with the hole

After the site is read, sleuth looks at what's still blank and picks the next source from that, not from a fixed vendor list.

| What's missing | What it tries next |
| --- | --- |
| No owner | the about/team page, then a state license record, then company officers, then a search for "owner / founder / CEO" |
| Owner, no email | Hunter, Enrich.so, FullEnrich, Apollo, PDL, then name-plus-domain patterns |
| Email, no phone | the site, the license file, Google Places |
| No age | the page, then a license issue date as a floor, then a search. Never a birthday we didn't see |
| No headcount | the page ("team of 12"), then PDL or Apollo's company number |

A guessed email is not written down as found. Patterns are listed in `email_candidates` after an MX check. They become the email only when the address is actually on the site, or when a verifier (MillionVerifier, ZeroBounce, NeverBounce, Reoon) says it's valid. Sleuth does not open SMTP port 25. It's blocked from most places and it annoys mail servers.

Age is an estimate with a range and a reason. A Texas license issued in 2017 means "at least about 27," not "he is 27." Under 50 passes only when the top of the range is under 50. A floor of 50 or older fails. Anything in between stays `UNKNOWN`. Do not put the floor in a subject line.

Freshness is on the row: did the site load, does the domain have MX, is the person's name still on the page, is the license expiration in the future.

It runs several agencies at once, waits between requests to the same host, caches pages on disk, skips anything `robots.txt` disallows, and writes a checkpoint so a second run resumes.

### The sample

`sleuth demo` on 29 Nov 2026, no API keys, 12 real sites. The sheet is `samples/demo/leads.xlsx` (and `.csv`).

| | |
| --- | --- |
| Leads | 12 |
| Qualified | 0 |
| Disqualified | 0 |
| Needs review (kept) | 12 |
| Owner name | 10/12 |
| Owner email | 5/12 |
| Phone | 8/12 |
| Age estimate | 4/12 (floors, not birthdays) |
| Employees | 0/12 |

What came off the sites, with no key: Alek Mires `amires@miresagency.com` (806) 484-0349, and a Texas license issued 2017 so the age floor is 27+. Roy Bryant `r.bryant@bigtimeins.com` (559) 571-2525. Anthony Buck `anthony@tenpointfg.com` (586) 899-1003. That address is printed next to his name, on tenpointfg.com, which is not the site's domain. Gabriel Mohr, phone on the site, email only the generic inbox so his address stays blank and the patterns are listed, not mailed. Chelsea Ruiz's gmail and Chandler Rust's gmail, both printed on their sites. Chelsea's NPN is on the site; the Texas file lists Chelsea Ruiz-Ibarra, license issued 2026, floor 18+. Trisha Benish. Calvin Barash, from an NPN on the Keeper site matched to the Texas file (license issued 2025, floor 19+).

What stayed unknown, and why:

- Headcount. None of the twelve sites say how many people work there. That is `UNKNOWN`, not a fail. Ten Point lists two co-owners and sells a benefit for "W-2 employees." The "2" is the tax form. "Your business has at least 10 employees" is about the reader's payroll, not Ten Point's staff. Neither one is a headcount.
- Age. A license issue date is a floor. Alek's 2017 license does not tell you he is under 50. Chelsea's 2026 license, Calvin's 2025 license, and Trisha's 2024 license are floors too (18+, 19+, 20+). None of them clears "under 50." Michael Roberts at Shield Your Mortgage was not given an age. The Texas file has many people with that name, the phone on the site is a California number, and the only Dallas address on the page is a template ("123 Insurance Ave"). A shared name is not a match, so the row stays for you to look at.
- Wilkins Oakmont and Protect Your Goose. The pages we could read didn't name an owner, an email, or a phone.
- DuckDuckGo. All 12 gap searches came back as a captcha ("bots use DuckDuckGo too"). Discovery and "google the missing fact" need a search key from this kind of network. The site crawl did not.
- Employee count and a confirmed age are what a key is for. PDL is the one that actually has a birth year. Nobody should pretend a license date is one.

Scoreboard from that run:

| Source | Calls | Hits | Hit rate | Fields | Note |
| --- | --- | --- | --- | --- | --- |
| website | 12 | 10 | 83% | 22 | the page itself |
| texas license open data | 10 | 4 | 40% | 5 | 2 skipped, wrong state |
| email patterns | 7 | 0 | 0% | 0 | 5 domains had MX and a candidate list. Not confirmed, so not "found" |
| duckduckgo | 12 | 0 | 0% | 0 | captcha. Add `SERPER_API_KEY` or `BRAVE_API_KEY` |
| every paid vendor | 0 |  |  |  | no key, not called |

Set `SLEUTH_COST_HUNTER=0.03` (your real price, not a guess) and the scoreboard adds cost per found contact. Blank means blank. Sleuth will not invent a price.

### Which key unlocks what

Zero-key, always on: the site crawl, the PASS/FAIL/UNKNOWN screen, evidence quotes, MX and email patterns, Texas Department of Insurance open data.

Not automated, on purpose:

- NAIC State Based Systems, [the lookup](https://sbs.naic.org/solar-external-lookup/). Their terms forbid scripting the download. Sleuth gives you the link. Use it by hand.
- NIPR's Producer Database. It's a paid subscriber product and there is no public API. Buying a seat does not make this build call it. The Texas file is the free license source that actually answered.

| Key | Unlocks |
| --- | --- |
| `XAI_API_KEY` | Grok. Reads the page when the heuristic is unsure, and it's the foreman supervisor. Set `SJ_LLM_PROVIDER=xai` if you have more than one key. Default model `grok-4-fast`, override with `SJ_LLM_MODEL`. |
| `ANTHROPIC_API_KEY` | Same job, Claude. `SJ_LLM_PROVIDER=anthropic`. |
| `OPENAI_API_KEY` | Same job, GPT. `SJ_LLM_PROVIDER=openai`. |
| `SERPER_API_KEY` or `BRAVE_API_KEY` | Search that doesn't captcha. Also `SERPAPI_API_KEY`, or `GOOGLE_CSE_KEY` plus `GOOGLE_CSE_CX`. |
| `HUNTER_API_KEY` | Hunter email finder. |
| `ENRICHSO_API_KEY` | Enrich.so. |
| `FULLENRICH_API_KEY` | FullEnrich email and phone. |
| `APOLLO_API_KEY` | Apollo match, plus a headcount estimate. |
| `PDL_API_KEY` | People Data Labs. Email, phone, birth year, headcount. This is the age key. |
| `MILLIONVERIFIER_API_KEY`, `ZEROBOUNCE_API_KEY`, `NEVERBOUNCE_API_KEY`, `REOON_API_KEY` | Turns a pattern into valid or invalid. First key that's set is the one used. |
| `GOOGLE_PLACES_API_KEY` | Business phone, and only when the Places website matches the agency domain. |
| `OPENCORPORATES_API_TOKEN` | Officers. The API requires a token. |

Cost, roughly: the zero-key run costs you time and a polite crawl. A keyed run costs whatever that vendor charges per call. Put the number in `SLEUTH_COST_HUNTER` and the others listed in `.env.example` if you want the scoreboard to show dollars per contact actually found. That's how you see which vendor is earning the invoice.

## What foreman is for

You describe the result. Foreman tells a coding agent to build it, runs the commands you named, and if the same failure happens again it throws out the approach, reverts to the last green commit, and tries a different one. It stops when the checks pass, when it's gone in circles, or when it hits the iteration cap or the spend cap.

A spec is a markdown file:

```markdown
---
title: tip calculator
checks:
  - python3 -c "from tip import tip; assert tip(100, 15) == 15"
---

# Goal

Write tip.py with tip(bill, percent) returning the tip as an int.

## Acceptance criteria

- Both example calls pass.
```

```bash
foreman run spec.md --builder claude
foreman idea "a one-screen mortgage worksheet that doesn't look like every other one"
foreman batch specs/ --out builds/
foreman demo
```

`idea` with no LLM key writes a draft spec and stops. It will not pretend a blank check is a pass. With a key, the supervisor expands the sentence into a spec.

`batch` is the "ten apps this week" lever. A folder of specs, or a text file with one idea per line. Each one gets its own directory. Verifying quality is still the hard part, which is why the checks are yours. Foreman will not call something done because the builder sounded confident.

Builders, in the order it looks for them: Claude Code (`claude -p`), OpenAI Codex CLI (`codex exec`), Cursor's CLI (`agent` or `cursor-agent`), Aider. `foreman doctor` prints the install line for whichever one is missing. They edit files through their own CLI. Nothing here drives a browser and clicks the IDE.

### Replit

Replit Agent does not have an API key you drop in `.env`, and there is no public REST endpoint that builds an app. The supported programmatic path is their MCP server, OAuth in a browser, at `https://mcp.replit.com/server/mcp`. The tools on the other side of that are things like create-app-from-prompt and update-app. The Enterprise Admin API is account housekeeping, not a builder.

Foreman does not speak that MCP. When a build is green, take the project folder and import it into Replit if you want it hosted there. The friend who had a bot clicking Replit until it worked was automating the UI. This doesn't. The agent that can run a CLI is a better employee than the one that has to find the button.

`foreman demo` proves the loop without any of that. On the last run here: iteration 1 failed the check, iteration 2 failed the same way, the loop forced a different approach, iteration 3 passed, and git has the green commit. Transcript is in the project folder under `.foreman/transcript.jsonl`.

Optional: `FOREMAN_WEBHOOK_URL` gets a POST when a build finishes or gets stuck. That URL can be a Slack incoming webhook, an [ntfy](https://ntfy.sh) topic, or whatever you already use to poke Telegram. `FOREMAN_MAX_ITERATIONS` defaults to 8. `FOREMAN_STUCK_AFTER` defaults to 3. `FOREMAN_MAX_USD` does nothing until you also set `FOREMAN_USD_PER_SUPERVISOR_CALL` to what you actually pay.

A spec can name `smoke_url`. If Playwright is installed (`pip install 'super-jenius[browser]'` and `playwright install chromium`), foreman saves a screenshot the supervisor can look at when the model accepts images. If Playwright isn't installed, that step is skipped and the build is not failed for it.

## Before you mail anyone

- CAN-SPAM: your real postal address, an honest subject line, and a working unsubscribe. A scraped address doesn't waive any of that.
- TCPA: the phone on the sheet might be a cell. Don't autodial it. If you're not sure you have consent, write the email.
- The site's terms, and the people-search vendors' terms, are yours to follow. Sleuth doesn't log into anything, doesn't bypass a paywall, and doesn't fetch a path `robots.txt` disallows.
- Age on this sheet is an estimate. Don't write "you're 47."

## Tests

```bash
uv venv && uv pip install -e ".[dev]"
uv run pytest
```

The foreman tests run the real loop with the stub supervisor and stub builder: stuck detection, revert to the last green commit, the spend cap, and a webhook. No model is called.
