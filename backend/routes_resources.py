"""Библиотека знаний и интерактивные карточки."""
import json
from pathlib import Path

from flask import Blueprint, current_app, jsonify

from .db import get_db, ts
from .security import ApiError, body, current_user, login_required

bp = Blueprint("resources", __name__)


def init_resources(app):
    """Загружает статический учебный контент один раз при создании приложения."""
    content_dir = Path(__file__).resolve().parent / "content"
    with (content_dir / "library.json").open(encoding="utf-8") as f:
        library = json.load(f)
    with (content_dir / "flashcards.json").open(encoding="utf-8") as f:
        flashcards = json.load(f)

    article_ids = [item["id"] for item in library.get("articles", [])]
    card_ids = [card["id"] for deck in flashcards.get("decks", []) for card in deck.get("cards", [])]
    if len(article_ids) != len(set(article_ids)):
        raise ValueError("В библиотеке обнаружены повторяющиеся идентификаторы статей")
    if len(card_ids) != len(set(card_ids)):
        raise ValueError("В карточках обнаружены повторяющиеся идентификаторы")

    app.extensions["knowledge_library"] = library
    app.extensions["flashcard_decks"] = flashcards["decks"]


def _all_cards():
    return {
        card["id"]: card
        for deck in current_app.extensions["flashcard_decks"]
        for card in deck["cards"]
    }


@bp.get("/library")
@login_required
def library_index():
    library = current_app.extensions["knowledge_library"]
    articles = [
        {key: article[key] for key in ("id", "title", "category", "summary", "read_time")}
        for article in library["articles"]
    ]
    return jsonify(categories=library["categories"], articles=articles)


@bp.get("/library/<article_id>")
@login_required
def library_article(article_id):
    library = current_app.extensions["knowledge_library"]
    article = next((item for item in library["articles"] if item["id"] == article_id), None)
    if article is None:
        raise ApiError("Материал не найден", 404)
    return jsonify(article)


@bp.get("/flashcards")
@login_required
def flashcards_index():
    db, u = get_db(), current_user()
    statuses = {
        row["card_id"]: row["status"]
        for row in db.execute("SELECT card_id,status FROM flashcard_progress WHERE user_id=?", (u["id"],))
    }
    decks = []
    for deck in current_app.extensions["flashcard_decks"]:
        card_ids = [card["id"] for card in deck["cards"]]
        known = sum(1 for card_id in card_ids if statuses.get(card_id) == "known")
        repeat = sum(1 for card_id in card_ids if statuses.get(card_id) == "repeat")
        decks.append({
            "id": deck["id"], "title": deck["title"], "category": deck["category"],
            "description": deck["description"], "total": len(card_ids),
            "known": known, "repeat": repeat, "unseen": len(card_ids) - known - repeat,
        })
    return jsonify(decks=decks)


@bp.get("/flashcards/<deck_id>")
@login_required
def flashcards_deck(deck_id):
    db, u = get_db(), current_user()
    deck = next((item for item in current_app.extensions["flashcard_decks"] if item["id"] == deck_id), None)
    if deck is None:
        raise ApiError("Набор карточек не найден", 404)
    statuses = {
        row["card_id"]: row["status"]
        for row in db.execute("SELECT card_id,status FROM flashcard_progress WHERE user_id=?", (u["id"],))
    }
    cards = [{**card, "status": statuses.get(card["id"])} for card in deck["cards"]]
    return jsonify({**{key: deck[key] for key in ("id", "title", "category", "description")}, "cards": cards})


@bp.post("/flashcards/review")
@login_required
def flashcard_review():
    db, u, data = get_db(), current_user(), body()
    card_id, status = data.get("card_id"), data.get("status")
    if not isinstance(card_id, str) or card_id not in _all_cards():
        raise ApiError("Карточка не найдена", 404)
    if status not in ("known", "repeat"):
        raise ApiError("Выберите «Знаю» или «Повторить»")
    db.execute(
        """INSERT INTO flashcard_progress(user_id,card_id,status,updated_at) VALUES (?,?,?,?)
           ON CONFLICT(user_id,card_id) DO UPDATE SET status=excluded.status,updated_at=excluded.updated_at""",
        (u["id"], card_id, status, ts()),
    )
    return jsonify(ok=True, card_id=card_id, status=status)
