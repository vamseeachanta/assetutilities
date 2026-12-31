### Docs: broken links and stale paths fixed (doc_audit)

- Five live docs fixed: four links in three docs now point at files that exist and two dead links are removed; the two gallery links stay (the docs build creates their pages). Three stale path mentions removed from two docs; the duplicate processor page merged into `docs/sub_hardware/compute_specs.md`; the workspace-hub orchestration page retired. `tests/hygiene/test_docs_links_current.py` keeps them working (#413).
