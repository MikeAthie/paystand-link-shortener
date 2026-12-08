# D1 storage contract tests

From the repository root, run:

```sh
uv run --locked python -m unittest discover -s tests/storage -v
```

Each test applies `migrations/0001_links.sql` to its own temporary SQLite file with foreign keys enabled. The suite reports a skip if the migration is absent. To exercise another migration file, set `PYSTAND_TEST_MIGRATION` to its path. These checks verify SQL behavior. Run the local Worker checks separately to exercise the D1 binding and dev-server restart.

## Destination identity checks for the Worker

Exercise the same URL pairs through create and lookup. For equivalent inputs, check that both return the same link ID and retain the first validated, trimmed spelling for display.

| Input difference | Expected identity |
| --- | --- |
| Surrounding whitespace, scheme and hostname case, a default port, or an empty path | `  HTTPS://Example.org:443  ` and `https://example.org/` reuse a link. `http://example.org:80` and `http://example.org/` also reuse a link. |
| Scheme or nondefault port | HTTP and HTTPS are distinct. `https://example.org:8443/` is distinct from `https://example.org/`. |
| Nonempty path spelling or percent escapes | `/Guide`, `/guide`, `/guide/`, and `/%47uide` are distinct. Compare `/%2f` and `/%2F` as well. |
| Query spelling, order, or repeated parameters | `?a=1&a=2`, `?a=2&a=1`, `?a=1`, and `?a=%31` are distinct. |
| Fragment or explicit empty delimiter | `/#intro`, `/#pricing`, `/#`, `/?`, and `/` are distinct. |
| Parser-specific hostname serialization | Record the chosen behavior for host variants such as internationalized names and trailing dots. Confirm a reconstructed IPv6 key retains its brackets. |
