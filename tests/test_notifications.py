from models import Rating


def test_rating_notifies_the_sharer_once(music):
    client, owner, friend, _, song, _ = music
    endpoint = f"/songs/{song.id}/rate"
    response = client.post(endpoint, json={"user_id": friend.id, "score": 4})
    assert response.status_code == 201
    assert Rating.query.filter_by(user_id=friend.id, song_id=song.id).one().score == 4
    inbox = client.get(f"/users/{owner.id}/notifications").json["notifications"]
    assert [item["type"] for item in inbox] == ["song_rated"]
    assert song.title in inbox[0]["body"] and friend.username in inbox[0]["body"]
    updated = client.post(endpoint, json={"user_id": friend.id, "score": 5})
    assert updated.json["id"] == response.json["id"]
    assert updated.json["score"] == 5
    assert client.get(f"/users/{owner.id}/notifications").json["count"] == 1
    assert client.get(f"/users/{friend.id}/notifications").json["count"] == 0


def test_own_song_and_invalid_score_do_not_send_notifications(music):
    client, owner, friend, _, song, _ = music
    endpoint = f"/songs/{song.id}/rate"
    assert client.post(endpoint, json={"user_id": owner.id, "score": 3}).status_code == 201
    assert client.post(endpoint, json={"user_id": friend.id, "score": 6}).status_code == 400
    assert client.get(f"/users/{owner.id}/notifications").json["count"] == 0
