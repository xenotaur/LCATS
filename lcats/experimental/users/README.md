# Personal experimental work

Each person has a folder here for prototypes that only they are expected to run
or maintain.

| Folder | Person | GitHub |
|---|---|---|
| [`centaur/`](centaur/README.md) | Anthony Francis | `xenotaur` |
| [`KMo/`](KMo/README.md) | Kenneth Moorman | `bobothewonderchimp` |

## Using your folder

- Give each project its own folder: `users/<name>/<project>/`.
- Add a `README.md` to each project. The [parent README](../README.md#readmes)
  lists what it covers.
- Ask the owner before changing their work.
- When someone else starts to rely on a project, move it to
  `lcats/experimental/<project>/`.
- Delete work you no longer need. Git history keeps it.

## Limits

- **This repository is public, so these folders are not private.** Never commit
  secrets, and do not print API keys. See the
  [secrets guide](../../docs/how-to/secrets-hygiene.md).
- Package code and tests should not depend on anything here.
- Nothing here is installed with the package.

To add a person, create `users/<name>/README.md` and add a row to the table.
