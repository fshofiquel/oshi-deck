"""Music page: the song library, the player (hidden mpv), playlists and liked songs (js/music.js)."""


class MusicApi:
    def music_library(self):
        """{songs: [{id, video_id, start, end, name, artist, art, channel_key, channel, stream_title, date}] newest first,
        status: {channels_done, channels_total, busy}, holodex: bool (an API key is set)}"""
        a = self._app
        lib = a.songs.library()
        return {"songs": lib["songs"], "status": lib["status"], "holodex": bool(a.holodex.key())}

    def music_play(self, song_ids, index=0):
        """Play these songs (library ids) as the queue, starting at position `index` of the list given."""
        ids = [str(i) for i in song_ids or []]
        found = self._app.songs.by_id(ids)
        songs, start = [], 0
        for n, i in enumerate(ids):
            if i in found:
                if n == int(index or 0):
                    start = len(songs)
                songs.append(found[i])
        return self._app.music.play(songs, start)

    def music_radio(self):
        """Oshi radio: an endless queue weighted by your stars."""
        return self._app.music.start_radio()

    def music_enqueue(self, song_ids, next=False):
        """Add songs to the end of the queue, or right after the current one (next=True)."""
        found = self._app.songs.by_id([str(i) for i in song_ids or []])
        songs = [found[str(i)] for i in song_ids or [] if str(i) in found]
        return self._app.music.enqueue(songs, bool(next))

    def music_state(self):
        return self._app.music.state()

    def music_cmd(self, name, value=None):
        """pause (value: true / false / none = toggle), next, prev, seek (seconds into the song), volume (0-100),
        shuffle (bool), repeat ("off" / "all" / "one"), stop, remove (queue position), clear (after the current song)."""
        m = self._app.music
        if name == "pause":
            return m.toggle_pause(value)
        if name == "next":
            return m.next()
        if name == "prev":
            return m.prev()
        if name == "seek":
            return m.seek(value)
        if name == "volume":
            return m.set_volume(value)
        if name == "shuffle":
            return m.set_shuffle(value)
        if name == "repeat":
            return m.set_repeat(value)
        if name == "stop":
            return m.stop()
        if name == "remove":
            return m.remove(value)
        if name == "jump":
            return m.jump(value)
        if name == "clear":
            return m.clear()
        return m.state()

    # ---- playlists
    def playlists(self):
        """{playlists: [{id, name, songs: [song ids], created}], liked: [song ids]}"""
        return self._app.playlists.all()

    def playlist_save(self, pl):
        """Create (no id) or update ({id, name, songs}) a playlist. -> the saved playlist."""
        return self._app.playlists.save(pl)

    def playlist_delete(self, pid):
        return self._app.playlists.delete(pid)

    def song_like(self, song_id, on=True):
        """-> the liked song ids (newest first)."""
        return self._app.playlists.set_liked(str(song_id), bool(on))
