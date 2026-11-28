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


def invite_url():
    return (f"https://discord.com/oauth2/authorize?client_id={status['app_id']}&scope=bot&permissions={PERMISSIONS}"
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


def announce_upload(data, rid, others=()):
    """A clip went up to YouTube (Upload button or Publish): log it in #uploaded and remove any review posts of the same clip from
    #clip-review. Called from any thread; does nothing while the bot is offline (on_ready catches up)."""
    if _client and _loop and status['state'] == 'ready':
        asyncio.run_coroutine_threadsafe(_announce(rid, list(others)), _loop)


async def _announce(rid, others):
    await _log_upload(rid)
    for oid in others:                          # the same clip was also waiting for review: it is done now
        await _remove_post(oid)


async def _log_upload(rid):
    """The clip's one compact line in #uploaded, written once."""
    import discord
    r = autopost.row(_data, rid)
    if not r or not r['youtube_id'] or r.get('log_id') or not _log_id:
        return
    if any(x['youtube_id'] == r['youtube_id'] and x.get('log_id') for x in autopost.queue(_data, 1000) if x['id'] != rid):
        autopost.update(_data, rid, log_id='dup')       # a second review of the same upload: one line per video
        return
    link = f"https://youtube.com/shorts/{r['youtube_id']}"
    when = time.strftime('%d %b %H:%M', time.localtime(r['decided'] or time.time()))
    e = discord.Embed(title=r['title'][:256], url=link, colour=0x3ddc84,
                      description=f"▶ {link}" + (f" · 🎮 {r['streamer'][:60]}" if r['streamer'] else '') + f" · {when}")
    try:
        msg = await _client.get_channel(_log_id).send(embed=e)
        autopost.update(_data, rid, log_id=str(msg.id))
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


def _buttons(rid, disabled=False):
    import discord
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label='Publish', emoji='✅', style=discord.ButtonStyle.success, custom_id=f'clip:pub:{rid}', disabled=disabled))
    view.add_item(discord.ui.Button(label='Edit', emoji='✏️', style=discord.ButtonStyle.secondary, custom_id=f'clip:edit:{rid}', disabled=disabled))
    view.add_item(discord.ui.Button(label='Skip', emoji='❌', style=discord.ButtonStyle.danger, custom_id=f'clip:skip:{rid}', disabled=disabled))
    if not disabled:          # second row: rate it here, the same rating My clips shows (tap the same star again to clear)
        r = autopost.row(_data, rid)
        stars = autopost.rating(_data, r['clip']) if r else 0
        for n in range(1, 6):
            view.add_item(discord.ui.Button(label=f'{n}★', row=1, custom_id=f'clip:r{n}:{rid}',
                                            style=discord.ButtonStyle.primary if n <= stars else discord.ButtonStyle.secondary))
    return view


def _embed(r, note=''):
    import discord
    colour = {'published': 0x3ddc84, 'skipped': 0x6b7280, 'uploading': 0xffb020}.get(r['status'], 0xff5b2e)
    desc = r['description']                    # the card shows the start; the full text is in Edit and is what gets uploaded
    e = discord.Embed(title=r['title'][:256], description=desc[:420] + ('…' if len(desc) > 420 else ''), colour=colour)
    e.add_field(name='Score', value=str(r['score']))
    if r['streamer']:
        e.add_field(name='Streamer', value=r['streamer'][:100])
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

    class Bot(_discord.Client):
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
                                (cfg['log_channel'], 'Clipynator: everything uploaded to YouTube, one line each.')):
                channel = next((c for c in guild.text_channels if c.name == name), None)
                if channel is None:
                    try:
                        channel = await guild.create_text_channel(name, topic=topic)
                    except _discord.Forbidden:
                        status.update(state='error', guild=guild.name, error=f'Create a #{name} channel, or give the bot Manage Channels.')
                        return
                found[name] = channel
            _channel_id, _log_id = found[cfg['channel']].id, found[cfg['log_channel']].id
            status.update(state='ready', guild=guild.name, channel='#' + cfg['channel'], error='')
            uploaded = autopost.uploads_by_moment(_data)
            import learn
            for r in sorted(autopost.queue(_data, 1000), key=lambda x: x['decided'] or x['created']):   # catch up and tidy
                done = uploaded.get(learn.moment_id(_data, r['clip']))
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

        async def on_guild_join(self, guild):
            await self.on_ready()

        async def on_interaction(self, interaction):
            cid = (interaction.data or {}).get('custom_id', '') if interaction.type == _discord.InteractionType.component else ''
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
            if action[:1] == 'r' and action[1:].isdigit():      # star buttons: same rating as the app's My clips
                n = int(action[1:])
                n = 0 if autopost.rating(_data, r['clip']) == n else n
                await asyncio.get_running_loop().run_in_executor(None, autopost.rate, _data, r['clip'], n)
                await interaction.response.edit_message(embed=_embed(r, f'Rated {n}★ (shows in My clips).' if n else 'Rating cleared.'),
                                                        view=_buttons(rid))
                return
            if action == 'edit':
                await interaction.response.send_modal(EditModal(r))
            elif action == 'skip':
                autopost.skip(_data, rid)
                await interaction.response.edit_message(content='❌ Skipped. This post disappears in a few seconds.', embed=None,
                                                        view=_buttons(rid, True), attachments=[])
                await _remove_post(rid, 5)
            elif action == 'pub':
                autopost.update(_data, rid, status='uploading')
                await interaction.response.edit_message(embed=_embed(autopost.row(_data, rid), 'Uploading to YouTube…'), view=_buttons(rid, True))
                try:
                    vid = await asyncio.get_running_loop().run_in_executor(None, autopost.publish, _data, rid)
                except ValueError as e:
                    if (autopost.row(_data, rid) or {}).get('status') == 'uploading':
                        autopost.update(_data, rid, status='pending')      # failed before the upload started: back to waiting
                    await interaction.message.edit(embed=_embed(autopost.row(_data, rid), f'❗ Not uploaded: {e}'), view=_buttons(rid))
                    return
                await interaction.message.edit(content=f'✅ Published: https://youtube.com/shorts/{vid} · logged in #uploaded',
                                               embed=None, view=_buttons(rid, True), attachments=[])
                await _log_upload(rid)
                await _remove_post(rid, 8)
except ImportError:      # discord.py not installed: auto-publish stays off
    Bot = None
