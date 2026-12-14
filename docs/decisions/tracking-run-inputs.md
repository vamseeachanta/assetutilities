# Tracking run inputs

Run in one working tree and track only curated inputs. Keep generated files local. If output volume requires a separate scratch directory, copy only selected inputs back and review the diff.

## Boilerplate: folder-level `.gitignore`

Place a `.gitignore` **inside the folder** it governs (not only at repo root).
This keeps the convention local, explicit, and self-documenting — anyone opening
the folder sees the rule and its reason.

```gitignore
# Example run folder
#
# Convention: this folder is BOTH the run location and the tracked location.
# We TRACK curated source/config and IGNORE generated run outputs. The rules
# are explicit here (no implicit "." or "_" prefixes signal tracking state).
#
# Reason: a single tree = single source of truth, zero drift, native git only.

# 1) Ignore everything in this folder by default...
*

# 2) ...but always keep this .gitignore itself...
!.gitignore

# 3) ...and re-include the curated source we DO want tracked.
#    Add directories with a trailing slash, then their contents.
!*.yml
!*.yaml
!*.csv
!*.md
!inputs/
!inputs/**
!decks/
!decks/**

# 4) Belt-and-braces: never track heavy/derived run outputs even if a
#    broad allow-list above would otherwise catch them.
*.h5
*.sim
*.dat
*.log
*.tmp
results/
runs/
__pycache__/
```

Two usable shapes (pick per folder, document the choice in a header comment):

- **Allow-list (shown above):** ignore `*`, then re-include the few tracked
  globs/dirs. Best when a folder is mostly outputs with a small curated source set.
- **Deny-list (inverse):** track everything, then ignore the known-heavy
  extensions/dirs (`*.h5`, `*.sim`, `results/`, `runs/`). Best when a folder is
  mostly source with a few large outputs.

Notes for the allow-list shape:
- To re-include files **inside** an ignored directory you must un-ignore the
  directory first (`!inputs/`) and then its contents (`!inputs/**`); git will not
  descend into an ignored directory otherwise.
