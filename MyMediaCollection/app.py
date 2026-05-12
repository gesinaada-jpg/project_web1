from datetime import datetime
import requests
import os
from flask import Flask, render_template, request, url_for, flash, redirect
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, current_user, logout_user
from werkzeug.security import generate_password_hash, check_password_hash

OMDB_API_KEY = "bb685f4c"
OMDB_BASE_URL = "http://www.omdbapi.com/"

app = Flask(__name__)
app.config["SECRET_KEY"] = "мой-секретный-ключ-123"

basedir = os.path.abspath(os.path.dirname(__file__))
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(basedir, "database.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)


@login_manager.user_loader
def load_user(user_id):
    return db.get_or_404(User, int(user_id))


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    avatar = db.Column(db.String(200))

    reviews = db.relationship("Review", backref="author", lazy=True)
    collection = db.relationship("Collection", backref="owner", lazy=True)

    def __repr__(self):
        return f"<User {self.username}>"


class Movie(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    api_id = db.Column(db.Integer)
    poster_url = db.Column(db.String(300))
    genre = db.Column(db.String(100))
    content_type = db.Column(db.String(50))

    reviews = db.relationship("Review", backref="movie", lazy=True)

    def __repr__(self):
        return f"<Movie {self.title}>"


class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.Text, nullable=False)
    rating = db.Column(db.Integer)
    image = db.Column(db.String(200))
    date_posted = db.Column(db.DateTime, default=datetime.utcnow)

    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    movie_id = db.Column(db.Integer, db.ForeignKey("movie.id"), nullable=False)

    is_private = db.Column(db.Boolean, default=False)

    def __repr__(self):
        return f"<Review by {self.user_id} on {self.movie_id}>"


class Collection(db.Model):
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), primary_key=True)
    movie_id = db.Column(db.Integer, db.ForeignKey("movie.id"), primary_key=True)
    status = db.Column(db.String(50))
    is_private = db.Column(db.Boolean, default=False)

    movie = db.relationship("Movie", backref="collections")

    def __repr__(self):
        return f"<Collection {self.user_id} - {self.movie_id}>"


def search_movies(query, content_type='movie'):
    url = OMDB_BASE_URL
    params = {
        'apikey': OMDB_API_KEY,
        's': query,
        'type': content_type if content_type in ['movie', 'series'] else None,
        'page': 1
    }
    params = {k: v for k, v in params.items() if v is not None}

    try:
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()
        if data.get('Response') == 'True':
            return data.get('Search', [])
        return []
    except requests.RequestException as e:
        print(f"Ошибка API: {e}")
        return []


@app.route("/")
def index():
    # Получаем все отзывы, сортируем: новые сверху
    reviews = Review.query.join(User).join(Movie).order_by(Review.date_posted.desc()).limit(50).all()
    return render_template('index.html', reviews=reviews)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username")
        email = request.form.get("email")
        password = request.form.get("password")

        user_exists = User.query.filter_by(username=username).first()
        if user_exists:
            flash("Пользователь с таким именем уже существует!", "danger")
            return redirect(url_for("register"))

        password_hash = generate_password_hash(password)
        new_user = User(username=username, email=email, password_hash=password_hash)
        db.session.add(new_user)
        db.session.commit()

        flash("Регистрация успешна! Теперь войдите.", "success")
        return redirect(url_for("login"))

    return render_template("auth/register.html")  # ← без auth/


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")

        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            flash("Вы успешно вошли!", "success")
            return redirect(url_for("profile"))
        else:
            flash("Неверный email или пароль!", "danger")

    return render_template("auth/login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Вы вышли из аккаунта.", "info")
    return redirect(url_for("index"))


@app.route('/profile')
@login_required
def profile():
    return render_template('profile.html')


@app.route("/search", methods=["GET", "POST"])
@login_required
def search():
    results = []
    query = ""

    if request.method == "POST":
        query = request.form.get("query", '')
        content_type = request.form.get("type", "movie")
        if query:
            results = search_movies(query, content_type)

    return render_template('search.html', results=results, query=query)


@app.route('/add_to_collection/<int:movie_id>', methods=['POST'])
@login_required
def add_to_collection(movie_id):
    title = request.form.get('Title')
    poster = request.form.get('Poster')
    content_type = request.form.get('Type', 'movie')
    year = request.form.get('Year', '')

    existing_movie = Movie.query.filter_by(api_id=movie_id, content_type=content_type).first()

    if not existing_movie:
        new_movie = Movie(
            title=title,
            api_id=movie_id,
            poster_url=poster if poster != 'N/A' else "",
            content_type=content_type,
            genre=year
        )
        db.session.add(new_movie)
        db.session.commit()
        movie = new_movie
    else:
        movie = existing_movie

    existing_item = Collection.query.filter_by(
        user_id=current_user.id,
        movie_id=movie.id
    ).first()

    if not existing_item:
        new_item = Collection(
            user_id=current_user.id,
            movie_id=movie.id,
            status='watched',
            is_private=False
        )
        db.session.add(new_item)
        db.session.commit()
        flash(f" \"{movie.title}\" добавлен в вашу коллекцию!", "success")
    else:
        flash("ℹ Этот фильм уже есть в вашей коллекции.", "warning")

    return redirect(url_for('search'))


@app.route('/write_review/<int:movie_id>', methods=['GET', 'POST'])
@login_required
def write_review(movie_id):
    movie = Movie.query.get_or_404(movie_id)

    if request.method == 'POST':
        rating = request.form.get('rating', type=int)
        text = request.form.get('text')
        is_private = request.form.get('is_private') == 'on'

        # Создаём отзыв
        new_review = Review(
            text=text,
            rating=rating,
            is_private=is_private,
            user_id=current_user.id,
            movie_id=movie_id
        )
        db.session.add(new_review)
        db.session.commit()

        flash(" Отзыв опубликован!", "success")
        return redirect(url_for('profile'))

    return render_template('write_review.html', movie=movie)


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
