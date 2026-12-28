# Unreleased changelog entries

One file per change, so that two pull requests never write into the same lines. A release puts the files together into
`CHANGELOG.md` or `CHANGELOG_APP.md` and deletes them.

- `backend/` for the library, the command line, REST and MCP (`CHANGELOG.md`)
- `app/` for the web app (`CHANGELOG_APP.md`)

The name is `<issue>.<category>.md`, with the category `added`, `changed`, `deprecated`, `removed`, `fixed` or
`security`: `5243.changed.md`. A second entry of the same issue and category, also one of another pull request, adds a few
words: `5243.changed.release-command.md` (lower case, digits and `-`).

The content is the entry as it will stand in the changelog: it starts with `- `, continuation lines are indented by two
spaces, it is wrapped at 100 columns and ends with `(GH-####)`, which includes the number in the name. A file may hold
several such entries. What to record is under "Changelog" in `AGENTS.md`.

```markdown
- `values` answers an empty folder on the server with one line instead of a traceback
  (GH-4920)
```

`uv run poe changelog check` checks the files, `uv run poe changelog preview backend` (or `app`) prints the next release
section.
