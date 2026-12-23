# Recursive Learned Vault (`library/learned/`)

Stores newly distilled curves, camera rigs, typography recipes, transitions, styles, and 3D templates
harvested via `motion learn`. Entries pass through a quality gate (`candidate/` -> `learned/` -> `promoted`),
are deduplicated by SHA-256 `content_hash`, track `confidence` and `usage_count`, and never overwrite core `library/` files.
