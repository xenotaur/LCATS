# Genre counts

Counts the genres of the stories in a corpus, using a local Project Gutenberg
catalog.

- **Contact:** Kenneth Moorman (`bobothewonderchimp` on GitHub).
- **Status:** working example. Package CI does not test it.

## Run

In the project environment, from `lcats/`:

```bash
python experimental/genre_counts/genre.py CATALOG_SQLITE CORPUS_ROOT
```

- **Inputs:** a catalog that already exists (see `lcats catalog setup`) and a
  corpus folder. Both are only read.
- **Outputs:** genre counts, printed as JSON.
- **Cost and network:** none.

## Test

From this folder:

```bash
python -m unittest genre_test
```
