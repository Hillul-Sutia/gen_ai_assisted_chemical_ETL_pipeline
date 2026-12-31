# Model-assisted database ID selection

`resolver.py` prepares candidate samples and validates model JSON. `model_client.py`
calls the configured service. `prompts.py` contains instructions and an output
schema. Model weights and inference runtimes remain outside the chemistry env.
No additional Python dependency or model training is required.

Both SDF and tabular callers pass database-directory and filename context into
the shared `identify_chemical_columns` function. It calls the resolver when
multiple unique, non-null candidates exist. Single candidates bypass the model.
Calls are synchronous at detection time, not per compound. Cross-file caching
is not implemented; each detection is evaluated independently.

## Configuration

Selection is disabled by default. For conda usage in PowerShell, set these in
the terminal that launches the pipeline (use `export NAME=value` in Linux):

```powershell
$env:MODEL_BACKEND = "ollama"
$env:MODEL_NAME = "<your-installed-instruction-model-tag>"
$env:MODEL_API_BASE = "http://localhost:11434"
$env:MODEL_TIMEOUT = "120"
```

For Docker Compose, set the same names in the project `.env` file; they are
forwarded into the pipeline container. If Ollama runs directly on your Windows
host, use `http://host.docker.internal:11434`, and configure Ollama to accept
connections from Docker as appropriate. `localhost` inside a container refers
to that container. If a model service is separately added to the same Compose
network under the name `ollama`, use `http://ollama:11434`. This change does not
create that service or download a model. Rebuild the pipeline image after code
changes.

For an OpenAI-compatible Chat Completions service:

```dotenv
MODEL_BACKEND=openai
MODEL_NAME=<your-served-chat-model>
MODEL_API_BASE=https://your-model-server.example/v1
MODEL_API_KEY=<credential-if-required>
MODEL_TIMEOUT=120
```

For OpenAI itself, the base URL is `https://api.openai.com/v1`. Native APIs that
do not implement this chat contract need a separate adapter. Ollama defaults to
`http://localhost:11434`. `MODEL_NAME` is required when enabled. The client appends
`/api/chat` or `/chat/completions` to the base URL. Timeout must be positive and
no greater than 600 seconds. Credentials are optional for local servers.

Enabling a model sends the database name, filename, candidate names, and up to
five values per candidate (200 characters per value) to that endpoint. No SMILES
or other chemical columns are deliberately included as candidates. Keep real
keys out of committed configuration. No automatic provider fallback occurs.

## Results and unresolved cases

```python
from mpds_cl_and_pipeline.id_resolver import resolve_database_id

result = resolve_database_id(
    {"row": [1, 2], "SOURCE_ID": ["DB001", "DB002"]},
    source_database="ExampleDB",
    source_file="compounds.csv",
)
```

The result contains `status`, `selected_column`, and `reason`. Status is
`selected`, `ambiguous`, `disabled`, or `unavailable`. Only supplied candidate
names can be selected. JSON null means abstention; malformed output and service
errors return unavailable. Error messages exclude raw endpoint responses.

Gemini's Google-hosted OpenAI-compatible endpoint receives a schema-constrained
output request. Other compatible endpoints retain prompt-only JSON for broad
compatibility. One complete Markdown JSON code block is accepted, with the same
column and schema validation; prose containing embedded JSON is rejected.
Diagnostics distinguish non-JSON API envelopes, invalid answer JSON, empty text,
and truncated responses. These checks do not prove selection accuracy.

The pipeline's original result dictionary is unchanged. After an unresolved AI
result it retains its previous behavior: identical candidate values select the
first column in file order; different candidate values leave `ID` empty. This
does not introduce a manual-review queue or change downstream missing-ID behavior.
Failures emit warnings; other status messages use Python logging at INFO level.
The model's brief reason is available to direct resolver callers.

Evaluate selections on manually reviewed database examples before relying on
them. Tests simulate responses and do not establish a model's accuracy:

```powershell
python -m unittest discover -s tests -v
```
