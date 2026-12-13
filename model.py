from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, time, timezone

db = SQLAlchemy()

class User(db.Model):
    __tablename__='users'

    id=db.Column(
        db.Integer,
        primary_key=True
    )

    username=db.Column(
        db.String(50),
        nullable=False
    )

    email = db.Column(
        db.String(120),
        unique=True,
        nullable=False
    )

    phone=db.Column(
        db.String(13),
        unique=True,
        nullable=False
    )

    password = db.Column(
        db.String(255),
        nullable=False
    )

    # is_active = db.Column(
    #     db.Boolean,
    #     default=True
    # )

    account_creation_date=db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False)

    subscription_tier = db.Column(
        db.String(20),
        nullable=False
    )

    razorpay_subscription_id = db.Column(
        db.String(100),
        nullable=True
    )

    subscription_status = db.Column(
        db.String(30),
        default="inactive"
    )

    subscription_start_date = db.Column(
        db.DateTime,
        nullable=True
    )

    subscription_end_date = db.Column(
        db.DateTime,
        nullable=True
    )


    watchlists = db.relationship(
        'Watchlist',
        back_populates='user',
        lazy='select')

class Watchlist(db.Model):
    __tablename__ = 'watchlist'

    __table_args__ = (
        db.UniqueConstraint(
            'user_id',
            'ticker',
            name='unique_user_ticker'
        ),
    )

    id=db.Column(
            db.Integer,
            primary_key=True
    )

    user_id=db.Column(
            db.Integer,
            db.ForeignKey('users.id'),
            nullable=False
    )

    ticker=db.Column(
                db.String(20),
    )

    company_full_name=db.Column(
                db.String(100),
    )

    user = db.relationship(
        'User',
        back_populates='watchlists'
    )

class NewsCache(db.Model):
            __tablename__ = 'news_cache'

            id=db.Column(
                db.Integer,
                nullable=False,
                primary_key=True
            )

            ticker=db.Column(
                db.String(20),
                nullable=False,
                index = True
            )

            title=db.Column(
                db.String(500),
                nullable=False
            )

            link=db.Column(
                db.String(500),
                nullable=False
            )

            sentiment_score = db.Column(
                db.Float,
                nullable=True
            )

            sentiment_label = db.Column(
                db.String(20),
                nullable=True
            )

            published_date = db.Column(
                db.Date,
                nullable=False
            )

            published_time=db.Column(
                db.Time,
                nullable=False
            )
