"""Multi-stream: several streams at once, each in its own player window."""



class CollabApi:

    # ---- multi-stream ("collab"): several streams, each in its own player, optionally stuck together
    def collab_launch(self, streams, quality=None, layout=None, sound_keys=None, chat="none", add_to=None,
                      follow_click=False, glued=True):
        """glued: the windows move / resize / minimize together (off: each window on its own).
        sound_keys: the streams that start with sound (any number). follow_click: clicking a
        player window gives it the sound and mutes the others."""
        """streams: list of stream dicts. add_to: an existing collab id or a playing session id to join."""
        from core.playback.collab import CollabGroup
        import uuid as _uuid
        a = self._app
        layout = layout or a.settings.get("collab_layout", "side")
        group = a.collabs.get(add_to) if add_to else None
        existing = []
        if add_to and group is None and add_to in a.streams.sessions:
            existing = [a.streams.sessions[add_to]]          # turn a playing stream into a collab
        gid = group.id if group else _uuid.uuid4().hex[:8]
        # which streams have sound: the ones chosen in the dialog (a new collab with none chosen: the first)
        keys = [x.stream.get("key") for x in existing] + [st.get("key") for st in streams]
        if isinstance(sound_keys, str):
            sound_keys = [sound_keys]
        sound = {k for k in (sound_keys or []) if k in keys}
        if not sound and not group and keys:
            sound = {keys[0]}
        first_sound = next((k for k in keys if k in sound), None)

        def setup(sess):
            sess.collab = gid
            sess.skip_choose = True
            has_sound = sess.stream.get("key") in sound
            sess.muted = not has_sound
            sess.extra_player_args = f"--input-ipc-server={sess.ipc_name}" + ("" if has_sound else " --mute=yes")
            if chat == "separate":
                sess.open_chat, sess.chat_docked = True, False
            elif chat == "docked" and sess.stream.get("key") == first_sound:
                sess.open_chat, sess.chat_docked = True, True
            else:
                sess.open_chat = False

        new_sids = []
        for st in streams:
            if a.streams.find(st.get("key")):
                continue                                     # already playing
            new_sids.append(a.streams.launch(st, quality, setup=setup, embed=False)["id"])
        for x in existing:
            setup(x)
            x.change_quality(x.quality)                      # restart its player with the collab options
        main_sid = next((x.id for x in existing + [a.streams.sessions[i] for i in new_sids]
                         if x.stream.get("key") == first_sound), None)
        if group:
            for sid in new_sids:
                group.add(sid)
        else:
            group = CollabGroup(a, gid, [x.id for x in existing] + new_sids, layout,
                                main_sid or ([x.id for x in existing] + new_sids or [None])[0], follow_click, glued)
            a.collabs[gid] = group
            group.start()
        a.emit("collab", group.to_dict())
        return group.to_dict()


    def collab_set_mute(self, gid, sid, mute):
        g = self._app.collabs.get(gid)
        if g:
            g.set_mute(sid, mute)
        return True


    def collab_set_volume(self, gid, sid, volume):
        g = self._app.collabs.get(gid)
        if g:
            g.set_volume(sid, volume)
        return True


    def collab_set_follow(self, gid, on):
        g = self._app.collabs.get(gid)
        if g:
            g.set_follow_click(on)
        return True


    def collab_set_glued(self, gid, on):
        g = self._app.collabs.get(gid)
        if g:
            g.set_glued(on)
        return True


    def collab_set_layout(self, gid, layout):
        g = self._app.collabs.get(gid)
        if g:
            g.set_layout(layout)
            self._app.emit("collab", g.to_dict())
        return True


    def collab_close(self, gid):
        g = self._app.collabs.get(gid)
        if g:
            g.close_all()
        return True


    def collabs(self):
        return [g.to_dict() for g in self._app.collabs.values()]
