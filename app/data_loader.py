
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


def load_json(filename):
    file_path = DATA_DIR / filename

    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


def load_restaurants():
    return load_json("restaurants.json")


def load_dishes():
    return load_json("dishes.json")


def load_intents():
    return load_json("intents.json")
