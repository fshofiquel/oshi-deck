# Changelog

Versions: the last number = fixes and small tweaks, the middle number = a batch of new features,
the first number = a milestone (2.0 when we call it). Versions 1.2.0 - 1.14.0 were released without
numbers at the time and numbered afterwards from the project history.

## 2.10.2 - 2026-12-03
- **Pop out without a gap**: the video keeps playing in the app while your mpv window loads; the moment the window plays, it takes over (videos at the exact second, same volume) and the app's player closes. The same for "Play here instead". If the window doesn't start, the video here just keeps playing and you get a message.
- **The chat stays on the watch page when you pop out** (it disappeared).
- **Launch in mpv window**: new in a stream's right-click menu - plays in your normal mpv window with the watch page (chat, description, "Play here instead") in the app.
- **Streams that just ended**: while YouTube is still processing a stream, nothing can play it yet (mpv's loader worked ~80 s and failed). The watch page now says so after a few seconds, with Open on YouTube.

## 2.10.1 - 2026-12-03
- **Pop out = the normal mpv window**: "Pop out" (under the video, in the player's right-click menu and on the mini player strip) now opens the stream / video in your normal mpv window - videos continue at the same second, live streams rejoin live, same quality, no quality question. The watch page keeps the chat and offers **Play here instead**. The always-on-top pop-out box from 2.9.0 is gone.
- **No more blank player**: the video area no longer turns black while a stream is still starting - the spinner and the quality buttons stay visible and clickable until the video actually plays.
- **Play again works** after the player closed (it restarts the stream the page showed, in the quality it had); Try again continues where it stopped (Replay starts over); restarts never ask for the quality again.
- Popping out no longer opens a second chat window next to mpv (the page keeps the chat); a closed player no longer comes back as a "Finished" leftover on the watch page; "Play here instead" no longer adds an extra Back step; Pop out waits until the player runs (so the picked quality is kept).

## 2.10.0 - 2026-12-03
- **Mini player strip**: a thin line just above the tray for whatever plays in the app - the video, the stream or the music - while the app itself isn't in front (minimized, in the tray or behind other windows). Play-pause, a LIVE badge or back / forward 10 s (music: previous / next song), the talent and the title (scrolls when you hover it), the time, pop out and stop. Drag it anywhere (it snaps to the screen edges and remembers the spot); double-click opens the app. It hides while the video is popped out and while a game or other app is fullscreen, and follows the theme. Switch it off in Settings > Gui (Integration) or the tray icon's menu.

## 2.9.2 - 2026-12-03
- **No chat switch on the watch page**: HyperChat / LiveTL is lighter than YouTube's own chat, so the page just uses your choice from Settings ("Use LiveTL in the chat window") or the setup wizard.

## 2.9.1 - 2026-12-03
- **Picking the quality works on the watch page**: with "confirm quality before launch" on, a live stream sat on "Starting the player..." (the quality dialog was closed for the watch page). The quality buttons, "Make this my default" and Launch / Cancel now show inside the video area (Enter launches), and the old dialog no longer pops up over the watch page.
- **The HyperChat | YouTube switch really switches right away** (it asked to restart the app): turning HyperChat / LiveTL on or off at start-up works again too.

## 2.9.0 - 2026-12-03
- **One watch page for everything**: live streams and videos (YouTube and Twitch) all play inside the app now, in a new layout - the video and the **chat side by side**, the title, channel and buttons below (the menu shrinks to icons on this page; its search icon opens the search). Multi-stream / collab windows stay as they were.
- **The chat is part of the page**: live chat, or the chat replay for videos, with a **HyperChat | YouTube** switch (HyperChat / LiveTL or YouTube's plain chat - switches right away) and a button to pop the chat out into its own window.
- **Pop out**: the playing video moves into a small always-on-top window - **seamlessly, no reload** - and back with "Back into the app" (or by closing that window). From the button under the video, or right-click > Pop out.
- **Taskbar buttons**: hover Oshi Deck's taskbar icon for back 10 s / play-pause / forward 10 s while something plays in the app.
- **Windows media controls**: the app's player and music show up in Windows' media card (Quick Settings / volume) and react to your keyboard's media keys (mpv 0.38 or newer). Taskbar media widgets that read Windows' media sessions show it too.
- Setup wizard: a new **Chat** step (HyperChat / LiveTL or plain YouTube chat).
- Settings: "Open videos / live streams in the app" are gone (everything opens in the app now).

## 2.8.5 - 2026-12-03
- **Right-click on the in-app video opens the player's own menu** (instead of mpv's general menu from your mpv settings): Play / Pause, Loop, Playback speed, Quality, Subtitles, Copy video URL, Copy URL at current time, Open on YouTube, Mini player, Theater mode, Fullscreen, Clip, Screenshot, Stats for nerds. It opens at the cursor; right-click again or click elsewhere to close it.
- **Fix: opening the chat for a video playing in the app** made a chat window flash up and disappear - the app tried to dock it to a player window that an in-app video doesn't have. It now opens as a normal chat window.
- The setup wizard offers your YouTube subscriptions (and a backup) to bring in who you follow; the Livestream Monitor import is no longer shown.

## 2.8.4 - 2026-12-02
- **The Talents page's wall of filter chips is folded**: the ~50 "Company > Group" chips sit behind a **Groups** button (click to open / close - remembered); All, Oshi only, the companies, languages and YouTube / Twitch stay in one short row. A group you picked stays visible while folded. Pages with only a few groups (e.g. Live) show them as before.
- Company, group and platform logos aren't part of the source code any more (they're trademarks): without the image files the app shows the names, and platform icons from its icon font.

## 2.8.3 - 2026-12-02
- **Talent name logos found for many more talents** (Tokino Sora, AZKi, Mori Calliope, holoX, ReGLOSS, FUWAMOCO, HOLOSTARS...): the Hololive Fan Wiki marks talents with YouTube's artist badge differently, and the app didn't recognise that, so it noted "no logo". It's recognised now (still only when the page's channel is exactly yours), and the talents it missed are looked up again right away - the logos fill in over the next few minutes.
- **Smoother Live page**: it no longer redraws when an update changes nothing you can see (Holodex tags, Spaces, other platforms...), a real change waits until you stop scrolling, and live thumbnails refresh every 10 minutes instead of re-downloading on every check.

## 2.8.2 - 2026-12-02
- **Tweets and community posts are checked much faster**: a full round of tweets now takes ~18 minutes instead of over an hour (5 s between X accounts instead of 25 s - each read only takes ~1 s), community posts ~11 minutes instead of ~22. How often a round runs is unchanged. If X or YouTube ever says "too many requests", the app goes back to the old, slower pace for the next 6 hours by itself.
- **Smoother scrolling on Posts and Home**: new tweets / posts no longer redraw the whole feed every time they arrive - only when something you can see changed (while you're scrolled down they wait behind the "new posts" button, without a redraw).
- Settings > Health: "holodex" is now written "Holodex".

## 2.8.1 - 2026-12-01
- **Search on the Talents page**: a search box above the list filters as you type - by name (also Japanese names), @handle, a linked channel's name, company or group (e.g. "myth", "holox", "@kanata", "nijisanji luxiem"); works with the grouped view, Oshi only and the platform chips. Esc clears it.
- The Talents list's "open the group page" button now sits on the group's heading line.

## 2.8.0 - 2026-12-01
- **Company, branch and group pages.** On a talent's page the "company › group" label is now links: open the company (e.g. hololive production), its branch (hololive, HOLOSTARS, HOLOSTARS English) or the group (Myth, holoX, ReGLOSS...). Each page has the logo and banner, the official links, a short summary from the VTuber wiki, who of them is live or streaming soon, and **every talent** of it - not just the ones you follow - with a **Follow** button. Graduated talents are in a folded "Alumni" section at the bottom.
- **Up to date with hololive's new structure**: the Japanese, Indonesian, English and DEV_IS branches merged into one "hololive" in September 2026 - units are listed like hololive's own site (Gen 0 ... ASOBI★MAWARI-TAI!); HOLOSTARS and HOLOSTARS English stay separate branches.
- Works for every company your talents belong to (NIJISANJI, KAMITSUBAKI, Phase Connect, ...); independents get a page for their group (Requiem, Cosmia, ...). Needs the Holodex API key (Settings) for the full talent lists.
- The Talents list's group headings link to the group's page too.

## 2.7.3 - 2026-12-01
- **Fix: the in-app video could be grabbed and dragged around** inside the page (mpv's "drag the window" feature, which 2.7.1's click fix let through). Click-and-drag on the video does nothing now; the seek bar and volume still drag as before.

## 2.7.2 - 2026-12-01
- **The stream dialog no longer sits in the middle of the screen** while a stream starts: it's a small "Starting <name>..." card in the bottom-right corner (no dark backdrop, the page stays usable; expand for the details, x to stop), and it **closes by itself once the video plays** - the Now playing bar has it from there. The full dialog still opens when it needs you (choosing a quality, an error, a stream that ended) or when you open it from the Now playing bar.

## 2.7.1 - 2026-12-01
- **Fix: the in-app player's controls didn't react** to clicks or keys. mpv switches its own window off when it plays inside another app, so Windows never handed it the mouse or keyboard. The app now switches it back on when the video loads, and clicking the video gives it the keyboard (YouTube keys and your clip keys). Clicking the page gives the keyboard back to the page.

## 2.7.0 - 2026-12-01
- **The in-app video gets a YouTube-style player** drawn right on the video: a soft dark fade at the bottom, the title on top, a red seek bar split into the video's chapters (hover shows the time, the chapter name and a thumbnail preview; click or drag to seek), play / next / volume (slider on hover, scroll wheel) / time with the chapter name, and on the right captions, the settings gear (subtitles, playback speed, quality, clip), mini player, theater mode and fullscreen. The controls fade out when the mouse is still (and stay while paused).
- **Keyboard like YouTube** (click the video first): Space / K play-pause, J / L 10 s back / forward, arrows 5 s and volume, F fullscreen, M mute, Shift+C captions, 0-9 jump to 0-90 %, < > speed, , . frame by frame (paused), T theater, Shift+I mini player, Esc leaves fullscreen. **Your clip keys keep working** in the app: z (A-B loop), e (save clip), mpv-cut's c and i, Alt+z / Ctrl+x / Alt+x.
- **Theater mode**: the video takes the full width (the side column moves below); remembered. **Quality** can be changed from the gear menu and keeps your place.
- Captions: YouTube's subtitles (English / Japanese, also automatic ones) are offered in the menu when the video has them.
- The old control row under the video is gone (everything is on the player now).

## 2.6.3 - 2026-12-01
- **Home: upcoming oshi streams show the day**, not just the time - "Next: Kanata tomorrow 9:00 PM", "on Sat 9:00 PM", "on Dec 12, 9:00 PM" (today's keep just the time) - on the big card, the oshi cards and members streams.
- **Activity button** in the title bar (next to your account): it pulses while the app works in the background; click it for the details - every running job with its own progress bar and current step (e.g. "Collecting songs - 30 of 120 talents"), the last full check, and a link to Health. Click outside or Esc to close.

## 2.6.2 - 2026-12-01
- **In-app video: mpv's own bar is gone** - your uosc player interface no longer draws its timeline / buttons inside the in-app video (the page has the controls). Your clip scripts still load; the separate mpv window is unchanged.
- **Volume sliders**: 0-100 % (full slider = 100 %, like YouTube) instead of 0-130 %, and the bottom bar's slider and the video page's slider for the same video move together.

## 2.6.1 - 2026-12-01
- **Copy sign-in link** (Settings > Accounts, YouTube and Google Drive): after pressing Sign in, a button copies Google's sign-in link - for when your browser shows Google's "400 - malformed" error page (it sends Google more cookies than it accepts). Paste the link into a private window (Ctrl+Shift+P) and sign in there; the app picks it up by itself.

## 2.6.0 - 2026-12-01
- **Videos play inside the app**: clicking a video or past stream opens its own page - your mpv draws the video right in the page (same quality, cookies, watch progress and controls as before), with the title, channel, description, **likes and comments** below and **More from <talent>** / **Chat replay** on the right. Timestamps in the description and comments jump to that moment.
- **Mini player**: leave the page and the video keeps playing in a small box in the bottom-right corner - click its title to go back, x to stop. **Fullscreen** fills the window (Esc to leave).
- **Like and comment** through YouTube's official API with your own Google sign-in - the same Google project as the Drive backups, plus one step: turn on "YouTube Data API v3" there. Settings > Accounts > YouTube (likes & comments).
- Settings > Player: **Open videos in the app** (on) and **Open live streams in the app too** (off - live streams keep their own window and docked chat). If the in-app player can't be used, the page offers the separate window.
- Behind the scenes: Drive backups and YouTube share one Google sign-in implementation (separate sign-ins and token files, as before).

## 2.5.2 - 2026-11-30
- **The thin bar at the top shows all background work**, on every page: the channel check, Holodex tags, oshi marks, the music library's first fill, and Posts / tweets when they're catching up (e.g. after the app was closed a while) - not their small steady refreshes. Work without a known % shows as a sliding stripe.
- **New posts show up right away**: Home's Today feed now reloads when a new community post / tweet arrives (it used to wait until you opened Posts).
- **Settings > Backups > Google Drive: "How to set it up"** shows the steps again (it showed only "...").

## 2.5.1 - 2026-11-30
- **Settings > General > Health** names the song collecting "Music library" and has a row for the **Music player** (working while a song loads / plays; stuck if a song never finishes loading).

## 2.5.0 - 2026-11-30
- **Music** (new, in the menu under Talents): the songs your talents sang in their karaoke and singing streams, from Holodex's setlists - each song plays just its part of the stream, audio only, in the background (a hidden player - no window).
- The Music page: **Oshi radio** (an endless shuffle of your oshi's songs - more stars, more often), **New setlists** (karaoke streams with their songs; Play all), **Your playlists** (make your own; Liked songs), **Most sung**, and **All songs** with a talent filter and sorting. Search by song, artist, talent or stream.
- **The music bar** at the bottom: the song and its stream, like, shuffle / previous / play-pause / next / repeat, seek, volume, Oshi radio and **Up next** (click a song to play it, remove songs, clear, stop).
- Right-click a song: play next, add to the queue, add to a playlist, like, open the stream at that song, open the talent's page.
- The song list is collected in the background the first time (a few minutes; you can already play what's there) and kept up to date - gently: one request every few seconds. Needs your Holodex key (Settings > Accounts). Song data from Holodex.
- Songs of the same stream start right after each other (the stream's audio address is looked up once, ahead of time); the first song of a stream takes a few seconds.

## 2.4.1 - 2026-11-30
- **Home: the Karaoke box is always there** (top of the right side) - with "No karaoke live or coming up this week" when there is none, instead of only appearing when there is.

## 2.4.0 - 2026-11-30
- **One notification per talent**: when a talent goes live on several channels at once (e.g. YouTube and Twitch together) you get one notification - "Kanata is live on YouTube and Twitch" - instead of one per channel or a "2 channels went live". The same for "about to go live".
- **Home: a Karaoke box** at the top of the right side - karaoke streams live now first, then the next 7 days (today's with the time, later ones with the day). Click one to watch.
- **Linking channels: a search box** instead of the long drop-down - type a name or handle, with pictures and platform icons; channels with the same name come first. Paste a channel's link or @handle you don't follow yet to follow and link it in one step.
- **Talents: "Same talent?"** - channels you follow that aren't linked to a talent yet but are named like one (e.g. amanekanata_hololive on Twitch and @AmaneKanata on YouTube): Link with one click, or "Not the same" to hide the suggestion.
- Linking a channel drops its old link to a channel you've since unfollowed (a wrong link from a mis-click no longer comes back).
- Home's time column fits 12-hour times.

## 2.3.4 - 2026-11-30
- **What's new** (Settings > About) shows one version at a time - pick a version from the drop-down (opens on the newest) instead of one long list.
- **A thin bar along the top of the window** shows how far the channel check is, whatever page you're on.

## 2.3.3 - 2026-11-30
- **Volume slider** (player bar): now changes the volume while you drag, and stays where you left it instead of jumping back.
- **Times follow your system's clock format** (12-hour where that's your setting) on Home, the timelines and Calendar.
- **Settings > Accounts**: a cookies.txt you set counts as signed in to YouTube ("YouTube (cookies.txt)"), even when the account name can't be read.
- **Posts**: a tweet video that can't play here is a small bar (poster + "Open on X") instead of a big empty box.
- **Homepage setting** (Settings > General) names its choices like the menu: Home, Live, Live > Upcoming, Live > Big events, Talents...
- **The app opens on Home**: setups that still started on Live (saved before Home existed) move to Home once - pick Live again and it sticks.

## 2.3.2 - 2026-11-30
- **Talents is a compact list**: one line per talent - picture (red ring when live), name or logo, company and generation, what they're doing (live with the title, the next stream's time, graduated...), since when you follow them, their accounts (YouTube / Twitch / X / Kick... - a dot when that account is live; click to open, right-click for its menu) and your oshi stars. Click a column title (Name / Company / Status / Followed since) to sort, again to reverse; fold a company or generation with its arrow (remembered).
- A focused row or tile (Tab) opens with Enter.

## 2.3.1 - 2026-11-30
- **Home**: when several of your oshi are live, the big card takes turns showing each of them (every 8 seconds, paused while your mouse is on it) - arrows and dots to pick one.
- Talent pages: the live stream card no longer fills the whole width; several live accounts sit side by side.
- Settings: "Stream info" removed (the new cards always show the title under the picture).
- Under the hood: code and styles of the old stream cards removed.

## 2.3.0 - 2026-11-30
- **Home is now your daily briefing**: a greeting and what's new since your last visit (new posts, news, videos, outfits), your top live oshi big with Watch and chat next to your other oshi, and one **Today** feed with everything worth seeing - the day's most-liked posts from your talents (oshi first), **official hololive news** (from hololive production's own news feed) and posts of the official hololive accounts on X, **members-only** posts and streams, **new videos** your talents uploaded and new outfits - with filters (Posts / News / Members / Videos) and a dot on what's new. On the right: live & later today, collabs today, birthdays and big events.
- Official accounts shown in the news (Settings key official_x): @hololivetv, @hololive_En, @hololive_Id, @holostars_EN - they need your X sign-in like the Posts feed, and stay out of the Posts page.

## 2.2.1 - 2026-11-30
- **One way to each page**: the slim rail on the left now holds only your oshi (plus add and settings); the menu next to it has Home, Live, Posts, Calendar and Talents. Live's tabs are Live / Upcoming / Big events - Home is the Today overview on its own, no longer also a Live tab or a rail button.
- The list under the menu shows **who's live now** (and who starts within the hour) - "Show everyone" for all you follow.
- Fixed: on a talent page the X (and Kick, bilibili...) icon in Accounts could fill the whole page.

## 2.2.0 - 2026-11-30
- **Player bar with real controls** (the last part of the redesign): while something plays in mpv, the bar at the bottom shows it with its picture, title, channel and quality, and lets you **pause / play**, change the **volume** or **mute**, and for videos **seek** with a time bar (live streams show LIVE). Chat, full controls and stop stay on the bar; with several streams, click one to control it. Works with mpv (the bar stays as before with other players, or when your Streamlink player arguments use templates or quotes the app can't safely add to).

## 2.1.3 - 2026-11-30
- **New look, part 4 - talent pages and the rest**: the **talent page** opens with a banner, a big picture (a red ring when they're live), their name, company, handle and your oshi stars, with Watch live and the other buttons on the right; the Streams tab shows the live stream big, what's coming up next to it, and their recent streams as cards.
- **Today**: your oshi as big picture tiles, "Later today" as a timeline with thumbnails, birthdays and anniversaries as small cards. **Posts**: posts as rounded cards with the new filter chips. **Calendar**: rounded day cells with small talent pills, the toggles as chips.

## 2.1.2 - 2026-11-30
- **New look, part 3 - Settings**: its own view with a category list on the left (and search), one clean column on the right - each setting on one line with its explanation under the name and the control right next to it, no more boxes; **toggle switches** instead of check boxes, choices of 2-4 options as a segmented control. Unsaved changes show a bar at the bottom (Discard / Save). Close settings takes you back to where you were. Toggles work with the keyboard (Space / Enter).

## 2.1.1 - 2026-11-30
- **New look, part 2 - stream cards**: every stream is a modern card - a big rounded thumbnail (LIVE, viewers or start time, karaoke / big event / language / members pills on it), and under it the talent's picture, the title, the channel, the company (with its logo) and generation, your oshi stars and when it started. Collab partners and topics sit below.
- **Filter chips** above Live, Upcoming, Big events and Talents replace the tag list and the provider buttons: All, Oshi, Karaoke, companies, generations, languages, topics, YouTube / Twitch - one click each.
- Talents: the list rows are rounded cards in the same style (more to come with the talent page).

## 2.1.0 - 2026-11-30
- **New look, part 1 - the frame** (the start of the real redesign, after the mock-ups you picked): a slim rail on the far left with Home, Live, Calendar and **your oshi as round avatars** (a red ring when they're live - click one for their talent page) and Settings at the bottom; next to it a navigation column with the logo, search, the pages with their counts, and **everyone you follow** with what they're doing right now (playing..., starts at..., offline), live first. The old title bar and text menu are gone; the window buttons sit in a slim strip on top.
- Next: the new stream cards, Settings, the talent page and a player bar with real controls.

## 2.0.1 - 2026-11-30
- The title bar shows the **Oshi Deck** logo (it still said YouTube).
- Fixed: **Posts** didn't keep your place - after a restart, after visiting another page, or when new posts came in. Your place is now saved as you scroll, and the post you were reading stays put while the pictures above it load (until you scroll yourself).
- **Today**: your oshi list shows who's live and who streams in the next 24 hours first, at most 6 - "Show all" for the rest.
- **Settings**: no more "Other" box - every setting sits in its own tab.
- The app's icon (also for taskbar pins) is drawn in your accent colour. Pinned icons that still show the old one: unpin and pin Oshi Deck again (Windows keeps old icons).

## 2.0.0 - 2026-11-30
- **The app is now called Oshi Deck**, with a new icon (fanned cards with a play mark, in your accent color). Start **Oshi Deck.exe** from now on; your shortcuts and autostart are moved over by themselves, and the old exe is removed.
- What stays the same: your follows, settings, oshi, history, sign-ins and the data folder. Old backups (StreamlinkYouTubeGUI-backup-...) still show up in Restore and are cleaned up as before; new ones are called OshiDeck-backup-.... Your Google Drive backup folder stays where it is. Old notifications still open the app.
- A one-time "What's new in 2.0" note for existing users (also in Settings > About).
- Highlights since 1.32, in short:
  - Talent pages: profile, streams, videos, clips and songs in one place; mark your oshi with stars.
  - One Live page with tabs: Today, Live, Upcoming and Big events.
  - Multi-stream shortcuts and the Now playing bar.
  - Calendar export.
  - A new look and a simpler menu.
  - Safer data: careful saving, automatic backups and Restore.
  - A setup wizard for new installs.
- Windows notes: a pinned taskbar icon may show the old icon (or the app as a second button) until Windows refreshes it or you pin it again; Windows' notification settings start fresh for the new name (on).

## 1.47.0 - 2026-11-30
- **Setup wizard** for new installs: a step-by-step dialog - Streamlink and player, accounts and keys (each with its check button), importing who you follow (YouTube subscriptions, a Livestream Monitor file or a backup), picking your oshi, notifications, the look (with a preview), ad blocking / LiveTL, and backups. Every step can be skipped; it uses the same settings as the Settings page. Open it any time from Settings > General > Run the setup wizard.

## 1.46.1 - 2026-11-30
- Under the hood: the YouTube browsing code left over from the removed Browse pages is gone. This completes the 2.0 tidy-up (GUI review + code audit).

## 1.46.0 - 2026-11-30
- Fixed: two notifications at the same moment could break saving the list of what was already notified (so a stream could notify twice after a restart).
- Safer saving: every data file is written the same safe way (a half-written file can't happen; two saves of one file wait for each other; a file briefly held by antivirus is retried).
- Tidier data folder: 30 days after you unfollow a channel, the app removes the data it had collected about it (profile, wiki, logo, language and Holodex details - your follows, settings, oshi, links and history are never touched; the file as it was is kept as <name>.before-prune.json). An old copy of the ad blocker kept after an update is removed once the new one has run fine for a week. If the app's browser storage grows over 500 MB, its picture / page cache is cleared (never logins or settings).

## 1.45.0 - 2026-11-30
- **Now playing bar** instead of the Watching page: while something plays, a slim bar along the bottom shows each stream (quality, chat, stop - click it for all controls); a multi-stream is one entry that opens its layout / sound controls and its streams. The title-bar screen button is gone.
- The old **channel page** is now a **Videos** tab on the talent page: their uploads or streams, for each of their YouTube channels, with Load more. Channel links you used before open it (also for channels you don't follow, with a Follow button).
- Escape now closes only the top-most thing (menu, then dialog, then the multi-stream panel).

## 1.44.0 - 2026-11-30
- **One Live page with tabs**: **Today** (what was My day: your oshi at a glance, later today, birthdays and anniversaries this week), **Live**, **Upcoming** and **Big events** (karaoke, 3D, anniversaries... live or coming up, as normal cards - replaces the strip on top of Upcoming). Each tab shows its count. The menu has one Live entry.
- New installs start on Live > Today. Your own Homepage setting is kept - pick "Live - Today" in Settings > General to start there.

## 1.43.0 - 2026-11-30
- **Simpler menu**: Live (your followed streams), Upcoming, Talents, Posts, Calendar, then Settings. The Browse section (YouTube / Twitch browsing from the Twitch-GUI days) is gone.
- The **Log** moved to Settings > About (Open the log).
- The **account button** in the title bar opens Settings > Accounts & keys, where the YouTube sign-in now shows everything the old account page did.
- **Settings tabs in groups**: Everyday (General, Appearance, Notifications, Feeds), Watching (Streaming, Player, Chat), Sources (Accounts & keys, Channels), About.

## 1.42.0 - 2026-11-30
- **A consistent look** (step 5 of the 2.0 tidy-up, the styles you picked): buttons with soft rounded corners and one height everywhere (button groups only round their outer ends); one round filter-chip style; every badge and pill (LIVE, Karaoke, Members, language, tags, status) in one round solid shape; one size each for page titles, sections and sub-sections on every page; one look for "nothing here" messages.
- Under the hood: shared sizes for corners, text and spacing instead of 20+ one-off values.

## 1.41.2 - 2026-11-30
- Under the hood (code audit, the rest of step 4): shared helpers for channel keys, times and dates instead of copies in several files; an unused part and ~30 leftover safety checks from before 1.40.3 removed. Nothing looks or works differently.

## 1.41.1 - 2026-11-30
- Fixed: **Oshi only** on Talents also filtered Streams and Upcoming after you left the page (and replaced the tag filter you had picked) - it now only applies to the Talents list.
- If the log files can't be saved when the app closes, the reason is written to data/logs-save-error.txt.

## 1.41.0 - 2026-11-30
- **Talents**: each talent shows its oshi stars right on the list - click one to set it (the empty stars appear when you point at a talent); an **Oshi only** button shows just your oshi.
- A **settings button** (cog) on Streams, Upcoming, Talents, Posts and My day opens that page's part of Settings.
- **Back / forward** (buttons, mouse side buttons, Alt+arrows) bring you back to where you had scrolled on that page.
- Using the keyboard (Tab / arrow keys) now shows a ring around the focused button; mouse clicks don't.
- Easier to read: no text smaller than 10.5 px any more, and grey hint text and empty-box placeholders are a bit lighter on the pitch-black background.
- One colour per meaning everywhere (YouTube red, gold for oshi / birthdays, orange for warnings...); the Holodex tag chips now match the theme, and the company chip follows your accent colour.
- Under the hood: one shared time parser; three unused parts of the app's interface removed; problems at startup, closing, in the channel check and in backups that used to be silent now leave a line in the Log.

## 1.40.5 - 2026-11-30
- Fixed: in 1.40.4 the right-click menu of a talent in a collab showed "Open talent page" above "Watch all POVs together" - the old order is back.

## 1.40.4 - 2026-11-30
- Under the hood (code audit, the rest of step 3): features no longer wrap the app's shared drawing code (stream cards, channel rows, filters, menus, pages...) one around the other; each adds its part to a shared list instead, so one feature can't accidentally hide another's. Nothing looks or works differently.

## 1.40.3 - 2026-11-30
- Under the hood (code audit, step 3 of the 2.0 tidy-up): the app's biggest files are split into smaller ones by topic - the window code into accounts, updates, notifications, talent data and window handling; the page code into helpers, cards, pages, settings rows, dialogs and clicks; the Posts page into the feed, a post and the image viewer. Nothing was rewritten, only moved, and nothing looks or works differently.

## 1.40.2 - 2026-11-30
- Under the hood (code audit, step 2 of the 2.0 tidy-up): every part of the app now listens to updates in one shared list instead of passing them along a chain, so one part can no longer swallow an update meant for another (the cause of the talent-page refresh bug fixed in 1.40.1); a page that several parts want to refresh is now redrawn once instead of several times; the Settings page is put together from one list. Nothing looks different.

## 1.40.1 - 2026-11-30
- Fixed (from the code audit): the talent page didn't refresh when new posts or newly found accounts arrived; a window update that was given up on could later mark the next one as delivered; two quick Like clicks could run two background likes at once; a failed save of your talent links was silent (now in the Log).

## 1.40.0 - 2026-11-30
- **Calendar export**: Calendar > Export saves a calendar file (.ics) to import into Google Calendar, Outlook or Windows Calendar - your oshi's streams, all followed streams, big events and karaoke, and birthdays / anniversaries (all-day), for the next 7, 14 or 30 days. Importing a newer export updates the same streams instead of adding copies (in calendar apps that support it).
- This completes the talent-hub part of the road to 2.0.

## 1.39.0 - 2026-11-30
- Talent page, new tab **Clips & songs**: their karaoke **setlists** (from Holodex - click a song to play the stream from that moment), **fan clips** in English (clips by fan clipper channels that Holodex links to them), the latest uploads of **their own clip / VOD channels** you follow, and **collabs** on other channels. Everything plays in the app's player. Loaded when you open the tab and kept for 6 hours (Refresh asks again). Fan clips, collabs and setlists need your Holodex key.

## 1.38.0 - 2026-11-30
- Multi-stream shortcuts: right-click any live POV of a collab > **Watch all POVs together**; **Watch my live oshi** (on My day and next to Multi-stream when 2+ of your oshi are live - sound on the most-starred one); on a live talent's page **Watch with...** (pick the others) and **Add to the multi-stream** (to one that's playing).
- Multi-stream remembers your setup: the layout, quality, chat and sound choices you used last are the defaults next time - separately for 2, 3, 4... streams.

## 1.37.0 - 2026-11-30
- **Oshi**: give a talent 1-3 stars - on their talent page (the stars next to their name) or right-click > Oshi. 1 star: a star on their stream cards, pinned first in Followed streams, and "Oshi" filters (the stream filter, a chip in Posts). 2 stars: their notifications always come (even with YouTube / Twitch notifications off) with their own sound. 3 stars: their "is live" notification stays on screen until you act on it (with a Watch button) and comes through even in full screen.
- **My day** (top of the menu; can be your homepage): your oshi at a glance (live / next stream), who's live now (oshi first), what's on later today, and this week's birthdays and anniversaries.
- Backups and Restore include your oshi.

## 1.36.3 - 2026-11-30
- Talent page, About: **Streams often with** - the talents they collab with most (click one you follow for their talent page, others open on YouTube). Collected from now on: each stream in the history now keeps who was in it (from Holodex), so this list grows over time.
- Talent page header: a small crop of their official art (click it for About, where it's shown in full).

## 1.36.2 - 2026-11-30
- Talent pages open from everywhere: **clicking a followed talent's name** on a stream card, in the Talents list, the Calendar or Posts (name or picture) now opens their talent page (before: their YouTube channel page / the browser - the talent page's header has buttons for their channels). Right-click a stream, channel or post > **Open talent page**. Talents you don't follow (collab guests, search results) open as before.

## 1.36.1 - 2026-11-30
- Talent page, Posts tab: their tweets, YouTube community posts and new outfits, looking just like Posts (threads, media viewer, Translate, Replies, Like) with its own filter (All / Tweets / YouTube / Media), 40 at a time. Reading them here doesn't change anything on the Posts page (what's new there, your place, its filters).

## 1.36.0 - 2026-11-30
- **Outfits** on the talent page (About): every outfit's full-body art with its name and artist - from the Hololive Fan Wiki's costume gallery, or the model versions on the Virtual YouTuber wiki for other talents. 3D-model shots are folded away; click any outfit to see it large in the viewer.
- **New outfits are checked daily**: a new one gets a notification (Settings > Notifications > New outfits; clicking it opens their talent page), a "New" badge on the outfit (and a dot on the About tab) until you've seen it, and a "New outfit" card in Posts.

## 1.35.1 - 2026-11-30
- Talent page, Streams tab: grouped by day, a summary ("14 streams in the last 60 days - 38 h live"), past streams 30 at a time (Show more), and for talents with several channels a filter per account (e.g. only their Twitch, only their VODs channel).

## 1.35.0 - 2026-11-30
- **Talent pages** (road to 2.0, phase 2): one page per talent, covering all their channels. On top: their logo, company and generation, oshi mark, languages (and Graduated if so), buttons for each of their channels, and a "Now" strip - live now, or when they stream next, their next birthday / anniversary, when they last streamed, what's coming up and their latest posts. Tabs below: **Streams** (upcoming + the last 60 days) and **About** (their profile from the official site / wiki, and every account they have, with Follow buttons for the ones you don't follow yet).
- For now it opens from the Calendar (where the profile pages were); clicking a talent's name anywhere, a Posts tab and more follow in the next updates.

## 1.34.1 - 2026-11-30
- Talent page, part 1 (no visible change yet): the app can now gather everything about a talent across all their linked channels in one go - their follows, one profile merged from all their channels (e.g. a birthday that's only on their second channel), graduation, their accounts on other platforms, and their streams of the last 60 days with when they last streamed.

## 1.34.0 - 2026-11-30
- Road to 2.0, step 3: **Restore from backup** (Settings > General > Backups > Restore...). Pick a backup from your backup folder, your Google Drive or any backup file, see what's in it, tick what to bring back (follows & talents, settings, watch history, notification memory, your own logos), and the app restarts to apply it. Before anything changes it saves a copy of your current data, every file is swapped in whole (a crash, full disk or locked file rolls everything back), and **Undo** puts it all back. This PC's paths and window layout stay unless you tick them; your own logos added since the backup are kept.
- **API keys in backups are now always encrypted**: set a backup password (Settings > General > Backups) and the keys are stored with AES-256 in the backup - never readable. The password is remembered on this PC (protected by your Windows account); you only type it to restore keys, e.g. on a new PC. Without a password the keys are left out.
- Data versions: backups record their data format, and future format changes upgrade old files once at startup (with a copy kept first).
- Backups retry for a moment when antivirus briefly locks the new file.

## 1.33.0 - 2026-11-30
- Road to 2.0, step 2: a watchdog. Every background job (stream checks, Holodex, wiki, profiles, logos, avatars, new channels, tweets, posts, other platforms, X Spaces, backups, update checks, upcoming notifications, window updates) reports its progress; one that stops making progress is noted in the Log, and what every part of the app was doing at that moment is saved to data\logs\hang-....txt - so a freeze can be pinned down right away.
- Settings > General > Health: each background job's state (waiting / working / stuck), and a button to open the logs folder.

## 1.32.0 - 2026-11-30
- Road to 2.0, step 1: page tests. Every page of the app (streams, upcoming, talents, calendar, Posts in every filter, every Settings tab, stream cards, the hover card...) is now drawn with test data - including old data formats - before each release, so a page that would break in the app fails a test instead.
- Fixed (found by those tests): opening Settings before the stream qualities had loaded broke every Settings tab.

## 1.31.2 - 2026-11-30
- Unfollowing a talent also offers their channels that aren't linked to them but carry the same name (e.g. an indie's "... Plays", "... VODs", "... Clips" and Twitch channels): all listed and ticked, untick any you want to keep, then Unfollow selected.

## 1.31.1 - 2026-11-30
- Posts remembers where you were across restarts too: reopening the app and going to Posts returns to the post you were reading (as soon as the posts have loaded).

## 1.31.0 - 2026-11-30
- Notifications no longer pop up over full screen (games, videos, borderless full screen like mpv): they're held and shown when you leave full screen - several as one summary. Settings > Notifications > While in full screen: Hold them / Don't show them / Show them anyway.
- Posts: "Replies" under each tweet (and right-click > Show replies) opens the tweet on X in an app window, signed in with the app's X sign-in, so you can read (and answer) the replies.
- Posts: posts you haven't seen yet have a coloured edge, and a "Where you left off" line marks where the ones you'd already seen start - by post, so tweets fetched late count as new too.
- Posts keeps your place: new posts arriving no longer push what you're reading down, and coming back to Posts returns to where you were.
- Like can optionally click X's Like button for you (Settings > Feeds > Like; off by default - it's automation on X, meant for a spare X account).

## 1.30.1 - 2026-11-30
- Accounts & keys: every key is hidden as dots with a show / hide eye, and all key boxes look the same (the DeepL one was white).
- DeepL key: a test button like the other keys - it also shows how many of your monthly characters are used (testing spends none).
- cookies.txt: a Check button - tells you whether the file is still signed in to YouTube and as which account, or what's wrong (expired, signed out, rotated) and how to export a working one.
- The YouTube badge counts a working cookies.txt too ("YouTube (cookies.txt)"), and YouTube sign-in has its own row (sign in / out inside the app).
- Google Drive's sign-in moved to Accounts & keys > Sign-ins, next to the other sign-ins (Backups keeps the folder and schedule).
- Clicking a badge jumps to its setting.

## 1.30.0 - 2026-11-29
- Settings reorganised by topic: General (window, updates, backups) / Appearance (theme, cards, lists) / Accounts & keys (all API keys and sign-ins, with status badges) / Streaming / Player / Chat / Feeds (tweet feed on/off) / Notifications (everything you can be notified about) / Channels / About.
- Search box at the top of Settings: type e.g. "key" or "tweet" and only the matching settings show, across all tabs.
- Hints in the app point to the new places (e.g. the X sign-in is under Accounts & keys).

## 1.29.0 - 2026-11-29
- Translate now only uses official services: with a DeepL key (Settings > Main > Translation; DeepL's API Free plan, 500,000 characters a month) posts are translated right in the Posts page "by DeepL"; without one, Translate opens the post in Google Translate in your browser. The unofficial Google endpoints are gone.
- Like is back to X's own Like window where you click Like yourself (no automated clicking on X).
- Backups: the DeepL key is treated like the other API keys (left out when "Include the API keys" is off).

## 1.28.2 - 2026-11-29
- Translate: when Google limits its main free endpoint, the app switches to Google's second free endpoint (the one Chrome's translate extension uses) and leaves the limited one alone for 30 minutes - same Google engine, same quality; no lower-quality services are used. Each translation says which translator made it.

## 1.28.1 - 2026-11-29
- Like is one click now: the app opens X's Like page out of sight and clicks Like for you; the heart turns red when it's done. Only when X wants you to sign in again (or its page looks different) does the window show so you can finish it.
- Fixed: the big-events strip on Upcoming had Windows' plain scrollbar instead of the app's.

## 1.28.0 - 2026-11-29
- Posts: a Like button on tweets. It opens X's own Like window (X's official web intent) in a small window, signed in through the app's X sign-in - click Like there and it closes by itself. The heart under the tweet fills in once you've opened it (the app can't see whether you liked it before).

## 1.27.1 - 2026-11-29
- Tweets: no more holes in the feed. Each account is read for its 20 newest posts; when those don't reach the tweets the app already has (more were posted since the last read - e.g. overnight with the app closed), it reads that account further back once (up to 100 posts) and fills the gap. Noted in the Log.

## 1.27.0 - 2026-11-29
- Pitch black theme, now the default (Settings > Appearance > Background: Pitch black / Grey).
- Posts, rebuilt: one calm centred column instead of boxed cards; a talent's self-reply threads are one item ("Show thread"); day headers and a "New since you last looked" line; new posts wait behind an "N new posts" button while you're reading; filters (Tweets / YouTube / Media / Replies / Quotes, company, talent); like / repost / view counts; community notes.
- Posts media: videos play right in the feed (click), GIFs loop on their own while on screen, and images / videos open in an in-app viewer (arrows, Esc, zoom, Open original). Right-click a post, image or link to copy its link or text.
- Tweets keep their videos, GIFs, image sizes, counts and thread info from now on (tweets saved earlier show their images as before).
- Upcoming: big events and karaoke no longer push the list down - they're a compact strip of tiles on top (click one to jump to it), and the list stays in start-time order.

## 1.26.1 - 2026-11-25
- Translate: Indonesian (and other Latin-script languages) now get the Translate link too on YouTube posts and on tweets saved before 1.26 - judged by common English / Indonesian words. Tweets go by X's own language tag, which recent tweets pick up within about 3 hours. A post that turns out to be English says so.

## 1.26.0 - 2026-11-25
- Posts: a Translate link on tweets and YouTube posts that aren't in English - the English translation shows right under the original (Hide to close it). Uses Google Translate's free web service: only the post you translate is sent, no account needed. If Google is limiting requests, the link offers translate.google.com in the browser instead. Tweets use X's own language tag (from new tweets on); YouTube posts get the link when they're written in a non-Latin script (Japanese, Korean, Chinese...).

## 1.25.3 - 2026-11-25
- Holodex tags: the counter now shows the channels that still need their one-time re-read (from before 1.22) instead of saying all are done while it keeps looking them up.
- Fixed: a Holodex lookup that failed for one of those channels was retried every few seconds; a failed lookup now waits 6 hours like any other.

## 1.25.2 - 2026-11-25
- Fixed: the app could freeze - "Checking followed channels" stuck at 100%, the stream list not updating (since 1.24.0). The Holodex lookup asked for the current streams while holding its own lock; since 1.24.0 that list includes other-platform streams, which ask which talents graduated, which needs the Holodex data - so it waited for itself forever, and everything else waited behind it.
- Fixed: the window could open small after closing it maximized (the sizes it went through while closing were saved).
- The log is saved when the app closes, to data\logs (the newest 30, none older than 14 days).

## 1.25.1 - 2026-11-25
- Fixed: "Checking followed channels" could hang at 100% for good - when the window dropped an update (WebView2 does that now and then, e.g. while busy), the check waited for it forever. Updates to the window never hold up the background checks now; one the window doesn't take within 15 s is skipped (noted in the Log).
- Fixed: new channels on other platforms (Kick, TwitCasting...) said "on YouTube".

## 1.25.0 - 2026-11-25
- X Spaces: when a talent you follow tweets a Space link, the app checks (with your X sign-in) whether the Space is live, scheduled or over. Live Spaces show up in Followed streams with a notification and play like other streams; in Posts the tweet gets a Space box with its state and a Listen button while it's live. Needs the tweet feed on; Spaces nobody tweeted a link to aren't found.

## 1.24.0 - 2026-11-25
- Talents (was Followed > Channels): each talent's card lists all their accounts - the channels you follow with their live status, their X account, and accounts found on their wiki / official pages that you don't follow yet (with a Follow button).
- Other platforms: talents' Kick, TwitCasting, bilibili, SOOP, SHOWROOM, OPENREC and niconico accounts are found too and offered under New channels. Followed ones on Kick, TwitCasting, bilibili (live rooms), SOOP and SHOWROOM are checked for going live through Streamlink and show up in Followed streams with a notification; niconico / OPENREC / bilibili profile pages can't be checked that way.
- Posts: every card says clearly whether it's a Tweet or a YouTube post (label + coloured edge).
- Backups: daily and after you change your follows, into data\backups\full or a folder you pick (last 30 days); optionally uploaded to your own Google Drive - no Drive app needed, sign in once with your own Google OAuth client (Settings > Main > Backups, step-by-step setup included). Sign-ins are never included; API keys optionally.

## 1.23.1 - 2026-11-25
- Fixed: graduated talents tracked by Holodex (e.g. Kiryu Coco, Ceres Fauna) didn't get the Graduated badge - Holodex data from before 1.22 counted as "still active". Channels and wiki pages looked up before 1.22 are now read again first, so all graduated talents are found within about the first hour.

## 1.23.0 - 2026-11-25
- Posts (was Tweets): one feed with the talents' YouTube community posts and their tweets, newest first with day headings; chips for YouTube / X / members-only and by company. YouTube posts show all their images, polls with results and attached videos; members-only posts (with your YouTube sign-in, for channels you're a member of) are marked. Tweets stay optional (X sign-in).
- Notifications for new community posts - members-only posts on their own, the rest grouped (Settings > Notifications > Posts).

## 1.22.0 - 2026-11-25
- Graduated talents: their channels get a "Graduated" badge and nothing checks them any more (live status, notifications, profile / logo / tweet / new-channel lookups). Detected from their VTuber wiki page (retirement date) or Holodex (inactive); right-click > Mark as graduated / Mark as active to correct it.
- Unfollowing a talent with several channels (e.g. YouTube + Twitch) unfollows all of them, after a confirmation listing them; right-click a single platform row to unfollow only that one.
- New channels: a "Follow all" button; a channel that can't be followed shows why in its row.
- Fixed: some YouTube channels (e.g. sub channels without a videos tab) couldn't be followed - "could not find that channel".
- Tweets page redesigned: a centered feed of cards (avatar, name + logo, @handle, time, quote, image grid), always newest first with day headings, company filter chips.

## 1.21.0 - 2026-11-25
- New channels of talents you follow: about weekly the app checks their VTuber wiki and official pages for channels you don't follow (e.g. a YouTuber who started a Twitch channel). They're listed at the top of Followed > Channels with Follow (also links it to the talent) and Dismiss, with a notification when one is found (Settings > Notifications > Talents).
- Tweets (new page, off until you turn it on): the talents' own tweets - text, quote tweets, their threads, optionally replies to others; no retweets - newest first, with a company filter. It reads X through the X account you sign in with (a spare account is recommended) using gallery-dl, slowly on purpose; their X accounts come from their wiki / official pages.

## 1.20.0 - 2026-11-25
- Talents across platforms: a talent's YouTube and Twitch channels belong together (matched via their VTuber wiki page; right-click > Link with... / Unlink to change it; kept in data\talents.json, your followed list is unchanged). Followed > Channels shows each talent once with a row per platform and its status (e.g. live on Twitch); their Twitch streams get the talent's company, generation, logo, hover info and profile - no more Twitch channels under "No group".
- Avatars are kept on this PC (data\cache\avatars, small copies, refreshed when a channel changes its picture): the channel list no longer shows placeholders because the image servers refused too many requests at once. Not-yet-copied pictures are retried before a placeholder shows.

## 1.19.3 - 2026-11-25
- Hover card: a collab lists everyone in it - picture and full name each - instead of "A, B +2".
- Stream cards: the pills re-fit when the window / sidebar / card size changes, and fitting them is lighter on long lists.
- Talent logos: Set logo gives up on a download after a minute and refuses network paths; with the same name as .png and .jpg the .png is used; Reset logo is only offered for logos set with Set logo; a wiki file must contain the talent's first or last name. Fixed a rare error when a logo arrived while you were setting one.

## 1.19.2 - 2026-11-25
- Code clean-up from a SonarQube review (unused parameters / variables, a redundant error type, small simplifications). Nothing should look or work differently.

## 1.19.1 - 2026-11-25
- Stream cards: the small pills (karaoke, events, language, members-only...) are back on the company band, on its right. When they don't fit next to the label they turn icon-only (full text in the tooltip and the hover card); only if even that doesn't fit, the band gets a 2nd line - nothing is cut off.
- Collabs get a row of their own: small profile pictures of everyone in it (+N for more), in the collab's colour, with the POVs button. Point at a picture for the name; the hover card lists them all.

## 1.19.0 - 2026-11-25
- Stream cards: the pills (karaoke, events, language, members-only, collab...) have a row of their own under the company band and wrap onto a 2nd line - a wide generation logo no longer cuts them off.
- Hover card, much more detail: the stream's language and all its tags; the talent's fan name, oshi mark and the countdown to their next birthday / debut anniversary; who else is in the stream and other POVs that are live; the first lines of the description (fetched when you hover).

## 1.18.1 - 2026-11-25
- Talent logos for more than hololive: talents' own name logos are also taken from the Virtual YouTuber wiki (their page and its Gallery tab - only files that are clearly their name logo, not agency or show logos; few indies have one there).
- Your own talent logos: right-click a channel or stream > Set logo... (an image file or a link), Reset logo undoes it; or put an image named after the channel (name, @handle or channel id) into data\talent-logos. They win over the wiki logos.

## 1.18.0 - 2026-11-25
- Talent logos: each talent's own name logo (e.g. Pekora's) instead of their plain name on stream cards, in Followed > Channels, the hover card and the profile page. From the Hololive Fan Wiki (the logo the talent's wiki page shows, only when the page names the exact channel) - about 85 hololive / HOLOSTARS talents so far; others keep their name. Looked up slowly in the background. Switch it off in Settings > Gui.

## 1.17.1 - 2026-11-25
- Under the hood: the code is reorganised (folders by area, shared building blocks for saving files and background lookups, the app's functions split by feature). Nothing should look or work differently - if something does, it's a bug.
- Fixed: if the VTuber wiki or Holodex cache couldn't be saved (e.g. disk full), its background lookups could stop until a restart.

## 1.17.0 - 2026-11-25
- Calendar (Followed > Calendar): a month grid with every day's streams - scheduled (also further ahead than the Upcoming page shows, up to a month), live and past ones - plus birthdays and debut anniversaries of the talents you follow. Click a day for its list; big events and karaoke stand out. Past streams are recorded from this version on (data\history.json, kept a year).
- Talent profiles: clicking a talent's name opens their profile - official art, introduction, birthday, debut (and the next anniversary), group, languages, fan name, hashtags, illustrator, links, and their recent and upcoming streams. Read from the official website (hololive, HOLOSTARS) or else the Virtual YouTuber wiki, each fact marked with its source; looked up slowly in the background for everyone you follow and refreshed monthly, new follows right away.
- Notifications for birthdays and debut anniversaries on the day (Settings > Notifications).
- Fixed: an empty field on a talent's wiki page could take the next line's value (e.g. a wrong company).

## 1.16.0 - 2026-11-25
- Generation logos: the company label on stream cards now reads company logo | generation | oshi mark. 12 hololive groups have their unit logo (Fantasy, GAMERS, holoX, Myth, Promise, Advent, Justice, ReGLOSS, FLOW GLOW, UPROAR!!, TEMPUS, ARMIS); the others show their name. Your own logos: put an image named after the group into data\group-logos (e.g. "Gen 1.png").
- Stream languages: the app learns which language(s) each channel streams in from its recent titles (tags like 【EN】, else the writing). A stream in a language the talent doesn't usually use gets a language pill on its card (e.g. Hyakuto Kyoko's English streams).
- The hover card and Followed > Channels show each channel's languages (e.g. JP · EN); the tag filter has a Language entry.

## 1.15.0 - 2026-11-25
- Stream cards show the talent's group / generation next to the company logo (e.g. hololive "Gen 3", "Myth", "ReGLOSS"); click it to show only that group.
- hololive groups use the names from hololive's official site; other companies' groups keep Holodex's names. Holodex's "Official" and "Misc" lists (company and project channels) aren't shown as groups.
- The hover card shows company and group at the top.
- Followed > Channels is grouped by company and then by generation, in Holodex's generation order (button to switch back to one list).

## 1.14.3 - 2026-11-25
- Your followed-channels list is backed up once a day to the data\backups folder (the last 14 days are kept).
- Safety check: the app won't save a much shorter followed-channels list over a long one (e.g. if the list couldn't be read at startup), so a glitch can't wipe your channels. If the list file can't be opened at startup, nothing is saved over it; if it's damaged, a copy is kept in data\backups first.

## 1.14.2 - 2026-11-25
- Settings > About shows the player you actually use (e.g. "Streamlink 8.6.3 + mpv (build 2026-11-11)") instead of "your player".
- Fixed: names containing $ characters (channels, orgs, tags, guests) could come out garbled on stream cards.
- Fixed: a channel check could fail when Holodex added a stream at the same moment.
- Fixed: a failed update check (offline / GitHub down) counted as done, so the next one waited a whole day.
- Fixed: a Holodex server error during a channel's monthly refresh wiped that channel's tags.
- Fixed: a warning printed by yt-dlp could be read as its version (the update check would then never be satisfied).
- Fixed: if a chat-extension update couldn't be moved into place, the previous copy is put back instead of being lost.
- Fixed: importing channels stopped at an entry without an id.

## 1.14.1 - 2026-11-25
- Fixed: mpv updates didn't install anything. mpv's updater was on its "weekly" channel, which reads SourceForge, and SourceForge refuses its requests. Before updating, the app now fills in the updater's unset choices (channel "daily" = the GitHub builds the check uses, your build type, delete the download, no extra ffmpeg).
- New: "Restart app" button - in the Updates dialog after updating the chat extensions, and in Settings > About.
- The Updates popup also lists optional updates (deno), unticked.

## 1.14.0 - 2026-11-25
- Updates icon in the title bar (with a count) and a popup on the first start of the day; pick what to update, "Later" or "Skip this version". Checked once a day.
- Notifications reworked: upcoming streams notify 10 minutes before they start ("is about to go live") instead of when they're scheduled; each stream notifies only once, also across restarts; nothing for streams live longer than a day (both adjustable).
- Fixed: guest-appearance / event notifications repeated at every start.
- Upcoming streams are looked up less the further away their start time is.
- Holodex channels' new streams come from Holodex (every 5 minutes); their RSS feeds are only an hourly backup - about 75% fewer requests.
- Version number and this changelog in Settings > About; the version is also in the exe's file properties.

## 1.13.0 - 2026-11-24
- "yt-dlp needs an update" error with an "Update yt-dlp and restart" button when YouTube changes its player.
- Settings > Streaming > Updates: checks for yt-dlp, Streamlink, deno, mpv, LiveTL and uBlock Origin Lite. yt-dlp updates itself (with a backup), deno via winget, mpv with its own updater (your scripts are checked to be untouched), the chat extensions are downloaded with the app's patch re-applied; Streamlink opens its release page.

## 1.12.2 - 2026-11-24
- Fixed: opening the app from the taskbar / tray un-maximized it.
- Fixed: right-click "Launch in <quality>" still asked for the quality.
- Fixed: a short internet outage emptied the stream list for up to 2 hours (the list is now kept, and the app retries every 30 seconds).

## 1.12.1 - 2026-11-23
- Event tags checked against 1,661 real stream titles: mentions no longer count ("5周年を迎える週", "デビューから2ヶ月"), more wording recognised (爆誕, 誕生祭, 一周年, 公演, Chinese titles). Merch-sale frames get no tag.
- Tags are computed in one place; Holodex's topic is the tie-breaker when there is one. Test file: tests/test_streamflags.py.

## 1.12.0 - 2026-11-23
- Removed the in-app YouTube video page: the app is for monitoring and streaming; past videos play in mpv (resume + mark-as-watched).
- Browser cache capped at 64 MB and cleared when streams end; a stream's cached data is dropped when it ends.
- Temp files and caches stay in the app's folder - nothing is written to C:.

## 1.11.1 - 2026-11-23
- Lower memory: low-memory mode while hidden / minimized, the yt-dlp library is loaded only when needed.
- Fixed: the window could freeze when the app updated its UI from the window's own thread.

## 1.11.0 - 2026-11-23
- Big-event pills with their own colour and glow: graduation, debut, 3D, concert, birthday, anniversary, milestone, new outfit, announcement, endurance - filter, pinned to the top, own notification.
- Code clean-up: duplicate Holodex requests merged, stylesheets reorganised, 26 MB smaller app.

## 1.10.0 - 2026-11-23
- Holodex events, streams on other platforms (TwitCasting, niconico, bilibili, X Spaces, Kick, SOOP, OPENREC, SHOWROOM - with their icons and colours) and announced streams.
- X sign-in for X Spaces; niconico and X Spaces play through yt-dlp.
- Your talents' guest appearances on channels you don't follow ("WITH ..." pill).
- Collabs: COLLAB pill, POVs of one collab linked by colour and grouped, "N POVs" button for Multi-stream.
- Block channels (right-click a card; unblock in Settings > Channels).

## 1.9.0 - 2026-11-23
- The label moved to a band between the channel name and the thumbnail (nothing covers the thumbnail); channel names use the full width.
- "Members only" pill; KARAOKE and UNARCHIVED pills with a glow, a filter, pinned to the top and their own notification.

## 1.8.0 - 2026-11-23
- Stream cards show the talent's company: a strip in the company's colours with its logo.
- Oshi marks next to the logo (Twemoji, as on Twitter / X); indies and Twitch channels get their own picture + oshi mark (from the Virtual YouTuber wiki).

## 1.7.1 - 2026-11-23
- Fixed: LiveTL / HyperChat settings windows were blank.
- Fixed: LiveTL / uBlock were removed and reinstalled at every start (fixed extension ids; their settings are kept).

## 1.7.0 - 2026-11-23
- Progress bar while checking channels, with an Activity panel showing each step (and the Holodex lookups).
- Multi-stream (was "Collab"): option to keep the windows separate instead of glued together.
- Native window behaviour behind the app's own title bar: drag to the top to maximize, snapping, Win+arrows.

## 1.6.1 - 2026-11-23
- Holodex tags: live channels are looked up first, clean group names (no "ZZ").

## 1.6.0 - 2026-11-23
- Holodex tags (topic, company, group) for channels Holodex tracks, with your own API key; tag filter.
- Removed the YouTube sidebar section (Home, Subscriptions, History).
- Collab: choose which streams have sound, volume per stream, "sound follows the clicked window".

## 1.5.1 - 2026-11-22
- Fixed: the Watching menu after closing a stream, resizing in collab mode, the docked chat switching sides, blank docked chat / chat stuck behind mpv.

## 1.5.0 - 2026-11-22
- Chat docked to the left of the mpv window, following it.
- Collab mode: several streams in their own players, stuck together in layouts.
- Always-visible toolbar with big buttons; browse, search and channel pages.

## 1.4.0 - 2026-11-21
- Choose and confirm the quality before a stream starts.
- Expand to the work area (taskbar stays visible); start with Windows, minimized to the tray.
- Several streams starting at once get one grouped notification.

## 1.3.1 - 2026-11-21
- Fixed: the chat window opened when the app started.

## 1.3.0 - 2026-11-21
- Chat in its own window with LiveTL + HyperChat.

## 1.2.1 - 2026-11-21
- Fixed: the quality dialog popped up over and over and the stream opened in the highest quality.

## 1.2.0 - 2026-11-21
- Sign in to YouTube inside the app (its cookies are used for members-only streams and mark-as-watched).
- Minimize to the tray.
- Monitoring like Livestream Monitor: RSS feeds for new videos, the YouTube API (with your free key) for live status.

## 1.1.0 - 2026-11-21
- Streamlink Twitch GUI look and behaviour; runs as an exe.

## 1.0.0 - 2026-11-21
- First version: a Streamlink GUI for YouTube, with a yt-dlp handover (cookies -> direct stream URL) for members-only streams.
