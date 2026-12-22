# Scene extraction

Asks OpenAI models to split stories into scenes and sequels, and saves each
result as JSON.

- **Contact:** Kenneth Moorman (`bobothewonderchimp` on GitHub).
- **Status:** exploratory. Most of the batch code is commented out; its functions
  are meant to be called from an interactive session.

## Run

**Every run makes a paid OpenAI call:** the script starts by asking `gpt-4o` for
a one-sentence story. In the project environment, from `lcats/`:

```bash
python -i experimental/scene_extraction/scenes.py
```

Then, for example, `testOne(0)` extracts the first story with `gpt-4o`, and
`testTwo(0)` uses `gpt-3.5-turbo`. Despite their names, these are not tests.

- **Inputs:** stories in `corpora/` and an OpenAI key in
  `.secrets/openai_api_keys.env`.
- **Outputs:** `lcats/output/scene_extraction/<model>/`, which git ignores.
- **Cost and network:** one paid call at startup, and one for each story you
  extract. `tiktoken` downloads its public tokenizer files the first time it runs.
