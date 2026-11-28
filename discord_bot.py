"""Discord review bot for auto-publish (see autopost.py).

Runs inside Clipynator on its own thread and connects out to Discord (nothing on this PC is exposed). It posts each clip for review
in #clip-review with a small preview video and Publish / Edit / Skip buttons. Only the server owner or an administrator can press
them. Buttons are matched by their custom id ('clip:pub:<review id>'), so they keep working after Clipynator restarts.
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
    """A clip went up to YouTube (Upload button or Publish): post it in #clip-review and mark any review posts of the same clip
    as uploaded, with their buttons switched off. Called from any thread; does nothing while the bot is offline (on_ready
    catches up)."""
    if _client and _loop and status['state'] == 'ready':
        asyncio.run_coroutine_threadsafe(_announce(rid, list(others)), _loop)


async def _announce(rid, others):
    r = autopost.row(_data, rid)
    if not r or not r['youtube_id'] or not _channel_id:
        return
    link = f"https://youtube.com/shorts/{r['youtube_id']}"
    for oid in others:
        await _mark_uploaded(oid, link)
    if not r['message_id']:                     # uploaded from Clipynator, not with this channel's Publish button: say so here
        import discord
        e = discord.Embed(title=r['title'][:256], url=link, description=link, colour=0x3ddc84)
        if r['streamer']:
            e.add_field(name='Streamer', value=r['streamer'][:100])
        e.set_footer(text='Uploaded from Clipynator')
        try:
            msg = await _client.get_channel(_channel_id).send(content='✅ **Uploaded to YouTube**', embed=e)
            autopost.update(_data, rid, message_id=str(msg.id))
        except Exception:      # noqa: BLE001
            pass


async def _mark_uploaded(rid, link):
    """Edit a review post: uploaded, link, buttons off."""
    r = autopost.row(_data, rid)
    if not r or not r['message_id'] or not _channel_id:
        return
    try:
        msg = await _client.get_channel(_channel_id).fetch_message(int(r['message_id']))
        await msg.edit(content=f'✅ Already uploaded: {link}', embed=_embed(r, 'Uploaded to YouTube (from Clipynator). Nothing to do here.'),
                       view=_buttons(rid, True), attachments=[])
    except Exception:      # noqa: BLE001 - the post was deleted or is too old: nothing to update
        pass


def _buttons(rid, disabled=False):
    import discord
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label='Publish', emoji='✅', style=discord.ButtonStyle.success, custom_id=f'clip:pub:{rid}', disabled=disabled))
    view.add_item(discord.ui.Button(label='Edit', emoji='✏️', style=discord.ButtonStyle.secondary, custom_id=f'clip:edit:{rid}', disabled=disabled))
    view.add_item(discord.ui.Button(label='Skip', emoji='❌', style=discord.ButtonStyle.danger, custom_id=f'clip:skip:{rid}', disabled=disabled))
    return view


def _embed(r, note=''):
    import discord
    colour = {'published': 0x3ddc84, 'skipped': 0x6b7280, 'uploading': 0xffb020}.get(r['status'], 0xff5b2e)
    e = discord.Embed(title=r['title'][:256], description=r['description'][:3500], colour=colour)
    e.add_field(name='Score', value=str(r['score']))
    if r['streamer']:
        e.add_field(name='Streamer', value=r['streamer'][:100])
    e.add_field(name='Tags', value=(', '.join(r['tags']) or '—')[:1000], inline=False)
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
            guild = self.guilds[0]
            name = autopost.settings(_data)['channel']
            channel = next((c for c in guild.text_channels if c.name == name), None)
            if channel is None:
                try:
                    channel = await guild.create_text_channel(name, topic='Clipynator: clips waiting for your OK before YouTube.')
                except _discord.Forbidden:
                    status.update(state='error', guild=guild.name, error=f'Create a #{name} channel, or give the bot Manage Channels.')
                    return
            _channel_id = channel.id
            status.update(state='ready', guild=guild.name, channel='#' + channel.name, error='')
            uploaded = autopost.uploads_by_moment(_data)
            import learn
            for r in autopost.queue(_data, 1000):      # catch up on what happened while the bot was offline
                done = uploaded.get(learn.moment_id(_data, r['clip']))
                if r['status'] == 'pending' and done:                       # uploaded elsewhere: mark its post, don't offer it
                    autopost.update(_data, r['id'], status='published', youtube_id=done[0]['id'], decided=done[0]['at'])
                    await _mark_uploaded(r['id'], done[0]['url'])
                elif r['status'] == 'published' and r['youtube_id'] and not r['message_id'] and (time.time() - (r['decided'] or 0)) < 86400:
                    await _announce(r['id'], [])                             # uploaded in the last day but never announced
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
            if action == 'edit':
                await interaction.response.send_modal(EditModal(r))
            elif action == 'skip':
                autopost.skip(_data, rid)
                await interaction.response.edit_message(content='Skipped.', embed=_embed(autopost.row(_data, rid), 'Skipped: not uploaded.'),
                                                        view=_buttons(rid, True), attachments=[])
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
                await interaction.message.edit(content=f'✅ Published: https://youtube.com/shorts/{vid}',
                                               embed=_embed(autopost.row(_data, rid), 'Live on YouTube.'), view=_buttons(rid, True), attachments=[])
except ImportError:      # discord.py not installed: auto-publish stays off
    Bot = None
