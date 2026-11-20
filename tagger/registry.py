"""The models Auto-Tag can download: pinned to one commit each, every file with its size and
SHA-256 (computed by us for the small files, which Hugging Face lists without one).

A model changes only by changing its entry here, in a normal release. Chosen by comparing
candidates side by side on real posts: WD EVA02-Large v3 for anime, Hydra 3.5 (its balanced
calibration) for furry.
"""
from __future__ import annotations

from dataclasses import dataclass

HF = "https://huggingface.co"
# Only these kinds of files are ever downloaded or read: no code, no pickle.
ALLOWED_SUFFIXES = (".onnx", ".onnx.data", ".npy", ".csv", ".json")


@dataclass(frozen=True)
class ModelFile:
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Model:
    id: str
    kind: str          # "furry" or "anime"
    name: str          # shown to the user
    repo: str
    revision: str      # a full commit id, never a branch
    files: tuple[ModelFile, ...]
    license: str
    credit: str

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)

    def url(self, file: ModelFile) -> str:
        return f"{HF}/{self.repo}/resolve/{self.revision}/{file.name}"


WD_EVA02_LARGE = Model(
    id="wd-eva02-large-v3", kind="anime", name="WD EVA02-Large Tagger v3",
    repo="SmilingWolf/wd-eva02-large-tagger-v3",
    revision="b25b82a03f7282e41aa2f257a52c7583b710bd1c",
    files=(
        ModelFile("model.onnx", 1_260_435_999,
                  "9e768793060c7939b277ccb382783e8670e8a042d29d77aa736be0c8cc898bfc"),
        ModelFile("selected_tags.csv", 308_468,
                  "298633d94d0031d2081c0893f29c82eab7f0df00b08483ba8f29d1e979441217"),
    ),
    license="Apache-2.0", credit="SmilingWolf",
)

HYDRA_35 = Model(
    id="hydra-3.5", kind="furry", name="Hydra 3.5",
    repo="AstralFemboy/hydra-3.5-onnx",
    revision="1fc6da37c148b5bb9a767b258aa5400ea4ad0dd4",
    files=(
        ModelFile("model.onnx", 5_404_822,
                  "00d9298974b586bf40789ce0c9d7b04eabee9955d99480a4a30614ebb3f55c69"),
        ModelFile("model.onnx.data", 2_099_094_464,
                  "8da47318cebfe3e7b9ee139eba9eaee00a56cdd3274464a94805b3866b75a049"),
        ModelFile("pos_embed.npy", 1_179_776,
                  "8568f0a569abe91c086c289150dda9c4e6036c0ff64b40e636c566b3d3ffcaa7"),
        ModelFile("tags.json", 1_178_308,
                  "933138a0264564355020269a65d66c3ae1ee29efddc535e46e9ea46cba313160"),
    ),
    license="Apache-2.0", credit="RedRocket (model), AstralFemboy (ONNX export)",
)

MODELS = {m.kind: m for m in (HYDRA_35, WD_EVA02_LARGE)}
