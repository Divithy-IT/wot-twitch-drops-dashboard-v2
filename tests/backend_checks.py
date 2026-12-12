import sys,asyncio
from types import SimpleNamespace
from unittest.mock import Mock
sys.argv[0]='/TwitchDropsMiner/main.py';sys.path.insert(0,'/TwitchDropsMiner')
from twitch import Twitch,WOT_CHANNEL_ID,DAKILLZOR_CHANNEL_ID
from channel import Channel
from utils import Game,AwaitableValue
from constants import State
async def test():
 client=Twitch.__new__(Twitch)
 client.gui=SimpleNamespace(channels=Mock(),tray=Mock(),status=Mock(),print=Mock(),clear_drop=Mock())
 client.watching_channel=AwaitableValue()
 client._state=State.IDLE
 client._state_change=asyncio.Event()
 game=Game({'id':'27546','name':'World of Tanks'})
 client.wanted_games=[game]
 client.inventory=[SimpleNamespace(game=game,allowed_channels=[],can_earn=lambda c: c.online)]
 official=Channel(client,id=WOT_CHANNEL_ID,login='worldoftanks')
 fallback=Channel(client,id=DAKILLZOR_CHANNEL_ID,login='dakillzor')
 stream=lambda:SimpleNamespace(game=game,drops_enabled=True,viewers=1)
 fallback._stream=stream()
 client.watch(fallback)
 assert client.watching_channel.get_with_default(None) is fallback
 official._stream=stream()
 client.on_channel_update(official,None,official._stream)
 assert client.watching_channel.get_with_default(None) is official
 print('Actual backend stream-up handler: official preempts Dakillzor')
 client.on_channel_update(fallback,fallback._stream,stream())
 assert client.watching_channel.get_with_default(None) is official
 print('Actual backend stream update: fallback cannot preempt official')
 official.set_offline()
 assert client._state is State.CHANNEL_SWITCH
 assert not client.can_watch(official)
 assert client.should_switch(fallback)
 client.watch(fallback)
 assert client.watching_channel.get_with_default(None) is fallback
 print('Actual backend stream-down handler: fallback is eligible and selected')
 client.inventory[0].can_earn=lambda c: False
 assert not client.should_switch(official)
 assert not client.can_watch(fallback)
 print('No eligible drops: both candidates rejected')
asyncio.run(test())

from contextlib import asynccontextmanager

async def test_playlist():
    calls=[]
    playlist=['segment1.ts','segment2.ts','segment3.ts']
    @asynccontextmanager
    async def request(method,url,**kwargs):
        calls.append((method,str(url)))
        response=SimpleNamespace(status=200)
        async def text():return '#EXTM3U\n'+'\n'.join(playlist)+'\n'
        response.text=text
        yield response
    client=SimpleNamespace(gui=SimpleNamespace(channels=Mock()),request=request,watching_channel=AwaitableValue())
    channel=Channel(client,id=DAKILLZOR_CHANNEL_ID,login='dakillzor')
    async def stream_url():return 'https://example.test/stream/index.m3u8'
    channel._stream=SimpleNamespace(broadcast_id=10,get_stream_url=stream_url,_stream_url=None)
    client.watching_channel.set(channel)
    assert await channel._send_watch_playlist()
    assert len([c for c in calls if c[0]=='HEAD'])==3
    assert await channel._send_watch_playlist()
    assert len([c for c in calls if c[0]=='HEAD'])==3
    playlist.append('segment4.ts')
    assert await channel._send_watch_playlist()
    assert len([c for c in calls if c[0]=='HEAD'])==4
    client.watching_channel.clear()
    playlist.append('segment5.ts')
    assert not await channel._send_watch_playlist()
    assert len([c for c in calls if c[0]=='HEAD'])==4
    print('Actual playlist transport: all new segments checked, duplicates skipped, preemption stops requests')

asyncio.run(test_playlist())

from channel import Stream

def test_metadata_preserves_session():
    game={'id':'27546','name':'World of Tanks'}
    client=SimpleNamespace(gui=SimpleNamespace(channels=Mock()),settings=SimpleNamespace(available_drops_check=True))
    channel=Channel(client,id=DAKILLZOR_CHANNEL_ID,login='dakillzor')
    channel._stream=Stream(channel,id=1,game=game,viewers=10,title='before')
    channel._stream._stream_url='https://example.test/playlist.m3u8'
    data={'stream':{'id':'1','viewersCount':20},'broadcastSettings':{'game':game,'title':'after'}}
    channel.external_update(data,[])
    assert channel._stream._stream_url=='https://example.test/playlist.m3u8'
    data['stream']['id']='2'
    channel.external_update(data,[])
    assert channel._stream._stream_url is None
    print('Actual metadata refresh: same broadcast preserves playback session, new broadcast resets it')

test_metadata_preserves_session()


from collections import deque
from unittest.mock import AsyncMock

async def test_shutdown_clears_session_state():
    client=Twitch.__new__(Twitch)
    client.gui=SimpleNamespace(channels=Mock(),clear_drop=Mock())
    client.watching_channel=AwaitableValue()
    client._watching_task=None
    client._mnt_task=None
    client._session=None
    client.websocket=SimpleNamespace(stop=AsyncMock())
    client._drops={}
    client.channels={}
    client.inventory=[]
    client._auth_state=SimpleNamespace(clear=Mock())
    client.wanted_games=[]
    client._mnt_triggers=deque()
    client._preferred_channels={1: object()}
    client._inventory_fetched_at=1
    client._watch_success_at=1
    await client.shutdown()
    assert not hasattr(client,'_preferred_channels')
    assert not hasattr(client,'_watch_success_at')
    assert client._inventory_fetched_at==0
    print('Actual shutdown: playback state cannot leak into the next Twitch session')

asyncio.run(test_shutdown_clears_session_state())
