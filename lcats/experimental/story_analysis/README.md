# Story analysis

Compares scene and sequel extractions from two models (`gpt-4o` and
`gpt-3.5-turbo`) across the corpus, then explores splitting long stories into
chunks. `analyze.py` is a script version of
[notebook 07](../../notebooks/07_project_reboot.ipynb).

- **Contact:** Kenneth Moorman (`bobothewonderchimp` on GitHub).
- **Status:** exploratory. It stops on purpose at an undefined `foo()` call, with
  a `NameError`. The code after that is kept for later use.

## Run

In the project environment, from any folder in the checkout. From `lcats/`:

```bash
python experimental/story_analysis/analyze.py
```

- **Inputs:** stories in `corpora/`, an OpenAI key in
  `.secrets/openai_api_keys.env`, and saved extractions in
  `lcats/output/scene_extraction/<model>/`. It fails early if the first story
  has no saved `gpt-4o` extraction.
- **Outputs:** printed statistics. It creates the `lcats/output/` folders if they
  are missing.
- **Cost and network:** no paid calls before the `foo()` stop, although a key must
  be set. The code after it makes paid OpenAI calls. `tiktoken` downloads its
  public tokenizer files the first time it runs.

It shares several functions with
[`scene_extraction/scenes.py`](../scene_extraction/README.md), which can create the
extractions it reads.
