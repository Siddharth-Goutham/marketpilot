from flask import Flask, render_template, session, request, redirect, url_for, flash, jsonify
from werkzeug.security import check_password_hash, generate_password_hash
from sqlalchemy import event
from datetime import datetime,timedelta
from core import prediction
from model import db, User, Watchlist, NewsCache
import yfinance as yf
import os
from dotenv import load_dotenv
load_dotenv(override=True)

import razorpay

app = Flask(__name__)

razorpay_client = razorpay.Client(
    auth=(os.getenv("RAZORPAY_KEY_ID", ""), os.getenv("RAZORPAY_KEY_SECRET", ""))
)

SUBSCRIPTION_PLANS = {
    "Nidhi": 0,
    "Kuber": 9900,     # ₹99 / month
    "Lakshmi": 14900,  # ₹149 / month
}

_PLAN_ID_CACHE = {}

app.secret_key = os.getenv("SECRET_KEY") or "dev-secret-key-marketpilot"

db_url = os.getenv("DATABASE_URL") or "sqlite:///marketpilot.db"
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+psycopg2://", 1)
elif db_url.startswith("postgresql://"):
    db_url = db_url.replace("postgresql://", "postgresql+psycopg2://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = db_url

if db_url.startswith("sqlite"):
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"connect_args": {"timeout": 30}}
else:
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
        "connect_args": {"sslmode": "require", "connect_timeout": 10},
    }

db.init_app(app)

with app.app_context():
    if db_url.startswith("sqlite"):
        @event.listens_for(db.engine, "connect")
        def set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.close()

    db.create_all()


def _attach_latest_quotes(tickers_list):
    for item in tickers_list:
        try:
            stock = yf.Ticker(f"{item.ticker}.NS")
            df = stock.history(period="5d").dropna(subset=["Close"])
            if not df.empty:
                item.day_high = round(float(df.iloc[-1]["High"]), 2)
                item.day_low = round(float(df.iloc[-1]["Low"]), 2)
                item.day_close = round(float(df.iloc[-1]["Close"]), 2)
            else:
                item.day_high = item.day_low = item.day_close = 0.0
        except Exception:
            item.day_high = item.day_low = item.day_close = 0.0

def _get_or_create_plan_id(plan_name: str) -> str:
    if plan_name in _PLAN_ID_CACHE:
        return _PLAN_ID_CACHE[plan_name]

    plan = razorpay_client.plan.create(
        {
            "period": "monthly",
            "interval": 1,
            "item": {
                "name": f"MarketPilot {plan_name} Monthly",
                "amount": SUBSCRIPTION_PLANS[plan_name],
                "currency": "INR",
                "description": f"{plan_name} monthly subscription",
            },
        }
    )
    _PLAN_ID_CACHE[plan_name] = plan["id"]
    return plan["id"]

def _sync_user_subscription(user):
    if (
        user
        and user.subscription_tier in ("Kuber", "Lakshmi")
        and user.subscription_end_date
        and datetime.now() >= user.subscription_end_date
    ):
        user.subscription_tier = "Nidhi"
        user.subscription_status = "expired"
        user.razorpay_subscription_id = None
        db.session.commit()


@app.before_request
def check_subscription_expiry():
    if "user_id" in session:
        user = db.session.get(User, session["user_id"])
        _sync_user_subscription(user)

@app.route("/")
def landing_page():
    return render_template("auth.html")


@app.route("/auth", methods=["GET", "POST"])
def auth():
    if request.method == "POST":
        action = request.form.get("action")
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "").strip()

        if action == "login":
            user = User.query.filter_by(email=email).first()
            if user and check_password_hash(user.password, password):
                session["user_id"] = user.id
                return redirect(url_for("dashboard"))
            else:
                flash("Invalid email or password.")
                return redirect(url_for("auth"))

        elif action == "signup":
            username = request.form.get("username", "").strip()
            phone = request.form.get("phone", "").strip()

            existing_user = User.query.filter(
                (User.email == email) | (User.phone == phone)
            ).first()

            if existing_user:
                flash("Account with this email or phone number already exists.")
                return redirect(url_for("auth"))

            new_user = User(
                username=username,
                email=email,
                phone=phone,
                password=generate_password_hash(password),
                token_date=datetime.now(),
                subscription_tier="Nidhi",
            )
            db.session.add(new_user)
            db.session.commit()

            session["user_id"] = new_user.id
            return redirect(url_for("dashboard"))

    return render_template("auth.html")


@app.route("/logout")
def logout():
    session.pop("user_id", None)
    return redirect(url_for("auth"))


@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("auth"))

    users = User.query.filter_by(id=session["user_id"]).first()
    display_name = users.username.split()[0] if users else "Trader"

    now_hour = float(datetime.now().hour)
    if now_hour < 12:
        parts_of_day = "morning"
    elif 12 <= now_hour < 17:
        parts_of_day = "afternoon"
    else:
        parts_of_day = "evening"

    tickers_list = Watchlist.query.filter_by(user_id=session["user_id"]).all()
    _attach_latest_quotes(tickers_list)

    watchlist_count = len(tickers_list)
    ticker_symbols = [item.ticker for item in tickers_list]
    if ticker_symbols:
        preview = ", ".join(ticker_symbols[:3])
        extra = len(ticker_symbols) - 3
        watchlist_subtext = f"{preview} +{extra} more" if extra > 0 else preview
    else:
        watchlist_subtext = "No stocks added yet"

    cached_news = (
        NewsCache.query.filter(NewsCache.ticker.in_(ticker_symbols)).all()
        if ticker_symbols
        else []
    )
    news_count = len(cached_news)
    covered_tickers = len({n.ticker for n in cached_news})

    subscription_tier = users.subscription_tier if users and users.subscription_tier else "Nidhi"
    member_since = (
        users.token_date.strftime("%b %Y")
        if users and users.token_date
        else "Active"
    )

    return render_template(
        "index.html",
        user=display_name,
        users=users,
        parts_of_day=parts_of_day,
        tickers_list=tickers_list,
        watchlist_count=watchlist_count,
        watchlist_subtext=watchlist_subtext,
        news_count=news_count,
        covered_tickers=covered_tickers,
        subscription_tier=subscription_tier,
        member_since=member_since,
    )


@app.route("/watchlist", methods=["POST", "GET"])
def watchlist():
    if "user_id" not in session:
        return redirect(url_for("auth"))

    users = User.query.filter_by(id=session["user_id"]).first()

    if request.method == "POST":
        company_symbol = request.form.get("company_name", "").strip().upper()
        company_full_name = request.form.get("full_name", "").strip()
        if company_symbol:
            existing = Watchlist.query.filter_by(
                user_id=session["user_id"], ticker=company_symbol
            ).first()
            if not existing:
                new_ticker = Watchlist(
                    user_id=session["user_id"],
                    ticker=company_symbol,
                    company_full_name=company_full_name,
                    auto_execute=0,
                )
                db.session.add(new_ticker)
                db.session.commit()

            return redirect(url_for("watchlist"))

    tickers_list = Watchlist.query.filter_by(user_id=session["user_id"]).all()
    _attach_latest_quotes(tickers_list)

    return render_template(
        "watchlist.html",
        tickers_list=tickers_list,
        users=users,
    )


@app.route("/watchlist/delete/<ticker>", methods=["POST"])
def delete_stock(ticker):
    if "user_id" not in session:
        return redirect(url_for("auth"))

    Watchlist.query.filter_by(user_id=session["user_id"], ticker=ticker).delete()
    db.session.commit()
    return redirect(url_for("watchlist"))


@app.route("/watchlist/predict/<ticker>", methods=["POST"])
def predict(ticker):
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    try:
        result = prediction.predict_ticker(ticker)
        status_code = 400 if "error" in result else 200
        return jsonify(result), status_code
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/market_stories")
def market_stories():
    if "user_id" not in session:
        return redirect(url_for("auth"))

    users = User.query.filter_by(id=session["user_id"]).first()
    tickers = Watchlist.query.filter_by(user_id=session["user_id"]).all()

    ticker_symbols = [item.ticker for item in tickers]
    news_list = (
        NewsCache.query.filter(NewsCache.ticker.in_(ticker_symbols)).all()
        if ticker_symbols
        else []
    )

    return render_template(
        "market-stories.html", users=users, tickers=tickers, news_list=news_list
    )


@app.route("/pricing")
def pricing():
    if "user_id" not in session:
        return redirect(url_for("auth"))
    users = User.query.filter_by(id=session["user_id"]).first()
    tickers = Watchlist.query.filter_by(user_id=session["user_id"]).all()
    return render_template("pricing.html", users=users, tickers=tickers)

@app.route("/create-subscription", methods=["POST"])
def create_subscription():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json() or {}
    plan_name = data.get("plan")

    if plan_name not in SUBSCRIPTION_PLANS or SUBSCRIPTION_PLANS[plan_name] == 0:
        return jsonify({"error": "Invalid paid plan selected"}), 400

    key_id = os.getenv("RAZORPAY_KEY_ID", "").strip()
    if not key_id:
        return jsonify({"error": "Razorpay keys missing in .env"}), 500

    user = User.query.get(session["user_id"])
    now = datetime.now()
    user.subscription_start_date = now
    user.subscription_end_date = now + timedelta(days=30)
    db.session.commit()

    order = razorpay_client.order.create(
        {
            "amount": SUBSCRIPTION_PLANS[plan_name],
            "currency": "INR",
            "receipt": f"mp_{user.id}_{plan_name.lower()}",
            "notes": {
                "user_id": str(user.id),
                "plan": plan_name,
                "start_date": user.subscription_start_date.isoformat(),
                "end_date": user.subscription_end_date.isoformat(),
            },
        }
    )

    return jsonify(
        {
            "key_id": key_id,
            "order_id": order["id"],
            "amount": order["amount"],
            "currency": order["currency"],
            "plan": plan_name,
            "user_name": user.username,
            "user_email": user.email,
            "user_phone": user.phone,
        }
    )


@app.route("/verify-subscription", methods=["POST"])
def verify_subscription():
    if "user_id" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json() or {}
    plan_name = data.get("plan")
    order_id = data.get("razorpay_order_id", "")

    try:
        razorpay_client.utility.verify_payment_signature(
            {
                "razorpay_order_id": order_id,
                "razorpay_payment_id": data.get("razorpay_payment_id", ""),
                "razorpay_signature": data.get("razorpay_signature", ""),
            }
        )
    except razorpay.errors.SignatureVerificationError:
        return jsonify({"error": "Payment signature verification failed"}), 400

    user = User.query.get(session["user_id"])
    if user and plan_name in SUBSCRIPTION_PLANS:
        now = datetime.now()
        user.subscription_tier = plan_name
        user.razorpay_subscription_id = order_id
        user.subscription_status = "active"
        user.subscription_start_date = user.subscription_start_date or now
        user.subscription_end_date = user.subscription_end_date or (now + timedelta(days=30))
        user.token_date = now
        db.session.commit()

    return jsonify(
        {
            "status": "active",
            "plan": plan_name,
            "end_date": user.subscription_end_date.strftime("%d %b %Y"),
        }
    )

@app.route("/broker_connection")
def broker_connection():
    if "user_id" not in session:
        return redirect(url_for("auth"))
    users = User.query.filter_by(id=session["user_id"]).first()
    tickers = Watchlist.query.filter_by(user_id=session["user_id"]).all()
    return render_template("broker-connection.html", users=users, tickers=tickers)


@app.route("/profile/<int:user_id>", methods=["POST", "GET"])
def profile(user_id):
    if "user_id" not in session:
        return redirect(url_for("auth"))

    if session["user_id"] != user_id:
        return "Unauthorized action", 403

    user = User.query.get_or_404(user_id)
    tickers = Watchlist.query.filter_by(user_id=session["user_id"]).all()

    if request.method == "POST":
        new_email = request.form.get("email", "").strip().lower()
        new_username = request.form.get("username", "").strip()

        if not new_email or not new_username:
            return "Email and Username cannot be empty!", 400

        user.email = new_email
        user.username = new_username
        db.session.commit()

        return redirect(url_for("profile", user_id=user_id))

    return render_template("profile.html", users=user, tickers=tickers)


if __name__ == "__main__":
    app.run(debug=True)