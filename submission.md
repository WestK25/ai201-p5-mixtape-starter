# Mixtape Bug Hunt

Branch: `bugfix/mixtape` · Base: `main` at `6c22b3d` · All five reported issues fixed, plus one related defect found during a side-effect check.

## AI Usage

I used two AI coding agents on this project. This section records what each one did so the credit is accurate.

**Codex (OpenAI): reproduction, navigation and fixes.** My instructions to Codex set the working rules: work on `bugfix/mixtape`, start the app only with `FLASK_APP=app:create_app flask run` on `127.0.0.1` (never `python app.py`), map the codebase before opening a service file, reproduce every issue on the original code before changing it, and give each fix its own `fix:` commit. Three specific instances:

1. **Mapping before debugging.** Codex traced `GET /playlists/<id>/songs` from the blueprint to the service to the model and committed the codebase map (`5d75c5e`) before any service file changed.
2. **Using the duplicate count as a clue.** On the seeded database, `GET /songs/search?q=Anthem` returned *Crown Heights Anthem* three times with the same ID. Codex noticed that the song has exactly three tags. That pointed at the `song_tags` join rather than the title and artist filters.
3. **A side-effect check that found a second defect.** To confirm the playlist fix, Codex added songs through the real `POST /playlists/<id>/songs` endpoint rather than only through direct inserts. The first insert into an empty playlist failed with `NOT NULL constraint failed: playlist_entries.position`. That led to a separate fix.

**Claude (Anthropic): audit and correction.** Codex reached its usage limit before pushing, so I asked Claude to audit the unpushed branch. Claude made these changes:

- **Split a bundled commit.** Codex's last commit combined two different fixes: the `songs[:-1]` read bug and the `position` bug in the add path. Claude split it into `1df6a92` and `37f2b20` and checked that the final file tree is byte-identical to Codex's version.
- **Checked each fix commit in isolation.** Claude reran each fix commit's tests against that commit's parent and against the commit itself. Each commit removes exactly its own failures (see [Regression tests](#regression-tests)).
- **Reran the scenarios over live HTTP.** Claude ran the scenarios against freshly seeded databases, once on the original code and once on the fixed branch (see [Live HTTP verification](#live-http-verification)).
- **Re-verified before submission.** On 2026-11-27 Claude reran the suite (23 passed). It also repeated the red run, with the final tests on the original `main` code, and got the same 10 failures listed below.
- **Restructured this document.** Claude gave every issue the five required RCA fields and expanded the codebase map with a request-flow diagram. It also fixed a sentence that credited me with choosing the 30-minute feed window. Codex made that choice, based on the comments in `seed_data.py`.

## How I ran the bug hunt

I treated every user report as unconfirmed until it was reproduced, and I held each fix to the same acceptance criteria. Rules 1, 2 and 7 were part of my instructions to Codex from the start. I applied the full list when I had Claude audit the finished branch.

1. **Map before debugging.** The architecture map below was committed (`5d75c5e`) before any service file changed. Navigation started from the route a user would hit and followed the data flow, instead of jumping to code that merely looked suspicious.
2. **Reproduce on the original code.** Each issue needed either a failing test or an observed HTTP response on `main` before anything changed. The app ran only through `FLASK_APP=app:create_app flask run`, the way the project is meant to be started.
3. **Name the exact cause.** A root cause had to point at the specific condition, query or statement and explain *why* it produced the reported symptom.
   - Issue 1: `today.weekday() != 6` sends every Saturday→Sunday gap to the reset branch.
   - Issue 3: an outer join emits one row per tag.
   - Issue 5: `songs[:-1]` drops the highest position.
4. **Fix the cause, not the symptom.**
   - The search fix removes the unused join rather than hiding duplicates with `.distinct()`.
   - The feed fix takes its 30-minute window from the seed script's own definition of "listening now" instead of an arbitrary number. It also adds the missing upper bound, so future-dated events no longer count.
5. **A regression test that fails first.** Every issue has a test that fails on `main` and passes after its fix. The per-commit table under [Regression tests](#regression-tests) shows each `fix:` commit removing only its own failures.
6. **Named side-effect checks.** Each fix lists the neighbouring behaviour it could break and how that was checked. Examples:
   - the streak function's same-day and multi-day-gap branches;
   - the activity feed, which must stay unfiltered by recency;
   - every other caller of `create_notification()`, which keeps its behaviour because the new `commit` parameter defaults to `True`.
7. **One fix per commit.** Each issue has its own `fix:` commit, so it can be reviewed or reverted on its own.

That standard is what surfaced the sixth defect. The Issue 5 fix was checked through the real `POST /playlists/<id>/songs` endpoint rather than only through direct database inserts, and that exposed the `NOT NULL position` crash in the add path.

## Codebase map

Codex prepared this map on the original `6c22b3d` code and committed it before changing any service (`5d75c5e`). Claude later added the request-flow diagram and the four-layer summary during its audit.

`app.py` owns the SQLAlchemy extension. Its `create_app()` factory configures SQLite (from `DATABASE_URL`, default `sqlite:///mixtape.db`), registers four Flask blueprints and creates the tables. A request flows through four layers: a URL prefix selects a blueprint, a route parses the request, a service applies the business rules, and the models serialize the data that comes back.

```
HTTP request
  └─ app.py: create_app() → blueprint by URL prefix
       ├─ /songs      → routes/songs.py      → search_service, notification_service.rate_song, streak_service
       ├─ /playlists  → routes/playlists.py  → playlist_service, notification_service.add_to_playlist
       ├─ /users      → routes/users.py      → streak_service.get_streak, notification_service.get_notifications
       └─ /feed       → routes/feed.py       → feed_service
                              └─ models.py (User, Song, Tag, ListeningEvent, Rating, Notification, Playlist)
                                   ├─ song_tags         (Song ↔ Tag association)
                                   ├─ friendships       (User ↔ User association)
                                   └─ playlist_entries  (Playlist ↔ Song, plus position, added_by, added_at)
```

| Area | Responsibility |
| --- | --- |
| `models.py` | Stores users, songs, tags, listening events, ratings, notifications and playlists. Association tables connect friends and song tags. Playlist membership also records position, contributor and date. Models serialize their public fields through `to_dict()`. |
| `routes/songs.py`, `routes/playlists.py` | Parse query strings and JSON for song search, listening, ratings and playlist membership. They call the matching services and turn results or `ValueError`s into HTTP responses. |
| `routes/feed.py`, `routes/users.py` | Expose friends' recent listening, the activity feed, streak totals and notifications for a user. |
| `services/` | The streak and feed services work with listening events. Search matches songs by title or artist. The notification service handles the side effects of ratings and playlist additions. The playlist service reads metadata and position-ordered membership. |
| `seed_data.py`, `tests/` | The seed script loads a local demonstration catalog. Pytest fixtures use temporary in-memory SQLite data, so the tests run independently of that catalog. |

**End-to-end example:** `GET /playlists/<id>/songs` enters `routes/playlists.py:get_songs()`. That calls `services/playlist_service.py:get_playlist_songs()`, which loads the `Playlist`, joins `Song` to `playlist_entries` for that playlist and orders by `position`. The route returns `{"songs": [...], "count": n}` built from `Song.to_dict()`.

## Root cause analysis

### Issue 1: "My listening streak keeps resetting"

Commit `d5aa732 fix: preserve listening streaks across Sunday`

1. **Reproduction steps.**
   1. On `main`, run `pytest tests/test_streaks.py`.
   2. `test_streak_increments_on_sunday` calls `update_listening_streak()` for Saturday 2024-06-15 and then Sunday 2024-06-16 (UTC).
   3. The test expects a streak of 2. It fails with `assert 1 == 2` because the Sunday listen reset the streak. The other four streak tests pass: new user, Monday→Tuesday increment, same-day repeat and skipped day. So the failure is specific to Sunday.
2. **Navigation strategy.** Codex started from the user action, not the service file. The chain is `POST /songs/<song_id>/listen` → `routes/songs.py:listen()` → `services/streak_service.py:record_listening_event()`. That function stamps `now = datetime.now(timezone.utc)` and calls `update_listening_streak(user, now)`. Only Sunday failed, which suggested day-of-week logic rather than date arithmetic. Codex checked in this order:
   - **Timezone handling.** A naive `last_listened_at` is given UTC `tzinfo`, so neither date shifts across midnight.
   - **Day gap.** `days_since_last = (today - last_date).days` is 1 for Saturday→Sunday.
   - **Branch condition.** This is where the extra weekday clause appeared.
3. **Root cause.** The increment branch reads `elif days_since_last == 1 and today.weekday() != 6:`. Python's `date.weekday()` returns 6 for Sunday. So on every Sunday a valid one-day gap fails this condition and falls through to `else: user.listening_streak = 1`. The function's docstring rules never mention weekdays.
4. **Fix description.** Removed the `today.weekday() != 6` clause. The streak now increments whenever `days_since_last == 1`.
5. **Side-effect check.**
   - The other branches are unchanged. Same-day listens (`days_since_last == 0`) still return early without double-counting. A gap of two or more days still resets to 1. A first listen still starts at 1.
   - All five tests in `tests/test_streaks.py` pass.
   - `grep -rn weekday services routes` finds no other weekday logic, so nothing else depended on a Sunday reset.
   - Over live HTTP, a user who last listened yesterday went from a streak of 3 to 4.

### Issue 2: "Friends Listening Now shows people from yesterday"

Commit `a61a4ad fix: bound the listening-now feed to the last 30 minutes`

1. **Reproduction steps.**
   1. On `main`, run `pytest tests/test_feed.py`. It freezes `feed_service.datetime` at 2024-06-16 10:00 UTC.
   2. It inserts one friend listening event at a time and calls `GET /feed/<user_id>/listening-now`.
   3. On the original code, a friend's listen from 22:00 the previous evening (12 hours old) is returned as "listening now".
   4. A listen 30 minutes and 1 second old is also returned, and so is a listen dated 1 second in the future.
   5. The seeded app shows the same bug live. On `main`, `GET /feed/<kenji id>/listening-now` returns `nova`, whose latest listen was 120 minutes earlier. `darius` and `simone` also see `nova` at 120 minutes. `seed_data.py` marks that event as one that should not appear.
2. **Navigation strategy.** Codex traced `routes/feed.py:listening_now()` → `services/feed_service.py:get_friends_listening_now()`.
   - **Ruled out the friend filter and deduplication.** The friend filter (`ListeningEvent.user_id.in_(friend_ids)`) and the "latest song per friend" loop both behaved correctly: strangers stayed out and each friend appeared once.
   - **Found the time logic.** The only time-dependent code was `cutoff = datetime.now(timezone.utc) - RECENT_THRESHOLD` with `RECENT_THRESHOLD = timedelta(hours=24)`.
   - **Compared with the activity feed.** `get_activity_feed()` is documented as "not filtered by recency", so recency belongs only to listening-now.
   - **Found the intended window.** `seed_data.py` labels events "within the past 30 minutes" as the ones that "should appear in 'listening now'". It labels its 2-hour-and-older events as ones that "should NOT appear".
3. **Root cause.** A 24-hour cutoff turns "listening now" into "listened at some point in the last day", so last night's listens qualify. The filter also had no upper bound (`listened_at >= cutoff` only), so an event stamped in the future by clock skew also counted as current.
4. **Fix description.** Changed `RECENT_THRESHOLD` to `timedelta(minutes=30)`. The fix computes `now` once and filters with `ListeningEvent.listened_at.between(cutoff, now)`. The 30-minute window comes from the seed script's own definition of "listening now".
5. **Side-effect check.**
   - **Window boundaries.** Exactly 30 minutes is still included (`between` is inclusive) and 30 minutes 1 second is excluded.
   - **Activity feed unchanged.** The 12-hour-old event still appears in `/feed/<id>/activity`, which the test asserts.
   - **Deduplication unchanged.** Two recent listens from one friend still yield only their latest song.
   - **Strangers excluded.** A stranger's listen stays out.
   - **No other users of the threshold.** `RECENT_THRESHOLD` is only used in this function.
   - All six feed tests pass.

### Issue 3: "The same song keeps showing up twice in search"

Commit `062838d fix: return each matching song once regardless of tags`

1. **Reproduction steps.**
   1. Seed the database with `python seed_data.py`, then start the app with `FLASK_APP=app:create_app flask run`.
   2. Call `GET /songs/search?q=Anthem`. On `main` it returned 3 results, all with the same song ID and the tags `rap`, `hip-hop` and `boom bap`.
   3. In the test suite, `test_search_no_duplicates_multi_tag_song` also fails (3 results instead of 1), while the single-tag and no-tag tests pass. The number of copies follows the number of tags.
2. **Navigation strategy.** Codex traced `routes/songs.py:search()` → `services/search_service.py:search_songs(query)`.
   - **Checked the WHERE clause first.** It only references `Song.title` and `Song.artist`, so tags cannot cause a match.
   - **Then checked the FROM clause.** It contains `.outerjoin(song_tags, Song.id == song_tags.c.song_id)`.
   - **Checked where the tags in the output come from.** In `models.py`, `Song.to_dict()` loads tags through the `Song.tags` relationship, so the join contributes nothing to the response.
   - **Noted why the duplicates are visible.** Upstream commit `dc87e8c` moved this query to SQLAlchemy 2.0 `select()` "so Bug #3 duplicates actually surface". With `session.execute(select(Song)).scalars()`, each joined row becomes its own result.
3. **Root cause.** The outer join to `song_tags` produces one row per (song, tag) pair. A song with three tags therefore matches three times, and `.scalars().all()` returns all three rows.
4. **Fix description.** Removed the unnecessary outer join and the now-unused `Tag` and `song_tags` imports. The query selects `Song` filtered by title or artist. Removing the join is simpler and cheaper than adding `.distinct()`, because the join had no purpose in a query that never filters on tags.
5. **Side-effect check.**
   - **Tags still in the response.** Each result still includes its full tag list, because `to_dict()` loads tags independently.
   - **Untagged songs still found.** Removing an *outer* join cannot drop them.
   - **Case-insensitive matching unchanged.** `ilike` is untouched.
   - **Distinct songs with the same title both return.** A new test adds an untagged cover with the same title by a different artist, and both are returned. The fix deduplicates rows, not titles.
   - All six search tests pass.
   - Live, `?q=Anthem` now returns 1 result.

### Issue 4: "I got notified when a friend added my song to a playlist but not when they rated it"

Commit `7916b8d fix: notify the sharer when another listener rates a song`

1. **Reproduction steps.**
   1. Seed the database and start the app.
   2. As `darius`, call `POST /songs/<nova's song id>/rate` with `{"user_id": "<darius id>", "score": 4}`. It returns 201 and the rating is saved.
   3. Call `GET /users/<nova id>/notifications`. On `main` the count stayed at 1 (the seeded notification) and no `song_rated` entry appeared.
2. **Navigation strategy.** The issue compares a path that works (playlist add) with one that doesn't (rating), so Codex read both side by side.
   - **Rating path:** `routes/songs.py:rate()` → `services/notification_service.py:rate_song()`.
   - **Playlist path:** `routes/playlists.py:add_song()` → `notification_service.add_to_playlist()`.
   - **The difference.** `add_to_playlist()` ends with `create_notification(...)`, guarded by `song.shared_by != added_by_user_id`. `rate_song()` validates the score, song and rater, then inserts or updates the `Rating`, commits and returns. It never calls `create_notification`.
   - **Nothing downstream could fill the gap.** `routes/users.py:notifications()` only reads persisted `Notification` rows through `get_notifications()`, so a 201 from the rating route cannot produce a notification by itself.
3. **Root cause.** `rate_song()` has no notification side effect. The rating saves successfully, but no `Notification` row is ever created for the song's sharer.
4. **Fix description.**
   - **New ratings notify the sharer.** In the new-rating branch of `rate_song()`, when the rater is not the sharer (`song.shared_by != user_id`), the code creates a `song_rated` notification whose body names the rater, the song and the score.
   - **One transaction.** `create_notification()` gained a keyword-only `commit` parameter that defaults to `True`. `rate_song()` passes `commit=False`, so the rating and its notification commit together in one transaction.
5. **Side-effect check.**
   - **Edits don't re-notify.** Changing an existing rating from 4 to 5 keeps the same rating ID and does not send a second notification. This was a deliberate choice to avoid spamming the sharer when someone adjusts a rating.
   - **No notification for self-ratings or invalid scores.** Rating your own song creates none. An invalid score (6) returns 400 and creates nothing.
   - **Other callers unaffected.** All existing `create_notification()` callers keep their behavior because `commit` defaults to `True`.
   - Both notification tests pass.
   - Live, the sharer's count went from 1 to 2 with `"darius rated your song 'Midnight Drive' 4/5."`

### Issue 5: "The last song in a playlist never shows up"

Commit `1df6a92 fix: return the final song when reading a playlist`

1. **Reproduction steps.**
   1. Seed the database and start the app.
   2. Each seeded playlist has 7 rows in `playlist_entries`.
   3. On `main`, `GET /playlists/<id>/songs` returned `count: 6` for all three playlists.
   4. In the tests, `test_playlist_returns_all_songs` (5 inserted, 4 returned) and `test_playlist_returns_songs_in_order` (stops at Track 4) both fail.
2. **Navigation strategy.** Codex traced `routes/playlists.py:get_songs()` → `services/playlist_service.py:get_playlist_songs()`.
   - **Checked the query first.** It joins `Song` to `playlist_entries`, filters by `playlist_id` and orders by `position` ascending. Its `.all()` result contained all 7 rows.
   - **Then checked the return statement**, which is where rows were lost. The function's own docstring says it "returns all songs in the playlist".
3. **Root cause.** The return statement is `[song.to_dict() for song in songs[:-1]]`. The slice `[:-1]` drops the final element. Because results are ordered by ascending position, the dropped song is always the one with the highest position, which is the most recently added.
4. **Fix description.** The return statement now serializes the full list: `[song.to_dict() for song in songs]`.
5. **Side-effect check.**
   - An empty playlist still returns `[]`.
   - Order is still ascending by position.
   - `get_playlist()` (metadata) and `get_user_playlists()` don't use this function, so they are unaffected.
   - All four playlist tests pass.
   - Live, every seeded playlist returns 7 of 7 songs.

### Additional defect found during the Issue 5 side-effect check: adding a song to a playlist over HTTP failed

Commit `37f2b20 fix: record position and contributor when adding a playlist song`

1. **Reproduction steps.**
   1. On `main`, create an empty playlist.
   2. Call `POST /playlists/<id>/songs` with `{"song_id": ..., "added_by": ...}`.
   3. The request fails with `sqlite3.IntegrityError: NOT NULL constraint failed: playlist_entries.position`. Live against the seeded database, the request returned HTTP 500 and the song was not added.
2. **Navigation strategy.** Codex traced the write path:
   - **The call chain.** `routes/playlists.py:add_song()` → `services/notification_service.py:add_to_playlist()`, which appends with `playlist.songs.append(song)`.
   - **The association table.** In `models.py`, `Playlist.songs` uses `secondary=playlist_entries`, and that table declares `position` and `added_by` as `nullable=False`.
   - **Why the seeded data hid it.** `seed_data.py` inserts entries with explicit positions, so it never exercised this path.
3. **Root cause.** When SQLAlchemy writes through a `secondary` relationship, it only fills the two foreign-key columns. It cannot supply `position` or `added_by`, so every add through the API violates the NOT NULL constraints.
4. **Fix description.** `add_to_playlist()` now inserts directly into `playlist_entries` with an `INSERT … SELECT`. That statement:
   - **Computes the position.** It uses `COALESCE(MAX(position), 0) + 1` for that playlist, which gives 1 for an empty playlist.
   - **Records the contributor.** `added_by` is filled with the adding user.
   - **Skips duplicates.** The row is only inserted if the song is not already in the playlist.

   The sharer is notified only when a row was actually inserted, and the membership and notification commit together.
5. **Side-effect check.**
   - **Order and contributor are correct.** Adding two songs to an empty playlist reads them back in order with positions 1 and 2 and the correct `added_by`.
   - **Retries don't duplicate.** Re-adding the first song keeps 2 memberships and 2 notifications. This differs from the original code, which would have sent a duplicate notification on a retry.
   - Live, adding a song to a seeded 7-song playlist returned 201, and the song appeared as the 8th and last entry.

## Regression tests

Every issue has at least one regression test that fails on the original code and passes after its fix. Some issues also have guard tests, which pass on both versions and protect behavior the fix must not break.

| Issue | Regression test (fails on `main`) | Guard tests (pass on both) | Origin |
| --- | --- | --- | --- |
| 1 | `test_streaks.py::test_streak_increments_on_sunday` | the other four streak tests | Starter |
| 2 | `test_feed.py::test_listening_now_window` cases for 12 h old, 30 min 1 s old, and 1 s in the future | same test for exactly 30 min and 0 s old; `test_listening_now_shows_only_each_friends_latest_song` | Added by Codex |
| 3 | `test_search.py::test_search_no_duplicates_multi_tag_song` (starter), `test_same_title_keeps_distinct_recordings_and_all_tags` (added) | single-tag, no-tag, match and no-match search tests | Starter and Codex |
| 4 | `test_notifications.py::test_rating_notifies_the_sharer_once` | `test_own_song_and_invalid_score_do_not_send_notifications` | Added by Codex |
| 5 | `test_playlists.py::test_playlist_returns_all_songs`, `test_playlist_returns_songs_in_order` | `test_empty_playlist_returns_empty_list` | Starter |
| Add path | `test_playlists.py::test_added_songs_are_visible_in_order_and_notify_the_sharer` | none | Added by Codex |

**Red on the original code.** With the final test suite checked out on top of the original `main` services, 10 tests fail and 13 pass:

```
FAILED tests/test_feed.py::test_listening_now_window[age0-0] - assert 1 == 0
FAILED tests/test_feed.py::test_listening_now_window[age1-0] - assert 1 == 0
FAILED tests/test_feed.py::test_listening_now_window[age4-0] - assert 1 == 0
FAILED tests/test_notifications.py::test_rating_notifies_the_sharer_once
FAILED tests/test_playlists.py::test_playlist_returns_all_songs
FAILED tests/test_playlists.py::test_playlist_returns_songs_in_order
FAILED tests/test_playlists.py::test_added_songs_are_visible_in_order_and_notify_the_sharer
FAILED tests/test_search.py::test_search_no_duplicates_multi_tag_song
FAILED tests/test_search.py::test_same_title_keeps_distinct_recordings_and_all_tags
FAILED tests/test_streaks.py::test_streak_increments_on_sunday - assert 1 == 2
10 failed, 13 passed
```

**Each fix turns only its own tests green.** The final suite was run against each fix commit's parent and then against the commit itself:

| Fix commit | Parent | Commit |
| --- | --- | --- |
| `d5aa732` streak | 10 failed, 13 passed | 9 failed, 14 passed |
| `a61a4ad` feed | 9 failed, 14 passed | 6 failed, 17 passed |
| `062838d` search | 6 failed, 17 passed | 4 failed, 19 passed |
| `7916b8d` rating notification | 4 failed, 19 passed | 3 failed, 20 passed |
| `1df6a92` playlist read | 3 failed, 20 passed | 1 failed, 22 passed |
| `37f2b20` playlist add | 1 failed, 22 passed | **23 passed** |

**Green on the branch:** `pytest tests/` → `23 passed`.

## Live HTTP verification

Claude seeded a fresh SQLite database for each run and started the app with `FLASK_APP=app:create_app flask run --port 5050`. On my Mac, port 5000 is held by the AirPlay Receiver, so the run used `--port` and kept the default `127.0.0.1` host. The same requests ran against the original code and the fixed branch:

| Check | Original `main` | `bugfix/mixtape` |
| --- | --- | --- |
| `GET /songs/search?q=Anthem` | 3 results, 1 unique ID | 1 result |
| `GET /playlists/<id>/songs` (7 entries each) | 6, 6, 6 | 7, 7, 7 |
| Rate another user's song, then read their notifications | count 1 → 1 | count 1 → 2 (`song_rated`) |
| `POST /playlists/<id>/songs` with a new song | HTTP 500 | HTTP 201, new song listed last |
| `GET /feed/<user>/listening-now` for kenji, darius, simone | 1, 2, 2 entries (each includes nova at 120 min) | 0, 1, 1 entries (only listens from the last 30 min) |
| `POST /songs/<id>/listen` after yesterday's listen (Thursday) | streak 3 → 4 | streak 3 → 4 |

The streak check was run on a Thursday, so both versions behave the same there. The Sunday case is covered by the regression test.

## Commit history

```
$ git log --oneline main..bugfix/mixtape
37f2b20 fix: record position and contributor when adding a playlist song
1df6a92 fix: return the final song when reading a playlist
7916b8d fix: notify the sharer when another listener rates a song
062838d fix: return each matching song once regardless of tags
a61a4ad fix: bound the listening-now feed to the last 30 minutes
d5aa732 fix: preserve listening streaks across Sunday
5d75c5e docs: map Mixtape request and data flow before debugging
```

The `docs:` commits that complete this document come after these commits. The full branch history, including those commits, is on GitHub: [commits on `bugfix/mixtape`](https://github.com/WestK25/ai201-p5-mixtape-starter/commits/bugfix/mixtape).

This screenshot shows `git log --oneline --decorate -10` on `bugfix/mixtape` at `d2252dd`, in sync with `origin/bugfix/mixtape`. It was taken before the commit that adds it.

![Project 5 bugfix branch commit history](docs/P5_Git_Commit_History.png)

## How to run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python seed_data.py
FLASK_APP=app:create_app flask run        # add --port 5050 if port 5000 is busy
pytest tests/
```
