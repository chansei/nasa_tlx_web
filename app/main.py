from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import RedirectResponse, FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from uuid import uuid4
from pathlib import Path
import random
from typing import Dict, List, Tuple, Optional

from .tlx import SCALES, DESCRIPTIONS_COMPARE, DESCRIPTIONS_SCALE, all_pairs, weights_from_comparisons, overall_tlx_score
from .storage import (
    DATA_DIR, date_str, pair_path, result_path, ensure_result_csv,
    write_pair_csv, append_result_row, load_pair_rows
)

app = FastAPI(title="NASA-TLX Web")

BASE_DIR = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# セッション管理
class Session:
    def __init__(self, participant: str, task_total: int, ymd: str):
        self.participant = participant
        self.ymd = ymd
        self.task_total = task_total
        self.current_task = 1
        # 一対比較は初回のみ
        self.pairs: List[Tuple[str, str]] = []
        self.compare_idx = 0
        self.comparisons: List[Tuple[str, str, int]] = []
        self.weights: Dict[str, int] = {}

SESSIONS: Dict[str, Session] = {}

@app.get("/", response_class=HTMLResponse)
async def start(request: Request):
    return templates.TemplateResponse("start.html", {"request": request})

@app.get("/check")
async def check_participant(name: str):
    ymd = date_str()
    loaded = load_pair_rows(name, ymd)
    return {"exists": bool(loaded)}

@app.post("/start")
async def start_post(request: Request, participant: str = Form(...), task_total: int = Form(...)):
    if not participant.strip():
        raise HTTPException(status_code=400, detail="被験者名を入力してください")
    if task_total <= 0:
        raise HTTPException(status_code=400, detail="タスク数は1以上にしてください")

    ymd = date_str()
    # CSVを準備
    ensure_result_csv(participant, ymd)

    sid = str(uuid4())
    sess = Session(participant, task_total, ymd)

    # 既にcsvがあるか確認
    loaded = load_pair_rows(participant, ymd)
    if loaded:
        sess.comparisons = loaded
        sess.weights = weights_from_comparisons(loaded)
        SESSIONS[sid] = sess
        return RedirectResponse(url=f"/{sid}/sliders", status_code=303)

    # なければ一対比較を実施
    sess.pairs = all_pairs(SCALES)
    random.shuffle(sess.pairs)
    SESSIONS[sid] = sess
    return RedirectResponse(url=f"/{sid}/compare", status_code=303)

@app.get("/{sid}/compare", response_class=HTMLResponse)
async def compare_get(request: Request, sid: str):
    sess = SESSIONS.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="セッションが見つかりません")
    # すでにweightsがあればスキップ
    if sess.weights:
        return RedirectResponse(url=f"/{sid}/sliders", status_code=303)
    if sess.compare_idx >= len(sess.pairs):
        return RedirectResponse(url=f"/{sid}/sliders", status_code=303)
    p = sess.pairs[sess.compare_idx]
    progress = int((sess.compare_idx+1)/len(sess.pairs)*100) if sess.pairs else 100
    return templates.TemplateResponse("compare.html", {
        "request": request,
        "sid": sid,
        "pair": p,
        "progress": progress,
        "descriptions": dict(zip(SCALES, DESCRIPTIONS_COMPARE)),
        "task_label": f"{sess.current_task}/{sess.task_total}"
    })

@app.post("/{sid}/compare")
async def compare_post(sid: str, choice: int = Form(...)):
    sess = SESSIONS.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="セッションが見つかりません")
    if sess.weights:
        return RedirectResponse(url=f"/{sid}/sliders", status_code=303)
    if choice not in (1, 2):
        raise HTTPException(status_code=400, detail="選択が不正です")
    s1, s2 = sess.pairs[sess.compare_idx]
    sess.comparisons.append((s1, s2, choice))
    sess.compare_idx += 1
    if sess.compare_idx >= len(sess.pairs):
        # CSVへ保存
        write_pair_csv(sess.participant, sess.ymd, sess.comparisons)
        sess.weights = weights_from_comparisons(sess.comparisons)
        return RedirectResponse(url=f"/{sid}/sliders", status_code=303)
    return RedirectResponse(url=f"/{sid}/compare", status_code=303)

@app.get("/{sid}/sliders", response_class=HTMLResponse)
async def sliders_get(request: Request, sid: str):
    sess = SESSIONS.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="セッションが見つかりません")
    # weightsが未確定なら比較へ
    if not sess.weights:
        return RedirectResponse(url=f"/{sid}/compare", status_code=303)
    return templates.TemplateResponse("sliders.html", {
        "request": request,
        "sid": sid,
        "scales": SCALES,
        "descriptions": DESCRIPTIONS_SCALE,
        "task_label": f"{sess.current_task}/{sess.task_total}"
    })

@app.post("/{sid}/sliders")
async def sliders_post(
    sid: str,
    seishin: Optional[int] = Form(None),
    shintai: Optional[int] = Form(None),
    jikan: Optional[int] = Form(None),
    tassei: Optional[int] = Form(None),
    doryoku: Optional[int] = Form(None),
    fuman: Optional[int] = Form(None),
):
    sess = SESSIONS.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="セッションが見つかりません")
    if not sess.weights:
        raise HTTPException(status_code=400, detail="一対比較の結果が見つかりません")

    # 未選択チェック
    # jsで弾いているので通常は通らないはず
    raw = {
        "知的・知覚的要求": seishin,
        "身体的要求": shintai,
        "タイムプレッシャー": jikan,
        "作業成績": tassei,
        "努力": doryoku,
        "フラストレーション": fuman,
    }
    missing = [k for k, v in raw.items() if v is None]
    if missing:
        raise HTTPException(
            status_code=400,
            detail={"message": "未選択の項目があります", "missing": missing}
        )

    # 値域チェック（0〜100）
    out_of_range = [k for k, v in raw.items() if not (0 <= int(v) <= 100)]
    if out_of_range:
        raise HTTPException(
            status_code=400,
            detail={"message": "値が不正です", "invalid": out_of_range}
        )

    ratings = {k: int(v) for k, v in raw.items()}

    overall = overall_tlx_score(sess.weights, ratings)
    append_result_row(sess.participant, sess.ymd, sess.current_task, ratings, overall)

    return RedirectResponse(url=f"/{sid}/result", status_code=303)

# 完了画面
# 形式上結果の表示は可能
@app.get("/{sid}/result", response_class=HTMLResponse)
async def result_get(request: Request, sid: str):
    sess = SESSIONS.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="セッションが見つかりません")
    # 表示には現在のweightsを利用
    compare_file = f"/download/{sess.participant}/{sess.ymd}/pair"
    result_file = f"/download/{sess.participant}/{sess.ymd}/result"
    finished = sess.current_task >= sess.task_total
    return templates.TemplateResponse("result.html", {
        "request": request,
        "sid": sid,
        "weights": sess.weights,
        "participant": sess.participant,
        "task_idx": sess.current_task,
        "task_total": sess.task_total,
        "compare_file": compare_file,
        "result_file": result_file,
        "finished": finished
    })

@app.post("/{sid}/next_task")
async def next_task(sid: str):
    sess = SESSIONS.get(sid)
    if not sess:
        raise HTTPException(status_code=404, detail="セッションが見つかりません")
    sess.current_task += 1
    if sess.current_task > sess.task_total:
        # セッション終了
        SESSIONS.pop(sid, None)
        return RedirectResponse(url="/", status_code=303)
    # 比較はスキップ
    return RedirectResponse(url=f"/{sid}/sliders", status_code=303)
