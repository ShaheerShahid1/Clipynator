"""Discord review bot for auto-publish (see autopost.py).

Runs inside Clipynator on its own thread and connects out to Discord (nothing on this PC is exposed). It posts each clip for review
in #clip-review with a small preview video and Publish / Edit / Skip buttons. Only the server owner or an administrator can press
them. Buttons are matched by their custom id ('clip:pub:<review id>'), so they keep working after Clipynator restarts.

Kept tidy: #clip-review only holds clips still waiting for a decision. A published clip's post is removed after a few seconds and
gets one compact line in #uploaded (title, link, streamer); a skipped clip's post is simply removed. The bot only ever deletes its
own posts.
"""
import asyncio
import time
import threading
from pathlib import Path

import autopost

PERMISSIONS = 16 + 1024 + 2048 + 16384 + 32768 + 65536     # manage channels, view, send, embed links, attach files, read history
status = {'state': 'off', 'error': '', 'guild': '', 'channel': '', 'app_id': None}
_client = None
_loop = None
_data = None
_channel_id = None
_log_id = None          # #uploaded
_live_id = None         # #live-alerts


def invite_url():
    return (f"https://discord.com/oauth2/authorize?client_id={status['app_id']}&scope=bot%20applications.commands&permissions={PERMISSIONS}"
            if status['app_id'] else None)


def start(data):
    """(Re)start the bot with the saved token. Safe to call often."""
    global _data
    _data = data
    stop()
    token = autopost.discord_token()
    if not token:
        status.update(state='off', error='', guild='', channel='')
        return
    status.update(state='connecting', error='')
    threading.Thread(target=_run, args=(token,), daemon=True, name='discord-bot').start()


def stop():
    global _client
    if _client and _loop and _loop.is_running():
        asyncio.run_coroutine_threadsafe(_client.close(), _loop)
    _client = None


def _run(token):
    global _client, _loop
    import discord
    _loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_loop)
    _client = Bot(intents=discord.Intents.default())
    try:
        _loop.run_until_complete(_client.start(token))
    except discord.LoginFailure:
        status.update(state='error', error='Discord rejected the bot token. Copy it again from the Developer Portal (Bot > Reset Token).')
    except Exception as e:      # noqa: BLE001
        status.update(state='error', error=str(e)[-200:])
    finally:
        if status['state'] != 'error':
            status['state'] = 'off'


def post_review(data, rid):
    """Called from any thread when a review is ready. If the bot is not connected yet it posts it once it is."""
    if _client and _loop and status['state'] == 'ready':
        asyncio.run_coroutine_threadsafe(_post(rid), _loop)


def refresh_review(data, rid):
    """Called from any thread after a clip was re-edited: its review post shows the new version."""
    if _client and _loop and status['state'] == 'ready':
        asyncio.run_coroutine_threadsafe(_refresh(rid), _loop)


def review_changed(data, rid, note=''):
    """Called from any thread when a waiting review's details changed (e.g. its YouTube channel was removed): its post is
    redrawn with the note. Does nothing while the bot is offline."""
    if _client and _loop and status['state'] == 'ready':
        asyncio.run_coroutine_threadsafe(_redraw(rid, note), _loop)


async def _redraw(rid, note):
    r = autopost.row(_data, rid)
    if not r or r['status'] != 'pending' or not r['message_id'] or not _channel_id:
        return
    try:
        msg = await _client.get_channel(_channel_id).fetch_message(int(r['message_id']))
        await msg.edit(embed=_embed(r, note), view=_buttons(rid))
    except Exception:      # noqa: BLE001 - deleted by hand or Discord busy: the next refresh shows it
        pass


async def _refresh(rid):
    import discord
    r = autopost.row(_data, rid)
    if not r or r['status'] != 'pending' or not _channel_id:
        return
    if not r['message_id']:
        await _post(rid)
        return
    preview = Path(_data) / (r['clip'] + '.preview.mp4')
    try:
        msg = await _client.get_channel(_channel_id).fetch_message(int(r['message_id']))
        await msg.edit(content='🔄 **Updated in Clipynator**: this is the new version. Watch it, then tap **Publish**, **Edit** or **Skip**.',
                       embed=_embed(r), view=_buttons(rid),
                       attachments=[discord.File(str(preview), filename='preview.mp4')] if preview.is_file() else [])
    except discord.NotFound:          # the post was deleted by hand: post it again
        autopost.update(_data, rid, message_id='')
        await _post(rid)
    except Exception as e:      # noqa: BLE001
        autopost.update(_data, rid, error='Discord update failed: ' + str(e)[-200:])


def _ago(ts):
    s = max(0, time.time() - ts)
    return f'{int(s // 60)} min ago' if s < 3600 else f'{int(s // 3600)} h ago' if s < 86400 else f'{int(s // 86400)} d ago'


def _post_link(r):
    ch = _client.get_channel(_channel_id) if _client and _channel_id else None
    return f"https://discord.com/channels/{ch.guild.id}/{ch.id}/{r['message_id']}" if ch and r.get('message_id') else ''


async def _recent(interaction):
    """/clips: the newest clips; pick one and it is posted in #clip-review with Publish / Edit / Skip."""
    import discord
    if not _allowed(interaction):
        await interaction.response.send_message('Only the server owner or an admin can do that.', ephemeral=True)
        return
    rows = await asyncio.get_running_loop().run_in_executor(None, autopost.recent_clips, _data, 25)
    if not rows:
        await interaction.response.send_message('No finished clips yet. Make some in Clipynator first.', ephemeral=True)
        return
    options = []
    for c in rows:
        bits = [f"Score {c['score']}" if c['score'] is not None else '', _ago(c['created']),
                'on YouTube' if c['on_youtube'] else 'waiting in #clip-review' if c['review'] else '']
        options.append(discord.SelectOption(label=c['title'][:100], value=c['id'], description=' · '.join(b for b in bits if b)[:100],
                                            emoji='✅' if c['on_youtube'] else '⏳' if c['review'] else '🎬'))
    view = discord.ui.View(timeout=600)
    view.add_item(discord.ui.Select(custom_id='pick:clip', placeholder='Pick a clip to review and publish…', options=options))
    await interaction.response.send_message(f'**Your {len(rows)} newest clips.** Pick one: it is posted in #clip-review with '
                                            'Publish / Edit / Skip. ✅ = already on YouTube, ⏳ = already waiting for you.',
                                            view=view, ephemeral=True)


async def _picked(interaction, clip_id):
    if not _allowed(interaction):
        await interaction.response.send_message('Only the server owner or an admin can do that.', ephemeral=True)
        return
    rows = await asyncio.get_running_loop().run_in_executor(None, autopost.recent_clips, _data, 200)
    row = next((c for c in rows if c['id'] == clip_id), None)
    if row and row['review']:
        link = _post_link(row['review'])
        await interaction.response.send_message('⏳ That clip is already waiting in #clip-review' + (f': {link}' if link else '.'),
                                                ephemeral=True)
        return
    try:
        clip, ctx = autopost.clip_record(_data, clip_id)
    except ValueError as e:
        await interaction.response.send_message(f'❗ {e}', ephemeral=True)
        return
    rid = autopost.offer(_data, clip, ctx, force=True)
    if not rid:
        await interaction.response.send_message('❗ Could not queue that clip. Check Settings > Auto-publish in Clipynator.', ephemeral=True)
        return
    warn = ' It is already on YouTube, so Publish will tell you that.' if row and row['on_youtube'] else ''
    await interaction.response.send_message(f"⏳ **{clip.get('title') or 'Clip'}**: writing the title and making the preview. "
                                            f'It appears in #clip-review in a moment.{warn}', ephemeral=True)


def announce_upload(data, rid, others=()):
    """A clip went up to YouTube (Upload button or Publish): log it in #uploaded and remove any review posts of the same clip from
    #clip-review. Called from any thread; does nothing while the bot is offline (on_ready catches up)."""
    if _client and _loop and status['state'] == 'ready':
        asyncio.run_coroutine_threadsafe(_announce(rid, list(others)), _loop)


async def _announce(rid, others):
    await _log_upload(rid)
    for oid in others:                          # the same clip was also waiting for review: it is done now
        await _remove_post(oid)


def _uploaded_to(r):
    """The channel name for an #uploaded line, when 2+ YouTube channels are connected; '' otherwise."""
    import youtube_channels
    reg = youtube_channels.read(_data)
    return youtube_channels.name(_data, r.get('channel') or reg['legacy']) if len(reg['channels']) > 1 else ''


async def _log_upload(rid):
    """The clip's one compact line in #uploaded, written once."""
    import discord
    r = autopost.row(_data, rid)
    if not r or not r['youtube_id'] or r.get('log_id') or not _log_id:
        return
    # another review of the same video already has its line. Not a review closed as a duplicate ('dup'): that one has no
    # line, and counting it made the real upload skip its line and count as a duplicate itself
    if any(x['youtube_id'] == r['youtube_id'] and x.get('log_id') not in (None, '', 'dup')
           for x in autopost.queue(_data, 1000) if x['id'] != rid):
        autopost.update(_data, rid, log_id='dup')       # a second review of the same upload: one line per video
        return
    link = f"https://youtube.com/shorts/{r['youtube_id']}"
    when = time.strftime('%d %b %H:%M', time.localtime(r['decided'] or time.time()))
    chan = _uploaded_to(r)
    e = discord.Embed(title=r['title'][:256], url=link, colour=0x3ddc84,
                      description=f"▶ {link}" + (f" · 📺 {chan[:60]}" if chan else '') + (f" · 🎮 {r['streamer'][:60]}" if r['streamer'] else '') + f" · {when}")
    try:
        msg = await _client.get_channel(_log_id).send(embed=e)
        autopost.update(_data, rid, log_id=str(msg.id))
    except Exception:      # noqa: BLE001
        pass


def announce_manual(data, pid):
    """A clip was posted by hand (TikTok share kit): one line in #uploaded. Does nothing while offline (on_ready catches up)."""
    if _client and _loop and status['state'] == 'ready':
        asyncio.run_coroutine_threadsafe(_log_manual(pid), _loop)


async def _log_manual(pid):
    import discord
    with autopost.db(_data) as con:
        r = con.execute('select * from manual_posts where id=?', (pid,)).fetchone()
    if not r or r['log_id'] or not _log_id:
        return
    icon, name = ('🎵', 'TikTok') if r['platform'] == 'tiktok' else ('📤', r['platform'])
    when = time.strftime('%d %b %H:%M', time.localtime(r['at'] or time.time()))
    e = discord.Embed(title=(r['title'] or 'Clip')[:256], url=r['url'] or None, colour=0x25f4ee,
                      description=f"{icon} Posted on {name}" + (f" · {r['url']}" if r['url'] else '') + f" · {when}")
    try:
        msg = await _client.get_channel(_log_id).send(embed=e)
        with autopost.db(_data) as con:
            con.execute('update manual_posts set log_id=? where id=?', (str(msg.id), pid))
    except Exception:      # noqa: BLE001
        pass


async def _remove_post(rid, delay=0):
    """Delete the bot's review post for this clip from #clip-review (after `delay` seconds, so the result can be seen)."""
    r = autopost.row(_data, rid)
    if not r or not r['message_id'] or not _channel_id:
        return
    if delay:
        await asyncio.sleep(delay)
    try:
        msg = await _client.get_channel(_channel_id).fetch_message(int(r['message_id']))
        if msg.author.id == _client.user.id:     # never a message somebody else wrote
            await msg.delete()
    except Exception:      # noqa: BLE001 - already gone
        pass
    autopost.update(_data, rid, message_id=None)


def send_caption(data, clip_id, caption):
    """After a TikTok draft is sent from the app: DM the server owner the caption, so it is one copy away on the phone."""
    if _client and _loop and status['state'] == 'ready':
        asyncio.run_coroutine_threadsafe(_dm_caption(clip_id, caption), _loop)


async def _dm_caption(clip_id, caption):
    try:
        guild = _client.guilds[0]
        owner = guild.owner or await _client.fetch_user(guild.owner_id)
        title = (autopost.clip_record(_data, clip_id)[0].get('title') or 'Clip')[:200]
        await owner.send(f'🎵 **{title}** is in your TikTok inbox. Tap the TikTok notification, paste this caption, post:')
        await owner.send(caption)          # its own message: long-press > Copy Text copies just the caption
    except Exception:      # noqa: BLE001 - DMs closed or bot offline: the caption is still in the app
        pass


# ---------- #live-alerts: one message per stream, kept up to date (live -> recording & clipping -> ended)
def _alerts_file():
    return Path(_data) / 'live_alerts.json'


def _alerts():
    import json
    try:
        return json.loads(_alerts_file().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _save_alerts(a):
    import json
    _alerts_file().write_text(json.dumps(a, indent=1), encoding='utf-8')


def live_event(data, event, creator, meta):
    """From the creator watcher: 'live', 'recording' or 'ended'. Called from any thread; nothing happens while the bot is offline."""
    if _client and _loop and status['state'] == 'ready' and autopost.settings(data).get('live_alerts', True) is not False:
        asyncio.run_coroutine_threadsafe(_live_event(event, creator, meta or {}), _loop)


def _live_view(creator, state):
    import discord
    view = discord.ui.View(timeout=None)
    if state in ('live', 'stopped') and not creator.get('auto'):
        view.add_item(discord.ui.Button(label='Start auto-clipping', emoji='✂️', style=discord.ButtonStyle.success, custom_id=f"live:start:{creator['id']}"))
    if state != 'ended':
        view.add_item(discord.ui.Button(label='Watch stream', url=creator['url']))
    return view


def _live_embed(creator, state, meta, rec):
    import discord
    import creators
    name = creator.get('display_name') or creator['name']
    if state == 'ended':
        mins = max(1, round((time.time() - rec.get('started', time.time())) / 60))
        long = f'{mins // 60} h {mins % 60} min' if mins >= 60 else f'{mins} min'
        clips = sum(1 for f in creators.clips_of(_data, creator['id']) if (Path(_data) / (f + '.mp4')).stat().st_mtime >= rec.get('started', 0))
        e = discord.Embed(title=f'⚫ {name} ended the stream', colour=0x4b5563,
                          description=f"Live for about {long}" + (f" · {clips} clip{'s' if clips != 1 else ''} made" if clips else ' · no clips'))
        return e
    e = discord.Embed(title=f'🔴 {name} is live', url=creator['url'], colour=0xe5263b, description=(meta.get('title') or '')[:300] or None)
    if meta.get('game'):
        e.add_field(name='Playing', value=meta['game'][:100])
    e.add_field(name='Auto-clip', value={'recording': '● Recording & clipping', 'starting': '⏳ Starting…',
                                         'waiting': '⏳ Waiting: another stream is being recorded',
                                         'stopped': '■ Stopped (you stopped the recording)'}.get(state, 'Off: tap Start auto-clipping'))
    e.set_footer(text='Clipynator · this message updates by itself')
    return e


_live_lock = None


async def _live_event(event, creator, meta):
    global _live_lock
    if not _live_id:
        return
    _live_lock = _live_lock or asyncio.Lock()
    async with _live_lock:          # one creator's updates in order: never two messages for one stream
        await _live_update(event, creator, meta)


async def _live_update(event, creator, meta):
    alerts = _alerts()
    rec = alerts.get(creator['id']) or {}
    active = rec.get('msg') and rec.get('state') not in (None, 'ended') and time.time() - rec.get('started', 0) < 12 * 3600
    if event == 'live':
        state = 'recording' if API_session(creator['id']) else 'live'
        # already announced (e.g. the app restarted mid-stream): update that message, never post a second one
        rec = {**rec, 'state': state, 'meta': meta or rec.get('meta', {})} if active else {'state': state, 'started': time.time(), 'meta': meta}
    elif event in ('recording', 'starting', 'waiting', 'stopped'):
        state = event
        rec = {**rec, 'state': state, 'started': rec.get('started', time.time()), 'meta': meta or rec.get('meta', {})}
    elif event == 'ended':
        if not rec.get('msg'):
            return
        state = 'ended'
        rec = {**rec, 'state': 'ended'}
    else:
        state = rec.get('state', 'live')
    meta = meta or rec.get('meta', {})
    channel = _client.get_channel(_live_id)
    try:
        msg = await channel.fetch_message(int(rec['msg'])) if rec.get('msg') else None
    except Exception:      # noqa: BLE001 - deleted by hand
        msg = None
    embed, view = _live_embed(creator, state, meta, rec), _live_view(creator, state)
    try:
        if msg is None:
            if state == 'ended':
                return
            msg = await channel.send(embed=embed, view=view)
        else:
            await msg.edit(embed=embed, view=view)
        rec['msg'] = str(msg.id)
    except Exception:      # noqa: BLE001
        return
    alerts[creator['id']] = rec
    _save_alerts(alerts)


def API_session(cid):
    import creators
    try:
        return bool(creators.API['session_of'](cid))
    except Exception:      # noqa: BLE001
        return False


def _tiktok_kit(clip_id):
    """(caption, phone url or '') for the Discord TikTok kit button."""
    import share
    clip, ctx = autopost.clip_record(_data, clip_id)
    caption = autopost.write_tiktok_caption(clip, ctx)
    try:
        url, _ = share.link(Path(_data) / (clip_id + '.mp4'), clip.get('title') or 'Clip', caption)
    except Exception:      # noqa: BLE001
        url = ''
    return caption, url


def _tiktok_connected():
    try:
        import social_accounts
        return bool(social_accounts.vault('tiktok').get('access_token'))
    except Exception:      # noqa: BLE001
        return False


def _buttons(rid, disabled=False):
    import discord
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label='Publish', emoji='✅', style=discord.ButtonStyle.success, custom_id=f'clip:pub:{rid}', disabled=disabled))
    view.add_item(discord.ui.Button(label='Edit', emoji='✏️', style=discord.ButtonStyle.secondary, custom_id=f'clip:edit:{rid}', disabled=disabled))
    view.add_item(discord.ui.Button(label='Skip', emoji='❌', style=discord.ButtonStyle.danger, custom_id=f'clip:skip:{rid}', disabled=disabled))
    view.add_item(discord.ui.Button(label='TikTok kit', emoji='🎵', style=discord.ButtonStyle.secondary, custom_id=f'clip:tt:{rid}'))
    if not disabled:          # second row: rate it here, the same rating My clips shows (tap the same star again to clear)
        r = autopost.row(_data, rid)
        stars = autopost.rating(_data, r['clip']) if r else 0
        for n in range(1, 6):
            view.add_item(discord.ui.Button(label=f'{n}★', row=1, custom_id=f'clip:r{n}:{rid}',
                                            style=discord.ButtonStyle.primary if n <= stars else discord.ButtonStyle.secondary))
        options = autopost.channel_options(_data, r) if r else []
        if options:           # third row, with 2+ YouTube channels connected: which one Publish uploads to
            view.add_item(discord.ui.Select(custom_id=f'clip:chan:{rid}', row=2, placeholder='📺 Upload to: pick a channel',
                                            options=[discord.SelectOption(label=f"Upload to: {o['name']}"[:100], value=o['id'], emoji='📺',
                                                                          default=o['selected'],
                                                                          description='Sign in again in Clipynator first' if o.get('sign_in') else None)
                                                     for o in options[:25]]))
    return view


def _channel_name(r):
    """The YouTube channel a review goes to, when there is a choice (2+ channels connected); '' otherwise."""
    return next((o['name'] for o in autopost.channel_options(_data, r) if o['selected']), '') if r else ''


def _pick_channel(rid, values):
    """The 📺 select on a review post: store the picked channel. Returns the note shown on the post; raises ValueError."""
    cid = (values or [''])[0]
    name = autopost.set_review_channel(_data, rid, cid)
    return f'Publish uploads this to **{name}**.'


def _embed(r, note=''):
    import discord
    colour = {'published': 0x3ddc84, 'skipped': 0x6b7280, 'uploading': 0xffb020}.get(r['status'], 0xff5b2e)
    desc = r['description']                    # the card shows the start; the full text is in Edit and is what gets uploaded
    e = discord.Embed(title=r['title'][:256], description=desc[:420] + ('…' if len(desc) > 420 else ''), colour=colour)
    e.add_field(name='Score', value=str(r['score']))
    if r['streamer']:
        e.add_field(name='Creator', value=r['streamer'][:100])
    channel = _channel_name(r) if r['status'] in ('pending', 'writing', 'failed', 'uploading') else ''
    if channel:
        e.add_field(name='Channel', value='📺 ' + channel[:100])
    tags = ', '.join(r['tags'])
    e.add_field(name=f"Tags ({len(r['tags'])})", value=(tags[:200] + ('…' if len(tags) > 200 else '')) or '—', inline=False)
    stars = autopost.rating(_data, r['clip'])
    e.add_field(name='Your rating', value=('★' * stars + '☆' * (5 - stars)) if stars else 'Not rated yet')
    if note:
        e.add_field(name='Status', value=note[:1000], inline=False)
    e.set_footer(text=f"Clipynator · review {r['id']}")
    return e


async def _post(rid):
    import discord
    r = autopost.row(_data, rid)
    if not r or r['status'] != 'pending' or r['message_id'] or not _channel_id:
        return
    channel = _client.get_channel(_channel_id)
    preview = Path(_data) / (r['clip'] + '.preview.mp4')
    try:
        msg = await channel.send(content='New clip ready for YouTube. Watch it, then tap **Publish**, **Edit** or **Skip**.',
                                 embed=_embed(r), file=discord.File(str(preview), filename='preview.mp4') if preview.is_file() else None,
                                 view=_buttons(rid))
        autopost.update(_data, rid, message_id=str(msg.id))
    except Exception as e:      # noqa: BLE001
        autopost.update(_data, rid, error='Discord post failed: ' + str(e)[-200:])


def _allowed(interaction):
    u, g = interaction.user, interaction.guild
    return bool(g) and (g.owner_id == u.id or getattr(getattr(u, 'guild_permissions', None), 'administrator', False))


try:
    import discord as _discord

    class EditModal(_discord.ui.Modal, title='Edit before publishing'):
        def __init__(self, r):
            super().__init__(timeout=900)
            self.rid = r['id']
            self.t = _discord.ui.TextInput(label='Title', default=r['title'][:100], max_length=100)
            self.d = _discord.ui.TextInput(label='Description', default=r['description'][:4000], style=_discord.TextStyle.paragraph, max_length=4000)
            self.g = _discord.ui.TextInput(label='Tags (comma separated)', default=', '.join(r['tags'])[:500], max_length=500, required=False)
            for item in (self.t, self.d, self.g):
                self.add_item(item)

        async def on_submit(self, interaction):
            autopost.update(_data, self.rid, title=str(self.t.value).strip(), description=str(self.d.value).strip(),
                            tags=autopost._clean_tags(str(self.g.value).split(',')))
            await interaction.response.edit_message(embed=_embed(autopost.row(_data, self.rid), 'Edited. Tap Publish when it looks right.'))

    async def _live_button(interaction, custom_id):
        _, action, cid = custom_id.split(':', 2)
        if not _allowed(interaction):
            await interaction.response.send_message('Only the server owner or an admin can do that.', ephemeral=True)
            return
        import creators
        if action != 'start' or 'enable_auto' not in creators.API:
            await interaction.response.send_message('Open Clipynator to do that.', ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            result = await asyncio.get_running_loop().run_in_executor(None, creators.API['enable_auto'], cid)
        except Exception as e:      # noqa: BLE001
            await interaction.followup.send(f'❗ {e}', ephemeral=True)
            return
        row = next((c for c in creators.read_store(_data) if c['id'] == cid), None)
        if row:
            await _live_event({'recording': 'recording', 'waiting': 'waiting'}.get(result, 'ended'), dict(row, auto=True), creators.META.get(cid, {}))
        await interaction.followup.send({'recording': '✅ Auto-clip is on: recording and clipping now.',
                                         'waiting': '✅ Auto-clip is on. Another stream is being recorded, so this one starts when that ends.',
                                         'offline': '✅ Auto-clip is on, but they seem to have just gone offline.'}[result], ephemeral=True)

    class Bot(_discord.Client):
        async def setup_hook(self):
            self.tree = _discord.app_commands.CommandTree(self)

            @self.tree.command(name='clips', description='Your newest clips: pick one to review and publish here')
            async def clips_command(interaction):
                await _recent(interaction)

        async def on_ready(self):
            global _channel_id
            status['app_id'] = self.application_id
            if not self.guilds:
                status.update(state='ready', guild='', channel='', error='The bot is not in a server yet. Use the invite link in Settings.')
                return
            global _log_id
            guild = self.guilds[0]
            cfg = autopost.settings(_data)
            found = {}
            for name, topic in ((cfg['channel'], 'Clipynator: clips waiting for your OK before YouTube.'),
                                (cfg['log_channel'], 'Clipynator: everything uploaded to YouTube, one line each.'),
                                (cfg['live_channel'], 'Clipynator: who is live right now. Tap Start auto-clipping to clip them.')):
                channel = next((c for c in guild.text_channels if c.name == name), None)
                if channel is None:
                    try:
                        channel = await guild.create_text_channel(name, topic=topic)
                    except _discord.Forbidden:
                        status.update(state='error', guild=guild.name, error=f'Create a #{name} channel, or give the bot Manage Channels.')
                        return
                found[name] = channel
            global _live_id
            _channel_id, _log_id, _live_id = found[cfg['channel']].id, found[cfg['log_channel']].id, found[cfg['live_channel']].id
            try:                       # /clips: synced to this server so it shows up at once (a global sync takes up to an hour)
                self.tree.copy_global_to(guild=guild)
                await self.tree.sync(guild=guild)
            except Exception as e:      # noqa: BLE001 - e.g. invited without the commands scope: the buttons still work
                print('Discord /clips not registered:', str(e)[-200:])
            status.update(state='ready', guild=guild.name, channel='#' + cfg['channel'], error='')
            uploaded = autopost.youtube_uploads(_data)
            import learn
            for r in sorted(autopost.queue(_data, 1000), key=lambda x: x['decided'] or x['created']):   # catch up and tidy
                goes = autopost.target_channel(_data, r)                    # the same clip may still go to another channel
                done = [u for u in uploaded.get(learn.moment_id(_data, r['clip']), []) if u['channel_id'] == goes]
                if r['status'] == 'pending' and done:                       # uploaded elsewhere: not waiting any more
                    autopost.update(_data, r['id'], status='published', youtube_id=done[0]['id'], decided=done[0]['at'], log_id='dup')
                    await _remove_post(r['id'])
                elif r['status'] == 'published' and r['youtube_id']:
                    await _log_upload(r['id'])
                    await _remove_post(r['id'])
                elif r['status'] == 'skipped':
                    await _remove_post(r['id'])
                elif r['status'] == 'pending' and not r['message_id']:
                    await _post(r['id'])
            with autopost.db(_data) as con:                                 # TikTok posts made while the bot was offline
                missed = [x['id'] for x in con.execute('select id from manual_posts where log_id is null order by at')]
            for pid in missed:
                await _log_manual(pid)

        async def on_guild_join(self, guild):
            await self.on_ready()

        async def on_interaction(self, interaction):
            cid = (interaction.data or {}).get('custom_id', '') if interaction.type == _discord.InteractionType.component else ''
            if cid.startswith('live:'):
                await _live_button(interaction, cid)
                return
            if cid == 'pick:clip':
                await _picked(interaction, ((interaction.data or {}).get('values') or [''])[0])
                return
            if not cid.startswith('clip:'):
                return
            _, action, rid = cid.split(':', 2)
            if not _allowed(interaction):
                await interaction.response.send_message('Only the server owner or an admin can do that.', ephemeral=True)
                return
            r = autopost.row(_data, rid)
            if not r:
                await interaction.response.send_message('This clip is no longer in the queue.', ephemeral=True)
                return
            if action == 'chan':          # 📺 which YouTube channel Publish uploads to
                try:
                    note = _pick_channel(rid, (interaction.data or {}).get('values'))
                except ValueError as e:
                    await interaction.response.send_message(f'❗ {e}', ephemeral=True)
                    return
                await interaction.response.edit_message(embed=_embed(autopost.row(_data, rid), note), view=_buttons(rid))
                return
            if action[:1] == 'r' and action[1:].isdigit():      # star buttons: same rating as the app's My clips
                n = int(action[1:])
                n = 0 if autopost.rating(_data, r['clip']) == n else n
                await asyncio.get_running_loop().run_in_executor(None, autopost.rate, _data, r['clip'], n)
                await interaction.response.edit_message(embed=_embed(r, f'Rated {n}★ (shows in My clips).' if n else 'Rating cleared.'),
                                                        view=_buttons(rid))
                return
            if action == 'tt' and _tiktok_connected():      # straight to the TikTok inbox
                await interaction.response.defer(ephemeral=True, thinking=True)
                try:
                    _, caption = await asyncio.get_running_loop().run_in_executor(None, autopost.send_tiktok_draft, _data, r['clip'])
                except Exception as e:      # noqa: BLE001
                    await interaction.followup.send(f'❗ {e}', ephemeral=True)
                    return
                await interaction.followup.send('📲 Sent to your TikTok inbox. Tap the TikTok notification, paste the caption below, post. '
                                                'It is marked posted by itself once TikTok sees it.', ephemeral=True)
                await interaction.followup.send(caption, ephemeral=True)
                return
            if action == 'tt':            # TikTok share kit, only you see it: caption + phone link (home Wi-Fi)
                await interaction.response.defer(ephemeral=True, thinking=True)
                try:
                    caption, url = await asyncio.get_running_loop().run_in_executor(None, _tiktok_kit, r['clip'])
                except Exception as e:      # noqa: BLE001
                    await interaction.followup.send(f'❗ {e}', ephemeral=True)
                    return
                view = _discord.ui.View(timeout=None)
                view.add_item(_discord.ui.Button(label='I posted it on TikTok', emoji='✅', style=_discord.ButtonStyle.success,
                                                 custom_id=f'clip:ttdone:{rid}'))
                link = f'📱 Phone link (home Wi-Fi, 30 min): {url}' if url else '📱 No phone link: the PC is not on a network.'
                await interaction.followup.send(f'**TikTok kit** · copy the caption, download on your phone, post in the TikTok app.\n'
                                                f'```\n{caption}\n```\n{link}', view=view, ephemeral=True)
                return
            if action == 'ttdone':
                await asyncio.get_running_loop().run_in_executor(None, autopost.mark_posted, _data, r['clip'], 'tiktok', '')
                await interaction.response.edit_message(content='✅ Marked as posted on TikTok (badge in My clips, line in #uploaded).', view=None)
                return
            if action == 'edit':
                await interaction.response.send_modal(EditModal(r))
            elif action == 'skip':
                autopost.skip(_data, rid)
                await interaction.response.edit_message(content='❌ Skipped. This post disappears in a few seconds.', embed=None,
                                                        view=_buttons(rid, True), attachments=[])
                await _remove_post(rid, 5)
            elif action == 'pub':
                where = _channel_name(r) or 'YouTube'
                autopost.update(_data, rid, status='uploading')
                await interaction.response.edit_message(embed=_embed(autopost.row(_data, rid), f'Uploading to {where}…'), view=_buttons(rid, True))
                try:
                    vid = await asyncio.get_running_loop().run_in_executor(None, autopost.publish, _data, rid)
                except ValueError as e:
                    if (autopost.row(_data, rid) or {}).get('status') == 'uploading':
                        autopost.update(_data, rid, status='pending')      # failed before the upload started: back to waiting
                    await interaction.message.edit(embed=_embed(autopost.row(_data, rid), f'❗ Not uploaded: {e}'), view=_buttons(rid))
                    return
                await interaction.message.edit(content=f'✅ Published{" to " + where if where != "YouTube" else ""}: https://youtube.com/shorts/{vid} · logged in #uploaded',
                                               embed=None, view=_buttons(rid, True), attachments=[])
                await _log_upload(rid)
                await _remove_post(rid, 8)
except ImportError:      # discord.py not installed: auto-publish stays off
    Bot = None
