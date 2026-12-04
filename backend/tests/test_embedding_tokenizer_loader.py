# Il tokenizer locale ha precedenza. Se manca, il download resta vincolato al file e
# alla revisione previsti per il conteggio dei token.

from huggingface_hub.errors import LocalEntryNotFoundError
from tokenizers import Tokenizer, models, pre_tokenizers

from app.services.embedding import load_embedding_tokenizer

REPO = "Xenova/paraphrase-multilingual-mpnet-base-v2"
REVISION = "e5d116277351513fd260955ece953ecddde7046e"


def _tokenizer_file(tmp_path):
    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0, "ciao": 1}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    path = tmp_path / "tokenizer.json"
    tokenizer.save(str(path))
    return path


def test_tokenizer_uses_local_file_without_contacting_hugging_face(
    tmp_path, monkeypatch
):
    def unexpected_download(*args, **kwargs):
        raise AssertionError("A local tokenizer file should not trigger a download")

    monkeypatch.setattr("huggingface_hub.hf_hub_download", unexpected_download)
    result = load_embedding_tokenizer(str(_tokenizer_file(tmp_path)))

    assert result.encode("ciao mondo").ids == [1, 0]


def test_tokenizer_downloads_only_the_pinned_tokenizer_json(tmp_path, monkeypatch):
    path = _tokenizer_file(tmp_path)
    requests = []

    def download(**kwargs):
        requests.append(kwargs)
        if kwargs.get("local_files_only"):
            raise LocalEntryNotFoundError("not cached")
        return str(path)

    monkeypatch.setattr("huggingface_hub.hf_hub_download", download)
    load_embedding_tokenizer.cache_clear()
    try:
        result = load_embedding_tokenizer()
    finally:
        load_embedding_tokenizer.cache_clear()

    assert result.encode("ciao mondo").ids == [1, 0]
    request = {
        "repo_id": REPO,
        "filename": "tokenizer.json",
        "revision": REVISION,
        "token": False,
    }
    assert requests == [{**request, "local_files_only": True}, request]
