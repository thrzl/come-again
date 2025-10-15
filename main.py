from starlette.applications import Starlette
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket
from socketio import AsyncClient
from aiohttp import ClientSession
from model import (
    Listen,
    ListenBrainzResponse,
    ListensPayload,
    SpotifyOEmbed,
    iTunesQueryResponse,
    TransformedTrack,
    CalorePalette,
)
from msgspec.json import decode, encode
import asyncio
import uvicorn
import contextlib
from urllib.parse import quote_plus as urlencode
from re import compile as re_compile
from cachetools import LFUCache

spotify_id_regex = re_compile("[A-Za-z0-9]{22}")
feat_artist_regex = re_compile(r"\(feat\. (.*?)\)")
spotify_cdn_regex = re_compile(r"image-cdn-\w{2}\.spotifycdn\.com")
album_cover_cache: LFUCache[str, str] = LFUCache(maxsize=128)
album_palette_cache: LFUCache[str, list[list[int]]] = LFUCache(maxsize=128)


async def resolve_album_cover(track: Listen) -> str | None:
    meta = track.track_metadata
    album_url = meta.additional_info.spotify_album_id or meta.additional_info.spotify_id
    if album_url:
        async with ClientSession() as session:
            res = await session.get(f"https://open.spotify.com/oembed?url={album_url}")
            if res.status in [304, 200]:
                return spotify_cdn_regex.sub(
                    "i.scdn.co",
                    decode(await res.text(), type=SpotifyOEmbed).thumbnail_url,
                ).replace("1e02", "b273", 1)

    async with ClientSession() as session:
        res = await session.get(
            f"https://itunes.apple.com/search?term={urlencode(meta.release_name)}+{urlencode(meta.artist_name)}&country=US&entity=album"
        )
        if res.status in [304, 200]:

            def sanitize_album_name(album: str):
                album = album.replace(" - Single", "").replace(" - EP", "")
                feats = feat_artist_regex.search(album)
                if feats:
                    album = album.replace(feats[0], "").strip()
                return album.lower()

            response = decode(await res.text(), type=iTunesQueryResponse)
            if response.result_count > 0:
                matching_albums = [
                    album
                    for album in response.results
                    if sanitize_album_name(album.collection_name)
                    == meta.release_name.lower()
                ]
                matching_albums = [
                    album
                    for album in matching_albums
                    if meta.artist_name.lower()
                    in [
                        (album.collection_artist_name or "").lower(),
                        album.artist_name.lower(),
                    ]
                ] or matching_albums
                if len(matching_albums) > 0:
                    print("found match from itunes!")
                    return matching_albums[0].artwork_url100.replace(
                        "100x100bb", "500x500bb"
                    )

    print("fallback to mbid resolution")
    if meta.mbid_mapping:
        if mbid := meta.mbid_mapping.caa_release_mbid:
            print(f"caa mbid is here: {mbid}")
            return f"https://coverartarchive.org/release/{mbid}/front-500"

    if release_mbid := meta.additional_info.release_mbid:
        print(f"resolving release mbid: {release_mbid}")
        if result := album_cover_cache.get(release_mbid or "thiswillneverresolve"):
            print("cover art cache hit")
            return result

        print("fetching mbid cover art")
        async with ClientSession() as session:
            res = await session.get(
                f"https://coverartarchive.org/release/{release_mbid}"
            )
            if res.status in [307, 200]:
                print("found")
                album_cover_cache[release_mbid] = (
                    f"https://coverartarchive.org/release/{release_mbid}/front-500"
                )
                return f"https://coverartarchive.org/release/{release_mbid}/front-500"
            else:
                print(f"{res.status} {await res.text()}")
    else:
        print("could not find mbid url")


async def fetch_album_palette(cover_art_url: str) -> list[list[int]]:
    if cached := album_palette_cache.get(cover_art_url):
        return cached
    async with ClientSession() as session:
        res = await session.get(f"https://calore.thrzl.xyz/?image={cover_art_url}")
        if res.status != 200:
            print(f"calore fetch failed {res.status}: {await res.text()}")
            return []
        palette = decode(await res.text(), type=CalorePalette).palette
        album_palette_cache[cover_art_url] = palette
        return palette


class ClientWebSocket:
    def __init__(self, socket: WebSocket):
        self.last_track: TransformedTrack | None = None
        self.socket: WebSocket = socket

    async def update_track(self, track: TransformedTrack):
        if track != self.last_track:
            await self.socket.send_text(encode(track).decode("utf-8"))
            self.last_track = track

    async def receive(self):
        return await self.socket.receive()


class AppState:
    def __init__(self):
        self.last_track: TransformedTrack | None = None
        self.socket: AsyncClient | None = None
        self.clients: set[ClientWebSocket] = set()


# A WebSocket route
async def websocket_endpoint(raw_websocket: WebSocket):
    print("accepting new client...")
    app_state: AppState = raw_websocket.app.state.app_state

    await raw_websocket.accept()

    websocket = ClientWebSocket(raw_websocket)

    if app_state.last_track:
        await websocket.update_track(app_state.last_track)
        print("initial send complete")
    else:
        print("no last track. sending skipped")

    app_state.clients.add(websocket)
    print(f"new client successfully accepted, client count: {len(app_state.clients)}")

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                app_state.clients.discard(websocket)
                print(f"client d/c'd, client count: {len(app_state.clients)}")
                return
            await asyncio.sleep(5)
    except Exception as e:
        app_state.clients.discard(websocket)
        print(f"client d/c'd with error: {e}, client count: {len(app_state.clients)}")
        return


def create_socket_handlers(app_state: AppState) -> AsyncClient:
    socket = AsyncClient()

    @socket.event
    async def connect():
        print("connected!")
        await socket.emit("json", {"user": "thrizzle"})
        print("subscribed")

    @socket.on("playing_now")
    async def on_playing_now(data: str):
        print("new now playing track")

        listen = decode(data, type=Listen)
        transformed = TransformedTrack.from_listen(listen)
        transformed.image_url = await resolve_album_cover(listen) or ""
        if transformed.image_url:
            transformed.image_palette = await fetch_album_palette(transformed.image_url)

        app_state.last_track = transformed
        print(f"{transformed.name} - {transformed.artists[0].artist_credit_name}")
        await broadcast_new_track(app_state.clients, transformed)

    return socket


async def sio_task(socket: AsyncClient) -> None:
    while True:
        await socket.connect(
            "https://listenbrainz.org",
            transports=["websocket"],
            socketio_path="socket.io",
        )
        print("connected to socket")
        await socket.wait()
        print("socket disconnected")


async def broadcast_new_track(clients: set[ClientWebSocket], track: TransformedTrack):
    for client in clients:
        try:
            await client.update_track(track)
        except Exception as e:
            print(f"failed to update client: {e}")


@contextlib.asynccontextmanager
async def lifespan(app: Starlette):
    app_state = AppState()
    app.state.app_state = app_state

    async with ClientSession() as session:
        res = await session.get(
            "https://api.listenbrainz.org/1/user/thrizzle/listens?count=1"
        )
        response_data = decode(
            await res.text(), type=ListenBrainzResponse[ListensPayload]
        )
        raw_listen = response_data.payload.listens[0]

        transformed = TransformedTrack.from_listen(raw_listen)
        transformed.image_url = await resolve_album_cover(raw_listen) or ""
        if transformed.image_url:
            transformed.image_palette = await fetch_album_palette(transformed.image_url)

        app_state.last_track = transformed

    app_state.socket = create_socket_handlers(app_state)

    _ = asyncio.create_task(sio_task(app_state.socket))

    yield

    if app_state.socket:
        await app_state.socket.disconnect()


app = Starlette(
    debug=True,
    routes=[
        WebSocketRoute("/ws", websocket_endpoint),
    ],
    lifespan=lifespan,
)

if __name__ == "__main__":
    try:
        uvicorn.run(app, host="0.0.0.0", port=8000)
    except asyncio.CancelledError:
        print("exiting")
