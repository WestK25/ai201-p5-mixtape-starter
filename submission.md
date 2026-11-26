# Mixtape Bug Hunt

## AI Usage

I asked Codex to map one real request through the starter before changing any service. The map was prepared on the original `6c22b3d` implementation. My own code-navigation and verification exercise is pending.

## Codebase map

`app.py` owns the SQLAlchemy extension. Its `create_app()` factory configures SQLite and registers four Flask blueprints. I can follow a request from the URL prefix to the route, then to a service, then to the models that supply the response.

| Area | Responsibility |
| --- | --- |
| `models.py` | Stores users, songs, tags, listening events, ratings, notifications and playlists. Association tables connect friends and song tags. Playlist membership also records position, contributor and date. Models serialize their public fields through `to_dict()`. |
| `routes/songs.py`, `routes/playlists.py` | Parse query strings and JSON for song search, playback, ratings and playlist membership. They call the corresponding services and turn results or errors into HTTP responses. |
| `routes/feed.py`, `routes/users.py` | Expose friends' recent listening, activity, streak totals and notifications for a user. |
| `services/` | Streak and feed services work with listening events. Search matches songs by title or artist. The notification service handles effects of ratings and playlist additions. The playlist service reads metadata and position-ordered membership. |
| `seed_data.py`, `tests/` | The seed script loads a local demonstration catalog. Pytest fixtures use temporary in-memory SQLite data so the examples can be repeated independently of that catalog. |

For example, `GET /playlists/<id>/songs` enters `routes/playlists.py:get_songs()`. It calls `services/playlist_service.py:get_playlist_songs()`, which looks up the playlist, joins songs through `playlist_entries`, and orders by `position`. The route returns the serialized song list and its count as JSON.

## Root cause analysis

### 1. My listening streak keeps resetting

**Reproduction.** The starter test records listens on Saturday, June 15 and Sunday, June 16, 2024. It observed a streak of 1 on Sunday. Two consecutive UTC dates should give 2.

**Navigation and root cause.** Codex followed `POST /songs/<id>/listen` from `routes/songs.py:listen()` through `record_listening_event()` to `update_listening_streak()`. The date subtraction correctly returned one day. The additional `today.weekday() != 6` condition rejected Sundays and sent this valid listen to the reset branch.

**Fix and side-effect check.** The increment now depends on the one-day gap. All five streak tests passed, including repeat listens on the same day, ordinary Monday-to-Tuesday increments and resetting after a missed day.

### 2. Friends Listening Now shows people from yesterday

**Reproduction.** With the clock fixed at 10:00 UTC on June 16, the listening-now endpoint included a friend's 22:00 listen from June 15. It also included a listen 30 minutes and one second old and one dated one second in the future.

**Navigation and root cause.** Codex traced `routes/feed.py:listening_now()` to `get_friends_listening_now()` in `services/feed_service.py`. The query selected any friend's event after a 24-hour cutoff, with no upper bound. The seed script identifies listens from the last 30 minutes as current. I used that rolling window for the fix.

**Fix and side-effect check.** The SQL predicate now includes the past 30 minutes through the current instant. Six feed cases passed. Exactly 30 minutes is included, older events are still available in the separate activity feed, and two recent listens from one friend yield just their latest song. A stranger's listen stays out.

### 3. The same song keeps showing up twice in search

**Reproduction.** The seeded HTTP call `GET /songs/search?q=Anthem` returned three copies of Crown Heights Anthem, each with the same song ID and the tags rap, hip-hop and boom bap. The original multi-tag test also counted three copies where it expected one.

**Navigation and root cause.** From `routes/songs.py:search()`, Codex inspected the SQL in `services/search_service.py:search_songs()` and the `Song.tags` relationship in `models.py`. The outer join produced one row per tag association. The filters themselves use only title and artist. SQLAlchemy's scalar results retained those repeated matches, and `Song.to_dict()` loaded the tags independently.

**Fix and side-effect check.** The search selects songs directly. All six search tests passed. A case-insensitive search still returns two different recordings with the same title, including an untagged cover, and the original recording retains all three tags.

### 4. I got notified when a friend added my song to a playlist but not when they rated it

**Reproduction.** In a fresh SQLite database, a friend's `POST /songs/<id>/rate` returned 201 and persisted a score of 4. The sharer's notifications endpoint returned an empty list.

**Navigation and root cause.** Codex compared `routes/songs.py:rate()` and `services/notification_service.py:rate_song()` with the playlist notification path in the same service. The rating branch validated the song and rater, saved the rating, and returned without creating a notification. The inbox reads persisted `Notification` rows, so a successful HTTP response could not populate it.

**Fix and side-effect check.** A new rating by another listener queues one `song_rated` message for the original sharer. The rating and message commit together. Both notification tests passed. Editing 4 to 5 kept the original rating ID and one notification. Self-ratings and invalid scores produced none. Standalone notification calls retain their existing commit behavior.

### 5. The last song in a playlist never shows up

**Reproduction.** A five-track starter playlist returned four tracks and stopped at Track 4. A second check through the normal add endpoint uncovered a related problem: inserting the first song into an empty playlist raised `NOT NULL constraint failed: playlist_entries.position`.

**Navigation and root cause.** Codex followed the playlist read and write routes separately. `get_playlist_songs()` retrieved all five rows ordered by position, then serialized `songs[:-1]`, dropping the final item. The write path in `add_to_playlist()` used a relationship append that supplied only the two IDs. The association table also requires a position and the contributor ID.

**Fix and side-effect check.** The reader now serializes the full ordered list. The writer records the next position and contributor in the membership insert and sends a playlist notification only for a new membership. The playlist and notification suites passed all six cases. A two-song playlist read back both IDs in order, retrying the first addition kept two memberships and two notifications, and the empty-playlist case still passed.
