import os
import smtplib
from email.message import EmailMessage
from dotenv import load_dotenv
from model import User, NewsCache, Watchlist

load_dotenv()


def send_daily_news_emails():
    """Send daily cached watchlist news digest to each user with tracked stocks."""
    sender_email = os.getenv("SENDER_EMAIL", "").strip()
    sender_password = os.getenv("SENDER_PASSWORD", "").strip()

    if not sender_email or not sender_password:
        return {"emails_sent": 0, "error": "SENDER_EMAIL or SENDER_PASSWORD missing"}

    users = User.query.all()
    emails_sent = 0
    errors = []

    with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as server:
        server.starttls()
        server.login(sender_email, sender_password)

        for user in users:
            watchlist_items = Watchlist.query.filter_by(user_id=user.id).all()
            if not watchlist_items:
                continue

            email_body = (
                f"Greetings {user.username if getattr(user, 'username', None) else ''},\n\n"
                "Today's Market Stories!!\n\n"
            )
            has_news = False

            for item in watchlist_items:
                news_articles = NewsCache.query.filter_by(ticker=item.ticker).all()
                if news_articles:
                    has_news = True
                    email_body += f"=== {item.ticker} ===\n"
                    for article in news_articles:
                        email_body += (
                            f"News: {article.title}\n"
                            f"Date: {article.published_date}, {article.published_time}\n"
                            f"Link: {article.link}\n\n"
                        )
                    email_body += "\n"

            email_body += "Have a great TRADE!!"

            if has_news:
                try:
                    msg = EmailMessage()
                    msg["Subject"] = "Market stories from MarketPilot"
                    msg["From"] = sender_email
                    msg["To"] = user.email
                    msg.set_content(email_body)
                    server.send_message(msg)
                    emails_sent += 1
                except Exception as exc:
                    errors.append(f"{user.email}: {exc}")

    return {"emails_sent": emails_sent, "email_errors": errors}


if __name__ == "__main__":
    from app import app
    with app.app_context():
        print(send_daily_news_emails())