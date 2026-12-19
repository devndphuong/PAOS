"""Entrypoint tiến trình con của plugin Document (`plugin.yaml::runtime.entry`).
Kernel spawn file này (cwd = thư mục plugin) rồi nói JSON-RPC 2.0 qua stdio."""

from __future__ import annotations

from document_adapter import DocumentLocalAdapter

from sdk.plugin_runtime import serve_stdio

if __name__ == "__main__":
    serve_stdio(DocumentLocalAdapter())
