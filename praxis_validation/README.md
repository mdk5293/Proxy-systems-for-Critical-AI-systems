# Praxis feasibility pilot — step 1
Run from the existing research repository root on praxis-similarity-validation.

    git status
    gh auth status
    python --version
    python praxis_validation/contracts.py
    python praxis_validation/acquire.py

No pip packages required for this step. The GitHub CLI must be installed and authenticated. Acquisition captures repository metadata, default-branch commit and tree inventory, not source execution. Six initial leads were found through GitHub searches and curated collections; they are not eligible or labeled yet. Broad collections may be excluded; a different designated function may be chosen only before scoring and with a documented reason. Inspect licensing, fork/lineage, history and specific source paths before inclusion. Add more independently discovered leads to candidates.csv. Do not use MetaMatch rankings to select the corpus.

Return work/inventory.json and the six python_paths.txt files for review. Keep full metadata snapshots locally. No tokens or credentials should be included in returned files. work/ is ignored to avoid inadvertently committing raw material. Run acquisition once per snapshot; archive the output before rerunning.

The contracts are proposed pilot settings: ascending integer sorting preserving multiplicities; membership in a sorted integer list with Boolean output; GCD of positive integer pairs. Fixed and seeded generated cases are produced before labels. These are oracle-generated expected outputs, not observed results. Candidate adapters and sandboxed execution will follow source review. Do not execute candidate modules on the host, and do not treat failures as negative labels. Use a disposable no-network, no-credentials environment with resource and time limits for candidate execution.

The existing MetaMatch live retrieval is unchanged. A controlled-corpus scorer, direct token/AST comparators and ML demonstration will follow verified labels. No statistical claims from this pilot.
