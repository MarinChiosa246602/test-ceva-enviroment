# Research notebooks

Two notebooks from the first weeks of the project, kept as history:

- `CEVA_SSA_EDA.ipynb`: our first look at all the data CEVA sent.
- `llm_CEVA_all_cells.ipynb`: our first tests with a local model, from the closure code to the first
  message to the warehouse colleague.

Clear all outputs before you commit (VS Code: "Clear All Outputs", then save), because outputs can
show client ticket text. The client-data check in CI fails on a notebook with outputs.

Data files stay in `data/`, which git ignores. The data paths at the top of each notebook point at
the folder on the laptop where the notebook was made. Change them before you run a cell.

To open them: `uv sync --group notebook`, then `uv run jupyter lab research/notebooks`.
Jupyter starts in this folder. That is why cell 11 of the model notebook adds `research/` to the
import path: it is the one bridge of `research/`, so the notebook finds `ceva_glossary.py`.

The last two cells of the EDA notebook read the guideline PDF and Word files. They need PyMuPDF and
python-docx, which are not in `uv.lock`.
