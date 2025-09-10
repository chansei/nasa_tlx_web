import csv
from pathlib import Path
from typing import Dict, List, Tuple

DATA_DIR = Path(__file__).resolve().parent.parent / "result"
DATA_DIR.mkdir(parents=True, exist_ok=True)

def date_str() -> str:
    # YYYYMMDD
    from datetime import datetime
    return datetime.now().strftime("%Y%m%d")

def datetime_str() -> str:
    # YYYYMMDDHHMMSS
    from datetime import datetime
    return datetime.now().strftime("%Y%m%d%H%M%S")

def pair_path(participant: str, ymd: str) -> Path:
    return DATA_DIR / f"{participant}_{ymd}_pair.csv"

def result_path(participant: str, ymd: str) -> Path:
    return DATA_DIR / f"{participant}_{ymd}_result.csv"

def ensure_result_csv(participant: str, ymd: str) -> Path:
    f = result_path(participant, ymd)
    if not f.exists():
        with f.open("w", newline="", encoding="utf-8") as w:
            writer = csv.writer(w)
            writer.writerow(["time", "task_number", "知的・知覚的要求", "身体的要求", "タイムプレッシャー", "作業成績", "努力", "フラストレーション", "overall_score"])
    return f

def write_pair_csv(participant: str, ymd: str, rows: List[Tuple[str, str, int]]) -> Path:
    f = pair_path(participant, ymd)
    with f.open("w", newline="", encoding="utf-8") as w:
        writer = csv.writer(w)
        writer.writerow(["option1", "option2", "selected_index"])
        for r in rows:
            writer.writerow(r)
    return f

def append_result_row(participant: str, ymd: str, task_number: int, ratings: Dict[str, float], overall: float) -> None:
    time = datetime_str()
    f = ensure_result_csv(participant, ymd)
    with f.open("a", newline="", encoding="utf-8") as w:
        writer = csv.writer(w)
        writer.writerow([time, task_number, ratings["知的・知覚的要求"], ratings["身体的要求"], ratings["タイムプレッシャー"],
                         ratings["作業成績"], ratings["努力"], ratings["フラストレーション"], overall])

def load_pair_rows(participant: str, ymd: str) -> List[Tuple[str, str, int]]:
    f = pair_path(participant, ymd)
    if not f.exists():
        return []
    rows: List[Tuple[str, str, int]] = []
    with f.open("r", newline="", encoding="utf-8") as r:
        reader = csv.reader(r)
        header = next(reader, None)
        for option1, option2, selected_index in reader:
            try:
                sel = int(selected_index)
            except:
                sel = 0
            rows.append((option1, option2, sel))
    return rows
