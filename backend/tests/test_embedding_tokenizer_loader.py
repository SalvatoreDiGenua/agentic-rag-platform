import json
from pathlib import Path
from types import SimpleNamespace

from fastembed import TextEmbedding
from tokenizers import Tokenizer, models

from app.services.embedding import load_embedding_tokenizer


def test_tokenizer_loading_uses_runtime_configuration_without_inference(
    tmp_path, monkeypatch
):
    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0, "[PAD]": 1}, unk_token="[UNK]"))
    tokenizer.save(str(tmp_path / "tokenizer.json"))
    (tmp_path / "tokenizer_config.json").write_text(
        json.dumps({"model_max_length": 17, "pad_token": "[PAD]"})
    )
    (tmp_path / "special_tokens_map.json").write_text("{}")

    def tokenizer_files(repo, cache_dir, extra_patterns, **kwargs):
        assert repo
        assert extra_patterns == []
        return str(tmp_path)

    monkeypatch.setattr(
        TextEmbedding, "download_files_from_huggingface", tokenizer_files
    )

    def no_inference(*args, **kwargs):
        raise AssertionError("token counting constructed an inference model")

    monkeypatch.setattr(TextEmbedding, "__init__", no_inference)
    monkeypatch.setattr(TextEmbedding, "download_model", no_inference)
    load_embedding_tokenizer.cache_clear()
    try:
        result = load_embedding_tokenizer(
            "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
        )
        assert result.truncation["max_length"] == 17
    finally:
        load_embedding_tokenizer.cache_clear()


def test_cold_cache_downloads_only_tokenizer_artifacts(tmp_path, monkeypatch):
    from huggingface_hub.errors import LocalEntryNotFoundError

    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0, "[PAD]": 1}, unk_token="[UNK]"))
    tokenizer.save(str(tmp_path / "tokenizer.json"))
    (tmp_path / "tokenizer_config.json").write_text(
        json.dumps({"model_max_length": 192, "pad_token": "[PAD]"})
    )
    requests = []
    monkeypatch.setattr(
        "app.services.embedding.define_cache_dir", lambda: tmp_path / "cache"
    )

    def snapshot_download(**kwargs):
        assert Path(kwargs["cache_dir"]).is_relative_to(tmp_path)
        requests.append(kwargs)
        if kwargs.get("local_files_only"):
            raise LocalEntryNotFoundError("not cached")
        return str(tmp_path)

    monkeypatch.setattr(
        "fastembed.common.model_management.snapshot_download", snapshot_download
    )
    monkeypatch.setattr(
        "fastembed.common.model_management.model_info",
        lambda *_: SimpleNamespace(sha="test"),
    )
    monkeypatch.setattr(
        "fastembed.common.model_management.list_repo_tree", lambda *args, **kwargs: []
    )
    load_embedding_tokenizer.cache_clear()
    try:
        result = load_embedding_tokenizer(
            "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
        )
        assert result.truncation["max_length"] == 192
        assert len(requests) == 2
        for request in requests:
            assert set(request["allow_patterns"]) == {
                "config.json",
                "tokenizer.json",
                "tokenizer_config.json",
                "special_tokens_map.json",
                "preprocessor_config.json",
            }
    finally:
        load_embedding_tokenizer.cache_clear()
