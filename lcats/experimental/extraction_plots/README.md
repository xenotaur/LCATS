# Extraction plots

Draws scatter plots of story length against the number of events and scenes
found, colored by model.

- **Contact:** Kenneth Moorman (`bobothewonderchimp` on GitHub).
- **Status:** exploratory. Despite its name, `testGraph.py` is not a test.

## Run

In the project environment, from the folder that holds your `stories.csv`:

```bash
python <path to lcats>/experimental/extraction_plots/testGraph.py
```

- **Inputs:** a `stories.csv` in the current folder, with the columns `tokens`,
  `paragraphs`, `events`, `scenes`, `nones` and `model`. The file is not in this
  repository, and no script here writes it.
- **Outputs:** plots on screen. Nothing is saved.
- **Cost and network:** none.
