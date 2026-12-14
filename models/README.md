# Models

The five models and their digests are fixed in Amendment 3 of [`PREREGISTRATION.md`](../PREREGISTRATION.md). They are run with Ollama 0.40.22. The GGUF files come from Hugging Face:

```sh
ollama pull hf.co/bartowski/Meta-Llama-3.1-8B-Instruct-GGUF:Q4_K_M
ollama pull hf.co/unsloth/gemma-3-4b-it-GGUF:Q4_K_M
ollama pull hf.co/unsloth/gemma-3-12b-it-GGUF:Q4_K_M
ollama pull hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M
ollama pull hf.co/bartowski/allenai_Olmo-3-7B-Instruct-GGUF:Q4_K_M
```

## OLMo 3

The chat template embedded in OLMo 3's GGUF does not load in Ollama 0.40.22. Its tool-calling branch applies `tojson` to `tools` when `tools` is undefined, and llama-server stops with an error. [`olmo-3-7b-instruct.jinja`](olmo-3-7b-instruct.jinja) is the same template with `tools is none` replaced by `not tools`. With no tools, the two render the same prompt. To build the patched model:

```sh
pip install gguf==0.19.0
gguf-new-metadata --chat-template-file models/olmo-3-7b-instruct.jinja \
  ~/.ollama/models/blobs/sha256-f20a42d5d72d467c11aebd2de940389c4ad9511febf14957dbcfd3789bedf3bf \
  models/olmo-3-7b-instruct-patched.gguf
ollama create olmo-3-7b-instruct-patched -f models/olmo-3-7b-instruct.Modelfile
```

The patched file's SHA-256 is `38ae597730a4a97b6dd3c8973df14b68ba3015618fb7a354270acf794588fbe1`. Once the model is created, the `.gguf` file can be deleted.
