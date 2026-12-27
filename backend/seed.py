import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import ROOT
from backend.database import Base, engine
from backend.models import Dish, Restaurant


DATA_DIR = ROOT / "data" / "extracted" / "twiggy_genie_v1"


def _read(name: str) -> list[dict]:
    path = DATA_DIR / name
    if not path.is_file():
        raise FileNotFoundError(f"Required competition dataset file is missing: {path}")
    with path.open(encoding="utf-8") as file:
        rows = json.load(file)
    if not isinstance(rows, list):
        raise ValueError(f"{path.name} must contain a JSON array")
    return rows


def initialize_database() -> None:
    Base.metadata.create_all(bind=engine)
    with Session(engine) as db:
        existing = db.scalar(select(func.count()).select_from(Restaurant))
        if existing:
            return
        restaurants = _read("restaurants.json")
        dishes = _read("dishes.json")
        if len(restaurants) != 120 or len(dishes) != 3000:
            raise ValueError(f"Dataset count mismatch: expected 120 restaurants and 3000 dishes, found {len(restaurants)} and {len(dishes)}")
        db.add_all(Restaurant(**row) for row in restaurants)
        db.flush()
        db.add_all(Dish(**{**row, "allergens": json.dumps(row["allergens"])}) for row in dishes)
        db.commit()
