from flask import Flask, render_template, session, request, redirect, url_for, flash
from werkzeug.security import check_password_hash, generate_password_hash
from datetime import datetime
from core import prediction
from model import db, User, Watchlist, NewsCache
import yfinance as yf
import jsonify

app=Flask(__name__)

app.config['SECRET_KEY'] = 'super_secret_hackathon_key'
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///marketpilot.db"

db.init_app(app)


with app.app_context():
    db.create_all()

@app.route("/")
def landing_page():
    return render_template('auth.html')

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

        # 2. Handled when user submits the "Create account" form
        elif action == "signup":
            username = request.form.get("username", "").strip()

            existing_user = User.query.filter(
                (User.email == email) | (User.username == username)
            ).first()

            if existing_user:
                flash("Account with this email or username already exists.")
                return redirect(url_for("auth"))

            new_user = User(
                username=username,
                email=email,
                password=generate_password_hash(password),
                token_date=datetime.now(),
                subscription_tier='Nidhi'
            )
            db.session.add(new_user)
            db.session.commit()

            session["user_id"] = new_user.id
            return redirect(url_for("dashboard"))

    return render_template("auth.html")


@app.route('/logout')
def logout():
    session.pop("user_id", None)
    return redirect(url_for("auth"))


@app.route("/dashboard")
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for("auth"))

    users = User.query.filter_by(id=session['user_id']).first()
    display_name = users.username.split()[0] if users else "Trader"

    now_hour=float(datetime.now().hour)
    if now_hour<12:
        parts_of_day="morning"
    elif 12 <= now_hour < 17:
        parts_of_day = "afternoon"
    else:
        parts_of_day = "evening"

    tickers_list=Watchlist.query.filter_by(user_id=session['user_id']).all()
    for tickers in tickers_list:
        stock = yf.Ticker(f"{tickers.ticker}.NS")
        df = stock.history(period="1d")
        tickers.day_high=round(float(df.iloc[-1]['High']), 2)
        tickers.day_low = round(float(df.iloc[-1]['Low']), 2)
        tickers.day_close = round(float(df.iloc[-1]['Close']), 2)


    return render_template('index.html',user=display_name,users=users,parts_of_day=parts_of_day,tickers_list=tickers_list)


@app.route("/watchlist",methods=['POST','GET'])
def watchlist():
    if 'user_id' not in session:
        return redirect(url_for('auth'))

    users = User.query.filter_by(id=session['user_id']).first()
    day_high = request.args.get('day_high')
    day_low = request.args.get('day_low')

    if request.method == 'POST':
        company_symbol=request.form.get('company_name')
        company_full_name=request.form.get('full_name')
        if company_symbol:
            new_ticker=Watchlist(
            user_id=session['user_id'],
            ticker=company_symbol,
            company_full_name=company_full_name,
            auto_execute=0
            )
            db.session.add(new_ticker)
            db.session.commit()

            return redirect(url_for('watchlist',users=users, day_high=day_high, day_low=day_low))


    tickers_list=Watchlist.query.filter_by(user_id=session['user_id']).all()
    for tickers in tickers_list:
        stock = yf.Ticker(f"{tickers.ticker}.NS")
        df = stock.history(period="1d")
        tickers.day_high=round(float(df.iloc[-1]['High']), 2)
        tickers.day_low=round(float(df.iloc[-1]['Low']), 2)
        tickers.day_close=round(float(df.iloc[-1]['Close']), 2)

    return render_template(
        'watchlist.html',
        tickers_list=tickers_list,
        users=users,
    )

@app.route('/watchlist/delete/<ticker>',methods=['POST'])
def delete_stock(ticker):
    if 'user_id' not in session:
        return redirect(url_for('auth'))

    Watchlist.query.filter_by(user_id=session['user_id'], ticker=ticker).delete()
    db.session.commit()
    return redirect(url_for('watchlist'))

@app.route('/watchlist/predict/<ticker>',methods=['POST'])
def predict(ticker):
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401

    result = prediction.predict_ticker(ticker)
    status_code = 400 if "error" in result else 200
    return jsonify(result), status_code





@app.route("/market_stories")
def market_stories():
    if 'user_id' not in session:
        return redirect(url_for('auth'))

    users = User.query.filter_by(id=session['user_id']).first()
    tickers=Watchlist.query.filter_by(user_id=session['user_id']).all()

    ticker_symbols = [item.ticker for item in tickers]
    news_list = NewsCache.query.filter(NewsCache.ticker.in_(ticker_symbols)).all()

    return render_template('market-stories.html',users=users,tickers=tickers,news_list=news_list)

@app.route("/pricing")
def pricing():
    if 'user_id' not in session:
        return redirect(url_for('auth'))
    users = User.query.filter_by(id=session['user_id']).first()
    tickers=Watchlist.query.filter_by(user_id=session['user_id']).all()
    return render_template('pricing.html',users=users,tickers=tickers)

@app.route('/broker_connection')
def broker_connection():
    if 'user_id' not in session:
        return redirect(url_for('auth'))
    users = User.query.filter_by(id=session['user_id']).first()
    tickers=Watchlist.query.filter_by(user_id=session['user_id']).all()
    return render_template('broker-connection.html',users=users,tickers=tickers)


@app.route('/profile/<int:user_id>', methods=['POST', 'GET'])
def profile(user_id):
    if 'user_id' not in session:
        return redirect(url_for('auth'))

    if session['user_id'] != user_id:
        return "Unauthorized action", 403

    user = User.query.get_or_404(user_id)
    tickers=Watchlist.query.filter_by(user_id=session['user_id']).all()


    if request.method == "POST":
        # 4. Grab form inputs
        new_email = request.form.get('email')
        new_username = request.form.get('username')

        if not new_email or not new_username:
            return "Email and Username cannot be empty!", 400


        user.email = new_email
        user.username = new_username
        db.session.commit()

        return redirect(url_for('profile', user_id=user_id))


    return render_template('profile.html', users=user, tickers=tickers)


if __name__=="__main__":
    app.run(debug=True)