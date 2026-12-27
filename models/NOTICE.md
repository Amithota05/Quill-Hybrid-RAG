# Bundled retrieval models

The archive contains unmodified quantized ONNX weights and their matching tokenizer files from these Apache-2.0 repositories. The license is included in this directory. The root build checks SHA-256 fingerprints in `models/SHA256SUMS`.

| Folder | Upstream | Files |
|---|---|---|
| embed | [sentence-transformers/all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) | tokenizer.json and onnx/model_quint8_avx2.onnx |
| rank | [cross-encoder/ms-marco-MiniLM-L-6-v2](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2) | tokenizer.json and onnx/model_quint8_avx2.onnx |

The optional Qwen generator is pulled separately by Ollama. It has its own model terms. No Qwen weights are redistributed here.
