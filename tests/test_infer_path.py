from pathlib import Path

from yeat_gpt.config import LORA_DIR
from yeat_gpt.train.infer import adapter_path


def test_adapter_path_accepts_string_and_default():
    assert adapter_path() == LORA_DIR
    assert adapter_path("artifacts/yeat-gpt-lora") == Path("artifacts/yeat-gpt-lora")
    assert adapter_path(Path("artifacts/yeat-gpt-lora")).is_absolute() is False
