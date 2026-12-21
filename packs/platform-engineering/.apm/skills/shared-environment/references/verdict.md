# Verdict format

```
Item: <name>   Head: <full sha or seq range>
Verdict: CLEAN | FINDINGS | CANNOT-REVIEW
Checks: <numbered, each labelled [me] [obs] or [owner], with the seal or file hash>
Findings: <severity, what, where, proof>
Not verified: <what this verdict does not cover>
Open: <unsealed entries, missing observer seal, deadlines>
```

CLEAN needs every check `[me]` or `[obs]`. Re-check a seal that was rebuilt or replaced. Cite exact hashes. State a limit when a read shows what a role *allows*, not what it *did*.
