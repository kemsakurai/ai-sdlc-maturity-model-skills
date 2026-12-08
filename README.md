# ai-sdlc-maturity-model-skills

English | [日本語](README.ja.md)

An agent skill that assesses how maturely a team uses AI across its software development lifecycle (AI-SDLC), based on the git history, files, Issues, PRs and GitHub Actions runs of a GitHub repository.

| Skill | Invocation | What it does |
| --- | --- | --- |
| [`assessing-ai-sdlc-maturity`](skills/assessing-ai-sdlc-maturity/SKILL.md) | `/assessing-ai-sdlc-maturity` | Scores a repository against a fixed criteria sheet (16 items × 7 levels) and records the baseline and re-assessments in a parent GitHub Issue |
| [`advising-ai-sdlc-improvements`](skills/advising-ai-sdlc-improvements/SKILL.md) | `/advising-ai-sdlc-improvements` | Takes the frozen scoring result and your team's context (people, time, deadlines, constraints, priorities) and advises which improvements to do in what order — **without changing any score** |

> **Language.** The skill (`SKILL.md`), its criteria sheet and the generated reports are written in **Japanese**. This README is a translation of [`README.ja.md`](README.ja.md). The skill works on repositories in any language, but the report you get back is in Japanese.

## What it can and cannot do

**What it can do**

- Reads primary evidence from the repository (commits, PR review status, workflow run results, ADRs, tests, labels and so on) read-only, and packs it into a keyed JSON.
- Scores 16 items from −1 to 5 based on that JSON, and reports per-axis scores, the overall median and minimum, the gap to the next level, and recommended actions.
- Turns each recommended action into an Issue with acceptance criteria written in evidence keys (for example `c.adr_duplicates == []`). In quarterly re-assessments it explains what changed by diffing against the previous JSON.

**What it cannot do (please read)**

- Evidence is **only what lives on GitHub**. Procedures agreed verbally, retrospectives run in other tools such as Slack or Notion, and internal monitoring dashboards — any process not managed on GitHub — are invisible to it. Teams that run many such processes will be scored **lower** than reality, so treat the result as **reference information**.
- The output is not a final verdict; it is a **draft for discussion**. We recommend going through it with your team: "this one we actually run like this", "yes, this one really is weak". Record what you learn about processes outside GitHub as a comment on the parent Issue; it helps the next re-assessment.
- After scoring, for the items among monitoring, data management, synthetic user research, continuous improvement, value measurement and vision (G, H, M, N, O, P) where no evidence was found on GitHub, the skill **asks you once, all at once**, whether the process is run outside GitHub. Answers are only recorded in the "external operation" column; **scores do not change**. In environments where it cannot ask (cloud sessions, CI and so on) it does not ask, and notes this under "limits of the assessment".

For what a report looks like, see the [example report](docs/example-report.md), built on a fictional repository (in Japanese). For results of assessing five well-known public OSS repositories (Cline, GitHub CLI, pnpm and others), see the [external repository verification report](docs/external-verification.md).

## Requirements

- [Claude Code](https://docs.claude.com/en/docs/claude-code) (or any agent that can read `SKILL.md`-format skills)
- Python 3.8 or later (standard library only) and `git` (2.22 or later). Evidence collection, score aggregation and agreement checks all run on Python (`python3`, or `py -3` / `python` on Windows), so `bash` and `jq` are not needed and Windows works from PowerShell or the Command Prompt as is. The collector checks Python and `git` before it starts and, if either is missing or too old, stops with exit code 3 and prints the install command (`winget` on Windows).
- [GitHub CLI](https://cli.github.com/) (`gh`), authenticated with `gh auth login` using an account that can read the target repository. In cloud environments without `gh` (such as Claude Code on the web), download a binary from the [official releases](https://github.com/cli/cli/releases) and authenticate with the `GH_TOKEN` environment variable. Evidence collection also works without the GraphQL API, using the REST API.
- The target repository must be on GitHub

## Installation

### As a user skill (recommended on macOS / Linux)

This makes `/assessing-ai-sdlc-maturity` available from every project. On Windows, use the plugin below instead: creating symlinks on Windows needs Developer Mode or administrator rights, and `ln -s` in Git Bash silently copies the directory unless configured otherwise.

```sh
git clone https://github.com/kemsakurai/ai-sdlc-maturity-model-skills.git ~/ai-sdlc-maturity-model-skills
mkdir -p ~/.claude/skills
ln -s ~/ai-sdlc-maturity-model-skills/skills/assessing-ai-sdlc-maturity ~/.claude/skills/assessing-ai-sdlc-maturity
ln -s ~/ai-sdlc-maturity-model-skills/skills/advising-ai-sdlc-improvements ~/.claude/skills/advising-ai-sdlc-improvements
```

To update, run `git pull` in the cloned directory. You may also copy the `skills/assessing-ai-sdlc-maturity` directory instead of using a symlink. The copyright and license notices are at the end of `SKILL.md` and in the "出典とライセンス" (sources and licenses) section of `criteria.md`; do not remove them when copying.

### As a Claude Code plugin (recommended on Windows)

```text
/plugin marketplace add kemsakurai/ai-sdlc-maturity-model-skills
/plugin install ai-sdlc-maturity@ai-sdlc-maturity
```

When installed as a plugin, the invocation name is `/ai-sdlc-maturity:assessing-ai-sdlc-maturity`.

### Without installing

In cloud sessions where you cannot write to the home directory (`~/.claude/skills`), you can use the skill without installing it. Clone this repository into a working directory, ask the agent to read `skills/assessing-ai-sdlc-maturity/SKILL.md`, and have it assess following those steps. `criteria.md`, `references/` and `templates/` are referenced by relative path from `SKILL.md`, so keep the directory layout as is.

```sh
git clone https://github.com/kemsakurai/ai-sdlc-maturity-model-skills.git /tmp/ai-sdlc-maturity-model-skills
# Example request to the agent:
#   Read /tmp/ai-sdlc-maturity-model-skills/skills/assessing-ai-sdlc-maturity/SKILL.md
#   and assess path/to/repo by those steps, in no-write mode.
```

## Usage

Start Claude Code in the target repository's directory and invoke the skill as below. The model never starts it by itself; it runs only when you call it explicitly.

```text
/assessing-ai-sdlc-maturity                 # first assessment of the current repository
/assessing-ai-sdlc-maturity path/to/repo    # specify a path
/assessing-ai-sdlc-maturity reassess #123   # re-assess against the baseline in parent Issue #123
/assessing-ai-sdlc-maturity reassess ./assessment-2026-09-25.json  # compare with a baseline saved to a file
/assessing-ai-sdlc-maturity no-write        # assess without writing to the repository or to GitHub
```

The keywords have Japanese equivalents: `再評価` for `reassess` and `書き込みなし` for `no-write`. Both forms are accepted.

The first run goes as follows.

1. It inspects the repository's layout (languages, how tests are written, pre-commit, task runner and CI, ADR location, label scheme and so on), and from the bundled template generates an evidence-collection script specific to that repository (default `scripts/ai-sdlc/collect_evidence.py`). The destination is confirmed at run time. The generated path is recorded in one line in the agent instructions file (`AGENTS.md`, `CLAUDE.md` and so on; the README if there is none).
2. It runs the script to get the evidence JSON. The script is read-only and never touches `.env`. The default window is 90 days.
3. It scores the repository against `criteria.md`.
4. For items among G, H, M, N, O and P where no evidence was found on GitHub, it asks whether the process is run outside GitHub. Answers are recorded in the "external operation" column of the scoring table (`申告あり` = declared, `申告なし` = not declared) and do not change the score. On a re-assessment it shows your previous answers and asks whether anything changed.
5. It outputs the result.
6. It records the result and the JSON in a parent GitHub Issue, and files each recommended action as an Issue. Before writing, it shows the destination and the content and asks for confirmation. If you do not want to record to Issues, it can save the JSON and the report to files (`assessment-<date>.json` / `.md`), and you pass that path in the next re-assessment.

Commit the generated script to the repository. Later runs reuse it, which keeps the yardstick the same across re-assessments. The script header carries an MIT copyright notice; keep it when you commit.

When you cannot, or do not want to, write to the repository, call it with `no-write`. The script is generated temporarily outside the repository, and nothing is appended to the instructions file and no Issue is created. The settings embedded in the script are kept in the evidence JSON under `header.config`, so the same script can be regenerated next time with the same yardstick. When assessing an external repository by cloning it into a temporary directory, a checkout can abort in some environments if the repository uses Git LFS, so we recommend fetching with `GIT_LFS_SKIP_SMUDGE=1 git clone --depth 100 <URL> <temporary directory>`.

What gets assessed is the files git tracks in your local checkout. If your checkout is behind the latest default branch, recently added instructions files and the like will be missing. The skill checks for this drift before running and, if needed, checks out the latest default branch into a temporary worktree and assesses that (your working tree is left untouched).

### Writing to GitHub and personal names

- This skill **creates Issues and posts comments** in the target repository. You need to be logged in with `gh auth login` using an account that can create Issues. Every write is confirmed before it is performed.
- The evidence JSON includes commit author names (`header.authors_top5`) and PR author logins (`l.pr_authors_window`). For public repositories these are replaced with placeholder names such as `author-1` when collected (`--anonymize-authors` of the evidence-collection script). Counts and rankings are kept.
- When using it on a repository someone else maintains, get the maintainers' approval before creating Issues.

### Getting improvement advice

At the end of an assessment, the scoring skill freezes its result into `assessment-<date>.result.json` (scores, the evidence keys behind them, and the verbatim next-level criteria, with a hash of the evidence JSON) and asks whether you want advice tailored to your team. The advice runs as a separate skill **in a fresh context**, so the scoring conversation cannot leak into it and the advice cannot leak back into the next scoring.

```text
/advising-ai-sdlc-improvements ./assessment-2026-12-05.result.json                       # asks the questionnaire first
/advising-ai-sdlc-improvements ./assessment-2026-12-05.result.json ./context-profile.json # reuse saved answers
/advising-ai-sdlc-improvements ./assessment-2026-12-05.result.json no-profile            # no context: smallest steps on the lowest items only
```

- It asks 13 questions at once: why you want AI in your lifecycle (strategic goal), which of the four Key Value Areas of Evidence-Based Management you most want to improve, which items you intend to move by the next assessment, and your team's situation (people, hours per week, next assessment date, items you do not want to raise, production users, CI/SaaS budget, limits on sending code to external AI, risk appetite, ongoing work, decisions that need someone outside the team). Any question can be answered "don't know"; answers are never guessed. You choose where the answers are stored; by default they are written neither to the repository nor to public Issues.
- Each action is written as a hypothesis with a success measure decided up front (an expression over evidence keys), a guardrail with a stop condition, and who has to decide (the team, or a named role outside it). It never claims "this will reach level N".
- Actions are ordered by a fixed rule — a cost-of-delay proxy (overlap with what you declared, plus whether the item sets the overall minimum) divided by size — so the same input gives the same order. Next time you pass the previous advice, and the outcome of each action is recorded against the new evidence. The grounding in Evidence-Based Management, and where the rule is a design choice rather than theory, is in [`references/theory.md`](skills/advising-ai-sdlc-improvements/references/theory.md) (Japanese).
- `scripts/check_advice.py` computes the candidates and the order, and checks the advice mechanically (frozen hashes, no rescoring fields, no level claims, candidate items only, required hypothesis / success measure / guardrail / decider, order, assumptions backed by declared answers, outcomes of the previous actions) before it is shown to you.

## How scoring works

- **Scale**: seven levels — −1 (resistant) / 0 (ad hoc) / 1 (exploring) / 2 (structured) / 3 (established) / 4 (integrated) / 5 (transformative). An item's score is the highest level reached by meeting the criteria consecutively from level 1.
- **Existence and operation are distinguished**: a rule or workflow that merely "exists" caps at level 2. Level 3 and above need evidence of execution (counts of successful runs, dates, logs).
- **The overall score** reports both the median across all items and the minimum (tiered compliance). The item that sets the minimum is the largest operational risk.
- The full criteria are in [`criteria.md`](skills/assessing-ai-sdlc-maturity/criteria.md) (Japanese), and the meaning of each evidence key is in [`references/evidence-keys.md`](skills/assessing-ai-sdlc-maturity/references/evidence-keys.md).

## Layout

```text
.
├── .claude-plugin/            # Claude Code plugin / marketplace definitions
├── .gitattributes             # keeps scripts LF on Windows checkouts
├── .github/workflows/test.yml # CI (shellcheck and tests/ on Ubuntu and Windows)
├── docs/
│   └── example-report.md      # example output (fictional repository)
├── tests/
│   ├── collector_test.py         # regression tests for the evidence-collection template (Python)
│   ├── collector_parity_test.py  # checks that the Python and frozen bash collectors produce the same evidence JSON
│   ├── collector_fixture.py      # shared fixture repository for the collector tests
│   ├── fake_gh.py                # fake gh that reproduces success and failure modes without touching GitHub
│   ├── template_test.sh          # regression tests for the frozen bash collector
│   ├── verify_assessment_test.sh # regression tests for score aggregation, evidence checks and agreement
│   ├── advising_test.sh          # regression tests for result freezing and advice constraint checks
│   └── consistency_test.sh       # cross-file consistency checks for versions, evidence keys and skill references
├── skills/
│   ├── advising-ai-sdlc-improvements/
│   │   ├── SKILL.md              # improvement advice (steps and rules)
│   │   ├── references/
│   │   │   ├── questionnaire.md     # context profile questions and storage rules
│   │   │   ├── advice-format.md     # advice.json format
│   │   │   ├── theory.md            # grounding in Evidence-Based Management and its limits
│   │   │   └── kva-map.json         # items mapped to EBM Key Value Areas (design choice)
│   │   ├── scripts/
│   │   │   └── check_advice.py      # candidate items, ordering and constraint checks for advice
│   │   └── templates/
│   │       ├── context-profile.template.json
│   │       ├── advice.template.md   # advice document template
│   │       └── action-issue.template.md  # issue template for one action
│   └── assessing-ai-sdlc-maturity/
│       ├── SKILL.md              # the skill itself (steps)
│       ├── criteria.md           # criteria sheet
│       ├── references/
│       │   ├── collector-setup.md   # collector discovery, scaffolding, compatibility, no-write mode
│       │   ├── evidence-keys.md     # evidence key reference and fallback queries
│       │   ├── item-notes.md        # scores.json / items.json format (pending = null, per-item grounds) and check warnings
│       │   └── reassessment.md      # re-assessment, same-HEAD re-scoring, reproducibility, framework diff checks
│       ├── scripts/
│       │   ├── verify_assessment.py # score aggregation, per-item grounds checks and evidence sanity checks
│       │   ├── score_agreement.py   # agreement (weighted kappa) between independent re-scorings
│       │   └── freeze_result.py     # freezes the scoring result for the advice skill
│       └── templates/
│           ├── collect_evidence.template.py # evidence-collection template (Python, generates the repository's own script)
│           ├── collect-evidence.template.sh # frozen bash version up to 0.3.5 (comparison target only; removed in the next minor)
│           └── report.template.md   # report template
├── CHANGELOG.md
├── LICENSE                    # MIT License
├── README.md                  # English (this file)
├── README.ja.md               # Japanese
└── THIRD_PARTY_NOTICES.md     # third-party material referenced or adapted, and its licenses
```

## Versioning

This project follows [Semantic Versioning](https://semver.org/). The skill and the criteria sheet share a single version number, and `header.skill_version` and `header.criteria_version` in the evidence JSON always hold the same value.

- **patch** (e.g. 0.1.0 → 0.1.1): the wording of the criteria does not change. Fixes to how evidence is collected, or documentation touch-ups. Scores from versions that differ only in patch are comparable.
- **minor and above** (e.g. 0.1.x → 0.2.0): the wording or items of the criteria change. Scores cannot be compared with earlier ones as is.

See [`CHANGELOG.md`](CHANGELOG.md) (Japanese) for the change history.

## Sources and license

The code and documents in this repository are released under the [MIT License](LICENSE). The third-party materials below, however, remain under their respective owners and licenses. See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for details.

- **DEFRA "AI-SDLC Maturity Assessment"** (<https://github.com/DEFRA/ai-sdlc-maturity-assessment>): the seven-level scale, dimension names and the tiered-compliance scoring method are referenced. The per-item criteria take their viewpoints from the "Sample assessment questions" on each dimension page, but the wording is original. DEFRA's text is not reproduced; see the linked source for the original.
- **Gigacore "AI-Maturity-Model"** (<https://github.com/Gigacore/AI-Maturity-Model>, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)): the six axes and level names are used with modifications — translated into Japanese and mapped onto the items.

This skill is unofficial and is not affiliated with DEFRA or Gigacore.
