# LCATS registry cache-scope correction

Apply from the `lcats/` project directory, retaining the archive's directory layout.

## Changed source files

- `src/lcats/gatherers/registry.py`: resolves the default SQLite database and TSV export paths at call time, so changing `LCATS_CACHE_DIR` after import takes effect. Adds `use_cache_dir(cache_dir)`, a context-local override. Explicit `registry=` paths still take precedence.
- `src/lcats/gatherers/main.py`: scopes the entire CLI gathering operation, including mass quantities and the final registry TSV export, to the selected `--cache-dir`.
- `src/lcats/gatherers/gatherlib.py`: scopes direct Gutenberg gatherer calls that supply `cache_dir` to the same registry.
- `src/lcats/gatherers/standard_ebooks/gatherer.py`: scopes direct `gather_collection(..., cache_dir=...)` calls to the same registry.

No changes to `downloaders.py`, extraction algorithms, story normalization, or publication logic.

## Important behavior

When `--cache-dir /some/path` is provided, the registry now resides at:

- `/some/path/registry/lcats_registry.db`
- `/some/path/registry/lcats_registry.tsv`

Without the flag, defaults are resolved using the current `LCATS_CACHE_DIR` environment value or `cache/`. Context scopes restore automatically, including on exceptions. Explicit per-call `registry=...` overrides are honored.

Existing registry files **are not migrated**. If you depend on earlier records in a registry outside the newly selected cache root, copy or migrate them before using that cache directory.

## Tests

New: `tests/gatherers_tests/registry_cache_scope_test.py` (8 tests).

Run from `lcats/`:

```sh
python -m unittest discover -s tests/gatherers_tests -p 'registry_cache_scope_test.py' -v
python -m unittest discover -s tests -p '*_test.py' -v
python -m unittest discover -s tests -p '*_test.py' -v
```

Verification in the author's sandbox: 8/8 new tests passed; 48/48 existing registry tests passed (56 combined). Other gathering suites could not be loaded in this runtime due to unavailable `tiktoken`.
