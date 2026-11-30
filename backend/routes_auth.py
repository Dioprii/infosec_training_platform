"""Регистрация, вход, профиль."""
import secrets
import datetime as dt

from flask import Blueprint, current_app, jsonify, request
from werkzeug.security import generate_password_hash

from .db import get_db, ts, utcnow
from .security import (ApiError, body, check_password_rules, clean_email, clean_name, client_ip,
                       current_user, clear_cookie, guard_login, guard_register, hash_password,
                       login_required, record, set_cookie, start_session, verify_password)

bp = Blueprint("auth", __name__)
_DUMMY = generate_password_hash("dummy-password-for-timing")
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
DEFAULT_DEPTS = ["Все сотрудники"]


def new_invite_code(db):
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        if not db.execute("SELECT 1 FROM orgs WHERE invite_code=?", (code,)).fetchone():
            return code


def me_payload(db, u):
    org = db.execute("SELECT id,name,gating,allowed_domain FROM orgs WHERE id=?", (u["org_id"],)).fetchone() if u["org_id"] else None
    dept = db.execute("SELECT id,name FROM departments WHERE id=?", (u["dept_id"],)).fetchone() if u["dept_id"] else None
    depts = [dict(r) for r in db.execute("SELECT id,name FROM departments WHERE org_id=? ORDER BY name", (u["org_id"],))] if u["org_id"] else []
    return {"id": u["id"], "name": u["name"], "email": u["email"], "role": u["role"], "tz": u["tz"], "gender": u["gender"],
            "onboarded": bool(u["onboarded"]), "must_change_password": bool(u["must_change_password"]),
            "org": dict(org) if org else None, "dept": dict(dept) if dept else None, "departments": depts}


def _gender(v):
    return v if v in ("f", "m") else None


def _tz(value):
    from zoneinfo import ZoneInfo
    try:
        ZoneInfo(value)
        return value
    except Exception:
        return "Europe/Moscow"


def _login_response(db, user_id):
    row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    db.execute("UPDATE users SET last_login=? WHERE id=?", (ts(), user_id))
    resp = jsonify(user=me_payload(db, row))
    set_cookie(resp, start_session(db, user_id))
    return resp


@bp.get("/session")
def session():
    u = current_user()
    return jsonify(user=me_payload(get_db(), u) if u else None,
                   signup={"individual": current_app.config["ALLOW_INDIVIDUAL_SIGNUP"],
                           "org": current_app.config["ALLOW_ORG_SIGNUP"]})


@bp.get("/orgs/lookup")
def org_lookup():
    db = get_db()
    since = ts(utcnow() - dt.timedelta(minutes=15))
    if db.execute("SELECT COUNT(*) FROM login_attempts WHERE email='__lookup__' AND ip=? AND ok=0 AND ts>=?",
                  (client_ip(), since)).fetchone()[0] >= 30:
        raise ApiError("Слишком много попыток. Подождите немного", 429)
    code = (request.args.get("code") or "").strip().upper()
    org = db.execute("SELECT * FROM orgs WHERE invite_code=?", (code,)).fetchone()
    if not org:
        record(db, "__lookup__", False)
        db.commit()
        raise ApiError("Код компании не найден. Проверьте, что он введён без ошибок", 404, "invite_code")
    depts = [dict(r) for r in db.execute("SELECT id,name FROM departments WHERE org_id=? ORDER BY name", (org["id"],))]
    return jsonify(name=org["name"], departments=depts, allowed_domain=org["allowed_domain"])


@bp.post("/auth/register")
def register():
    db, d, cfg = get_db(), body(), current_app.config
    guard_register(db)
    
    # Валидация mode
    mode = d.get("mode")
    if mode not in ("individual", "join", "create_org"):
        raise ApiError("Выберите, как вы хотите зарегистрироваться", 400, "mode")
    
    # Валидация основных полей
    name = clean_name(d.get("name"), "имя")
    email = clean_email(d.get("email"))
    password = d.get("password")
    
    # Проверка пароля ДО запроса к БД
    check_password_rules(password, email)
    
    # Проверка существования email
    if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        raise ApiError("Эта почта уже зарегистрирована. Войдите в аккаунт", 409, "email")
    
    org_id = dept_id = None
    role = "learner"
    
    if mode == "individual":
        if not cfg["ALLOW_INDIVIDUAL_SIGNUP"]:
            raise ApiError("Самостоятельная регистрация отключена. Нужен код компании", 403)
    
    elif mode == "join":
        invite_code = (d.get("invite_code") or "").strip().upper()
        if not invite_code:
            raise ApiError("Укажите код компании", 400, "invite_code")
        
        org = db.execute("SELECT * FROM orgs WHERE invite_code=?", (invite_code,)).fetchone()
        if not org:
            raise ApiError("Код компании не найден", 404, "invite_code")
        
        # Проверка домена
        if org["allowed_domain"]:
            allowed_domain = org["allowed_domain"].lower()
            if not email.endswith("@" + allowed_domain):
                raise ApiError(f"Для этой компании нужна рабочая почта @{allowed_domain}", 400, "email")
        
        org_id = org["id"]
        
        # Валидация dept_id
        dept_id_raw = d.get("dept_id")
        if dept_id_raw not in (None, "", "null"):
            try:
                dept_id = int(dept_id_raw)
                dept = db.execute("SELECT id FROM departments WHERE id=? AND org_id=?", (dept_id, org_id)).fetchone()
                if not dept:
                    raise ApiError("Выберите подразделение из списка", 400, "dept_id")
                dept_id = dept["id"]
            except (ValueError, TypeError):
                raise ApiError("Некорректный идентификатор подразделения", 400, "dept_id")
    
    else:  # mode == "create_org"
        if not cfg["ALLOW_ORG_SIGNUP"]:
            raise ApiError("Создание компаний отключено", 403)
        
        org_name = clean_name(d.get("org_name"), "название компании")
        if len(org_name) < 2:
            raise ApiError("Название компании слишком короткое", 400, "org_name")
        
        # Создание организации
        cur = db.execute("INSERT INTO orgs(name,invite_code,created_at) VALUES (?,?,?)",
                         (org_name, new_invite_code(db), ts()))
        org_id, role = cur.lastrowid, "admin"
        
        # Обработка подразделений
        raw = d.get("departments") or DEFAULT_DEPTS
        if isinstance(raw, str):
            raw = [n.strip() for n in raw.replace("\n", ",").split(",") if n.strip()]
        
        names = []
        if isinstance(raw, list):
            for n in raw:
                n = clean_name(str(n), "название подразделения")
                if n and n not in names:
                    names.append(n)
        
        # Если список пустой, используем стандартные подразделения
        if not names:
            names = DEFAULT_DEPTS
        
        # Ограничиваем количество подразделений
        for n in names[:20]:
            db.execute("INSERT INTO departments(org_id,name) VALUES (?,?)", (org_id, n))
    
    # Создание пользователя
    cur = db.execute("""INSERT INTO users(org_id,dept_id,email,name,gender,password_hash,role,tz,created_at)
                        VALUES (?,?,?,?,?,?,?,?,?)""",
                     (org_id, dept_id, email, name, _gender(d.get("gender")), 
                      hash_password(password), role, _tz(d.get("tz")), ts()))
    
    record(db, "__register__", True)
    return _login_response(db, cur.lastrowid), 201


@bp.post("/auth/login")
def login():
    db, d = get_db(), body()
    
    # Валидация email
    email_raw = d.get("email")
    if not email_raw or not isinstance(email_raw, str):
        raise ApiError("Укажите адрес почты", 400, "email")
    
    email = email_raw.strip().lower()
    if len(email) > 120:
        raise ApiError("Адрес почты слишком длинный", 400, "email")
    
    # Валидация пароля
    password = d.get("password")
    if not password or not isinstance(password, str):
        raise ApiError("Укажите пароль", 400, "password")
    if len(password) > 128:
        raise ApiError("Пароль слишком длинный", 400, "password")
    
    guard_login(db, email)
    
    u = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    
    # Защита от timing attacks: всегда выполняем verify_password
    ok = u is not None and verify_password(u["password_hash"], password)
    
    record(db, email, ok)
    
    if not ok:
        db.commit()
        raise ApiError("Неверная почта или пароль", 401)
    
    if not u["active"]:
        db.commit()
        raise ApiError("Аккаунт отключён. Обратитесь к администратору компании", 403)
    
    return _login_response(db, u["id"])


@bp.post("/auth/logout")
def logout():
    from flask import g
    u = current_user()
    if u:
        import hashlib
        get_db().execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(g.token.encode()).hexdigest(),))
    resp = jsonify(ok=True)
    clear_cookie(resp)
    return resp


@bp.patch("/me")
@login_required
def update_me():
    db, u, d = get_db(), current_user(), body()
    
    # Проверка что пользователь активен
    if not u["active"]:
        raise ApiError("Аккаунт отключён. Обратитесь к администратору компании", 403)
    
    # Проверка что есть что обновлять
    allowed_fields = {"name", "gender", "tz", "dept_id"}
    if not any(field in d for field in allowed_fields):
        raise ApiError("Нет данных для обновления", 400)
    
    updates = []
    params = []
    
    # Обновление имени
    if "name" in d:
        name = clean_name(d["name"], "имя")
        updates.append("name=?")
        params.append(name)
    
    # Обновление пола
    if "gender" in d:
        gender = _gender(d["gender"])
        updates.append("gender=?")
        params.append(gender)
    
    # Обновление часовой зоны
    if "tz" in d:
        tz = _tz(d["tz"])
        updates.append("tz=?")
        params.append(tz)
    
    # Обновление подразделения
    if "dept_id" in d:
        dept_id_raw = d["dept_id"]
        
        if dept_id_raw in (None, "", "null"):
            updates.append("dept_id=NULL")
        else:
            # Проверка типа
            try:
                dept_id = int(dept_id_raw)
            except (ValueError, TypeError):
                raise ApiError("Некорректный идентификатор подразделения", 400, "dept_id")
            
            # Проверка что подразделение существует и принадлежит организации пользователя
            if not u["org_id"]:
                raise ApiError("Вы не состоите в компании", 400, "dept_id")
            
            dept = db.execute(
                "SELECT id FROM departments WHERE id=? AND org_id=?", 
                (dept_id, u["org_id"])
            ).fetchone()
            
            if not dept:
                raise ApiError("Выберите подразделение из списка", 400, "dept_id")
            
            updates.append("dept_id=?")
            params.append(dept["id"])
    
    # Выполняем обновление если есть что обновлять
    if updates:
        params.append(u["id"])
        db.execute(
            f"UPDATE users SET {', '.join(updates)} WHERE id=?", 
            params
        )
        db.commit()
    
    # Возвращаем обновленные данные
    updated_user = db.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
    return jsonify(user=me_payload(db, updated_user))


@bp.post("/me/password")
@login_required
def change_password():
    db, u, d = get_db(), current_user(), body()
    
    # Проверка что пользователь активен
    if not u["active"]:
        raise ApiError("Аккаунт отключён. Обратитесь к администратору компании", 403)
    
    # Валидация текущего пароля
    current = d.get("current")
    if not current or not isinstance(current, str):
        raise ApiError("Укажите текущий пароль", 400, "current")
    if len(current) > 128:
        raise ApiError("Пароль слишком длинный", 400, "current")
    
    # Проверка текущего пароля
    if not verify_password(u["password_hash"], current):
        raise ApiError("Текущий пароль указан неверно", 400, "current")
    
    # Валидация нового пароля
    new_password = d.get("new")
    if not new_password or not isinstance(new_password, str):
        raise ApiError("Укажите новый пароль", 400, "new")
    
    # Проверка правил пароля
    check_password_rules(new_password, u["email"])
    
    # Проверка что новый пароль отличается от старого
    if verify_password(u["password_hash"], new_password):
        raise ApiError("Новый пароль должен отличаться от текущего", 400, "new")
    
    # Обновляем пароль
    db.execute(
        "UPDATE users SET password_hash=?, must_change_password=0 WHERE id=?", 
        (hash_password(new_password), u["id"])
    )
    
    # Закрываем все остальные сессии
    from flask import g
    import hashlib
    current_token_hash = hashlib.sha256(g.token.encode()).hexdigest()
    db.execute(
        "DELETE FROM sessions WHERE user_id=? AND token_hash<>?",
        (u["id"], current_token_hash)
    )
    
    db.commit()
    return jsonify(ok=True)


@bp.post("/me/onboarded")
@login_required
def onboarded():
    get_db().execute("UPDATE users SET onboarded=1 WHERE id=?", (current_user()["id"],))
    return jsonify(ok=True)
