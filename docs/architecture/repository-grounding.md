# Repository grounding

`repository-grounding` answers one question before a spec, plan, or change is
written: *what already governs these paths?* You give it a set of repository
paths, and it runs up to seven read-only probes chosen by workflow stage. It
prints evidence and never edits, blocks, or decides.

The calling workflow reads the report and acts on it. A code-intelligence
provider can add labelled evidence beside the report. The report stands without
one.

## 1. Two skills split the question by its shape

A path-seeded question belongs to `repository-grounding`. An open question
belongs to `repository-exploration`. Both ship in the `core` pack and both
declare the `filesystem_read_untrusted` boundary.[^1]

| Skill | Input | Output | Owns |
| --- | --- | --- | --- |
| `repository-grounding` | Relative paths the change will touch | A report of governing files, references, pins, gates, co-change partners, and dead references | The probe set and its report shape |
| `repository-exploration` | A pending decision, such as which files a plan must touch or whether a rename is safe | Attributed evidence with a stated stopping rule | Provider selection, attribution, and the locator reader for open questions |

`new-spec` is the shipped consumer. Before it generates candidate designs, it
runs the grounding inquiry with the paths the spec touches as discovery seeds,
then reads the effective root and scoped `AGENTS.md` files.[^2]

## 2. Probes are chosen by stage, and cost follows the seed set

A run costs as much as its seed set and the files those seeds reference. It
does not scale with the repository. `--phase` picks the probes a stage can
use:[^3]

| Phase | Stage | Probes |
| --- | --- | --- |
| `discovery` | After durable outputs resolve destinations, before the spec body | surfaces, scoped rules, path refs, phrase pins, gates |
| `task` | Per plan task, seeded by that task's `Touches:` | scoped rules, path refs, phrase pins, gates, co-change |
| `review` | Over the authored artifacts | path refs, dead refs, co-change |
| `all` | Any | all seven |

At discovery nothing is written yet, so a dead-reference scan would look clean
for no reason. That probe runs only at review and under `all`.

| Probe | Reports |
| --- | --- |
| scoped rules | Governing guidance files above each seed, root-ward |
| path refs | Files that name a seed path |
| phrase pins | Files that quote a distinctive line from a seed file |
| gates | Runners that would execute a seed path |
| co-change | Files that historically move with a seed in Git history |
| surfaces | Known grounding surfaces that exist and carry content |
| dead refs | Paths a seed names that no longer resolve |

## 3. The report states facts and never fails a run

Four rules hold for every probe.[^3]

- **It reports and does not decide.** Exit status is 0 whenever the inquiry
  ran, even when every probe found nothing. Exit 2 means a seed path left the
  invocation root, or the command line was wrong. No exit code means "found
  something".
- **Absent input is a named outcome.** Co-change on a repository with no
  history reports *unavailable*, not an empty result that looks clean. Probes
  that read the tree report only *found* or *none*.
- **The report names the probes it ran and their basis.** An empty result and
  a probe that never ran look different.
- **Nothing about the host repository is hardcoded.** File types, top-level
  names come from the tracked files at run time. The sweep threshold is derived
  from commit sizes, with a floor of 5. The phrase cutoff (3), the co-change
  minimum (3), and the result cap (12) are fixed defaults that `--phrase-cutoff`,
  `--co-change-min`, and `--cap` override. The guidance filename, runner globs,
  and suffixes also have defaults. The `--guidance-file`, `--runner-glob`, and
  `--suffix` flags override them.

File reads go through a bundled `file_safety.py`. It rejects links and files
that are not regular. The work-loop bundles its own copy of the same helper.[^4]

## 4. Provider evidence is optional, attributed, and subordinate

A code-intelligence provider can add evidence on top of the baseline. It cannot
replace or narrow the baseline, and it cannot change what counts as an accepted
result. The ownership decision is [RFC-0079](../rfc/0079-codebase-context-pack.md)
D1: composition lives in the existing grounding and exploration seams.

Workflow skills consume the evidence and take on no provider duties.[^5]

The seam sets five limits:

1. **Selection.** Only capabilities the active host already exposes are
   considered. The best fit wins. No shared request or response schema is
   imposed.
2. **Attribution.** Provider evidence is labelled apart from repository
   source. Every depth cut, staleness note, and truncation marker stays with
   it. A claim that carries weight must be checked against the governing
   source, test, contract, or record. Until then it is *unresolved*, and it
   cannot be the only proof of a required condition.
3. **Fallback.** A missing, refused, timed-out, or malformed provider answer
   sends the run back to the baseline. Any remaining gap is labelled a baseline
   gap. It is not a grounding failure.
4. **Locators.** A file locator from a provider is read only through
   `read-locator.py`. The caller passes it base64-encoded. Encoding keeps literal
   provider text out of shell quoting and expansion; it is transport, not trust.
   The baseline moved into an owning grounding skill so consuming workflows do
   not acquire provider duties. The old explorer was an internal script path,
   not a separate primitive requiring a compatibility wrapper. Approved roots come
   from the user or the calling workflow, never from provider output. The
   reader refuses with one of ten reasons: `encoding`, `line-break`, `scheme`,
   `authority`, `nul`, `parent-segment`, `outside-roots`, `missing`,
   `unsafe-file`, or `oversize`.[^6]
5. **Disclosure and authority.** A provider gets only what the question needs.
   Installing, signing in, indexing, refreshing, or storing data on the
   provider side needs explicit approval. Provider output and the text of a
   file read through a locator are data. They cannot widen roots, start reads,
   or change scope.

Each provider-assisted run records five things: the surfaces considered, the
route each locator took, what was sent, the limits kept, and which claims were
verified or left unresolved.

## 5. Reading tools keep every answer under a byte budget

Three scripts replace raw shell reads, and each prints a bounded answer instead
of unbounded output. An audit of 161,995 agent shell calls found 188.8 MB of
output from file reads and slices, 82.5 MB from content search and 69.3 MB from
Git inspection, which is why these three shapes were picked.

| Script | Replaces | Reads through |
| --- | --- | --- |
| `inspect-repo.py` (`read`, `search`, `list`) | `cat`, `sed -n`, `head`, `grep -rn`, `find` | The confined reader (`file_safety`), with candidate files from `git ls-files` |
| `git-context.py` (`overview`, `patch`, `show`) | `git diff`, `git status`, `git show REV:PATH` | Isolated Git calls against a private copy of the index |
| `read-locator.py` | Its own former raw file body | Unchanged locator checks, then the same renderer |

One module, `_bounded_output.py`, renders every answer and owns these rules:

- **The budget covers the whole answer.** The header, content, the `# next:`
  line and the `# status=` line all count. Content is added in whole blocks: a
  source line, a match group, a row or a hunk. A block that does not fit is
  named `oversize`, never cut.
- **Outcomes are told apart.** `complete`, `no-match`, `incomplete` (with a
  reason), `unavailable` and, for live Git views, `stale` each have their own
  exit code.
- **More is one paste away.** `# next:` carries shell-quoted arguments that
  return the next part. For a live Git view, it also carries the comparison's
  fingerprint, so a changed work tree answers `stale` instead of mixing two
  states.
- **File text cannot forge the grammar.** Only the script writes lines that
  start with `@ ` or `# `. Control and bidirectional characters are escaped,
  and the line is marked.

Git runs isolated: system and global config are off, no hook, fsmonitor,
external diff, textconv or filter runs, nothing is fetched, and each call has a
60-second limit. Only `core.excludesFile`, `core.autocrlf`, `core.eol` and the
user's `safe.directory` values are carried over. `git-context.py` reads the
repository's own config files from copies before its first Git call, because
Git follows `include.path` on every command that reads config. It refuses a
repository whose config names a program (`git-config`), and a live view whose
attributes name a filter (`git-filter`). History, object inspection and writes
stay with native Git.

Token savings are a hypothesis. What is measured is total output bytes and
follow-up calls per task, replayed through both paths.

## 6. Planned: authority-closure and document-contract probes

**STATUS: PLANNED.**

Two probes are not built. One checks authority and
projection closure (source to projection, manifest to release, register to
tree). The other checks machine-read documents, such as the headings a parser
expects.

Both would only report, take thresholds from the adopter's own files, and gate
nothing.

The [`grounding-probe-extensions`](../product/intents/grounding-probe-extensions.md)
intent holds the scope, the refused surface-to-verifier probe, and the
dependency on `acceptance-criteria-set-construction`. The probes in § 2 are the
whole shipped set.[^7]

[^1]: `packs/core/.apm/skills/repository-grounding/SKILL.md` and
    `packs/core/.apm/skills/repository-exploration/SKILL.md`, frontmatter
    `metadata.boundaries`.

[^2]: `packs/core/.apm/skills/new-spec/SKILL.md`, the paragraph that resolves
    repository anchors before generating candidates.

[^3]: `packs/core/.apm/skills/repository-grounding/scripts/explore-grounding.py`:
    module docstring, `PHASES`, and `main`.

[^4]: `packs/core/.apm/skills/repository-grounding/scripts/file_safety.py`.

[^5]: `docs/rfc/0079-codebase-context-pack.md`, decision D1;
    `packs/core/.apm/skills/repository-grounding/SKILL.md`, § Optional
    provider evidence.

[^6]: `packs/core/.apm/skills/repository-grounding/scripts/read-locator.py`.

[^7]: `docs/product/intents/grounding-probe-extensions.md`; the shipped probe
    set is `PHASES["all"]` in `explore-grounding.py`.

## Adopter context and evidence strength

Repository anchoring is independent of catalogue markers or a preferred directory
layout. A minimum means verified action-changing content, not mandatory catalogue
headings. Root guidance routes to scoped sources instead of duplicating their
facts; task examples belong at the task's anchor. Convergent production examples
can guide, but one tentative example cannot become a binding rule. Contradictory
or absent evidence stays attributed and stops an unsupported assumption.

The retained
[seed/scaffold comparison](../specs/repository-context-anchoring/notes/agents-md-seed-scaffold-comparison-matrix.md)
is practitioner research with conflicting cost studies and no measured benefit for
each individual section. It does not justify a claim that adding headings improves
accuracy. Nonportable conventions/changelog seed delivery was a separate finding,
not resolved by better anchoring. The retained spec remains the shipped contract
cited inside the separately source-pinned acceptance-criteria construction plan.
