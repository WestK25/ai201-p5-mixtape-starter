import pytest

from app import create_app, db
from models import Song, User


@pytest.fixture
def music():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.app_context():
        owner = User(username="owner", email="owner@example.com")
        friend = User(username="friend", email="friend@example.com")
        stranger = User(username="stranger", email="stranger@example.com")
        owner.friends.append(friend)
        db.session.add_all([owner, friend, stranger])
        db.session.flush()
        first = Song(title="First Track", artist="Band", shared_by=owner.id)
        second = Song(title="Second Track", artist="Band", shared_by=owner.id)
        db.session.add_all([first, second])
        db.session.commit()
        yield app.test_client(), owner, friend, stranger, first, second
        db.session.remove()
        db.drop_all()
