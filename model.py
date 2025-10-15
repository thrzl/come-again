from __future__ import annotations

from typing import Generic, Optional, TypeVar

from msgspec import Struct


class SpotifyOEmbed(Struct):
    thumbnail_url: str


class iTunesQueryResult(Struct, rename="camel"):
    artwork_url100: str
    collection_name: str
    track_count: int
    artist_name: str
    collection_artist_name: str | None = None


class iTunesQueryResponse(Struct, rename="camel"):
    result_count: int
    results: list[iTunesQueryResult]


class CalorePalette(Struct):
    palette: list[list[int]]


class SpotifyImage(Struct):
    url: str


class VeryPartialSpotifyAlbum(Struct):
    images: list[SpotifyImage]


class TransformedRelease(Struct):
    name: str
    image_url: str
    image_palette: list[list[int]]
    artists: list[Artist]


class TransformedTrack(Struct):
    artists: list[Artist]
    name: str
    release: str
    release_url: str | None = None
    url: str | None = None
    mbid: str | None = None
    image_url: str | None = None
    image_palette: list[list[int]] = []

    @classmethod
    def from_listen(cls, track: Listen):
        ...
        metadata = track.track_metadata
        if (
            metadata.additional_info
            and metadata.additional_info.spotify_album_artist_ids
        ):
            artists = (
                metadata.mbid_mapping.artists
                if metadata.mbid_mapping
                else [
                    Artist(artist_credit_name=artist, artist_mbid="", join_phrase=", ")
                    for artist in metadata.additional_info.artist_names
                ]
            )
            for number, artist in enumerate(artists):
                artist.url = metadata.additional_info.spotify_artist_ids[number]
        else:
            print("metadata.additional_info:", metadata.additional_info)
            print("metadata.mbid_mapping:", metadata.mbid_mapping)
            print(
                "metadata.additional_info.spotify_album_artist_ids:",
                metadata.additional_info.spotify_album_artist_ids,
            )
            artists = (
                metadata.mbid_mapping.artists
                if metadata.mbid_mapping
                else [
                    Artist(artist_credit_name=artist, artist_mbid="", join_phrase=", ")
                    for artist in metadata.additional_info.artist_names
                ]
            )
        return cls(
            name=metadata.track_name,
            artists=artists,
            release=metadata.release_name,
            release_url=metadata.additional_info.spotify_album_id,
            image_url=None,
            image_palette=[],
            url=metadata.additional_info.origin_url,
            mbid=metadata.additional_info.recording_mbid,
        )


class AdditionalInfo(Struct, frozen=True):
    artist_names: list[str]
    tracknumber: int
    discnumber: Optional[int] = None
    duration_ms: Optional[int] = None
    isrc: Optional[str] = None
    music_service: Optional[str] = None
    origin_url: Optional[str] = None
    release_artist_names: Optional[list[str]] = None
    spotify_album_artist_ids: Optional[list[str]] = None
    spotify_album_id: Optional[str] = None
    spotify_artist_ids: Optional[list[str]] = None
    spotify_id: Optional[str] = None
    submission_client: Optional[str] = None
    release_mbid: Optional[str] = None
    recording_mbid: Optional[str] = None


class Listen(Struct, frozen=True):
    track_metadata: TrackMetadata
    playing_now: bool = False


class PlayingNowPayload(Struct):
    count: int
    listens: list[Listen]
    playing_now: bool
    user_id: str


class ListensPayload(Struct):
    count: int
    latest_listen_ts: int
    listens: list[Listen]
    oldest_listen_ts: int
    user_id: str


T = TypeVar("T")


class ListenBrainzResponse(Struct, Generic[T]):
    payload: T


class TrackMetadata(Struct, frozen=True):
    additional_info: AdditionalInfo
    artist_name: str
    release_name: str
    track_name: str
    mbid_mapping: Optional[MbidMapping] = None


class MbidMapping(Struct):
    artist_mbids: list[str]
    artists: list[Artist]
    recording_name: str
    release_mbid: Optional[str] = None
    recording_mbid: Optional[str] = None
    caa_release_mbid: Optional[str] = None
    caa_id: Optional[int] = None


class Artist(Struct):
    artist_credit_name: str
    artist_mbid: str
    join_phrase: str
    url: str = ""


class UserPlayingNow(Struct):
    track_metadata: TrackMetadata
    playing_now: bool
