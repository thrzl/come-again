# lb-ws-py

returns a simplified form of listenbrainz now playing data over websockets

## how it works

startup goes like this:

1. fetch last played track from listenbrainz, just to make sure we have something to send whenever a client connects
2. connect to listenbrainz over socket.io
3. subscribe to now playing data

when we receive a new track:

1. find the best cover art by checking if spotify data is there (meant to be used with [spot2lb](https://github.com/thrzl/spot2lb)) and then checking if it has a cover art archive entry
2. if so, fetch cover art from [calore](https://github.com/thrzl/calore)
3. store the transformed track, and broadcast it to all the clients
