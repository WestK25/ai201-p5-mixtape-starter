from datetime import datetime, timedelta, timezone

import pytest

from app import db
from models import ListeningEvent
from services import feed_service


NOW = datetime(2024, 6, 16, 10, tzinfo=timezone.utc)


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)


@pytest.mark.parametrize(("age", "expected"), [
    (timedelta(hours=12), 0),
    (timedelta(minutes=30, seconds=1), 0),
    (timedelta(minutes=30), 1),
    (timedelta(), 1),
    (timedelta(seconds=-1), 0),
])
def test_listening_now_window(music, monkeypatch, age, expected):
    client, owner, friend, _, song, _ = music
    monkeypatch.setattr(feed_service, "datetime", FixedClock)
    db.session.add(ListeningEvent(user_id=friend.id, song_id=song.id, listened_at=NOW - age))
    db.session.commit()
    response = client.get(f"/feed/{owner.id}/listening-now")
    assert response.status_code == 200
    assert response.json["count"] == expected
    if age > timedelta(minutes=30):
        assert client.get(f"/feed/{owner.id}/activity").json["count"] == 1


def test_listening_now_shows_only_each_friends_latest_song(music, monkeypatch):
    client, owner, friend, stranger, first, second = music
    monkeypatch.setattr(feed_service, "datetime", FixedClock)
    for who, song, minutes in [(friend, first, 20), (friend, second, 2), (stranger, first, 1)]:
        db.session.add(ListeningEvent(user_id=who.id, song_id=song.id,
                                      listened_at=NOW - timedelta(minutes=minutes)))
    db.session.commit()
    entries = client.get(f"/feed/{owner.id}/listening-now").json["feed"]
    assert [(e["friend"]["id"], e["song"]["id"]) for e in entries] == [(friend.id, second.id)]
