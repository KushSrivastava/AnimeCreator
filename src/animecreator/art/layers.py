"""The layers of a shot, as the art stage leaves them: `layers.json` and one PNG for each layer."""
from pathlib import Path

from pydantic import ValidationError

from animecreator import files
from animecreator.errors import AppError
from animecreator.schema import ShotArt


def load(folder: Path) -> ShotArt:
    try:
        art = ShotArt(**files.read_json(folder / "layers.json"))
    except FileNotFoundError:
        raise AppError("art_missing", f"{folder.name} has no layers.json.", "Run the art step for this shot.") from None
    except ValidationError as error:
        first = error.errors()[0]
        raise AppError("art_broken", f"{folder.name}/layers.json: {'.'.join(map(str, first['loc']))}: {first['msg']}.",
                       "Run the art step for this shot again.") from error
    for layer in art.layers:
        layer.png = folder / layer.png
        if not layer.png.exists():
            raise AppError("art_missing", f"The picture {layer.png.name} of layer {layer.id} is missing in {folder.name}.",
                           "Run the art step for this shot again.")
    return art
