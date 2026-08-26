#Copyright (c) 2021 - MIT License

"""
**Mixer module**

The module provides function to load sounds and mixer to play sounds.
"""

from pyjsdl.time import Time
from pyjsdl import env
from pyjsdl import constants as Const


# Module-level references to the Web Audio context and master gain.
# These are set once by Mixer.__init__ and read by Channel/Sound.
_ctx = None            # AudioContext
_master = None         # master GainNode -> ctx.destination


# JS typeof shim — bound once at module scope. Transcrypt doesn't expose
# a direct Python wrapper for JavaScript's `typeof`, so we keep this
# function value around and call it from places that need to distinguish
# 'undefined' / 'object' / 'function' etc. on a live JavaScript value.
_typeof = __pragma__('js', '{}', '''
function (obj) {
    return typeof obj;
};
''')


# Bytes-like normalization shim — given a Uint8Array / ArrayBuffer /
# Node Buffer / generic object with byteLength+slice, return a plain
# ArrayBuffer copy. Returns null when the input isn't bytes-like. Used
# by Sound._decode_or_store so we can hand the AudioContext a single,
# consistent input type for decodeAudioData.
_to_array_buffer = __pragma__('js', '{}', '''
function (raw) {
    if (raw === null || raw === undefined) {
        return null;
    }
    if (raw instanceof ArrayBuffer) {
        return raw.slice(0);
    }
    if (typeof ArrayBuffer !== 'undefined' &&
        typeof ArrayBuffer.isView === 'function' &&
        ArrayBuffer.isView(raw)) {
        return raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength);
    }
    if (typeof raw === 'object' &&
        typeof raw.byteLength === 'number' &&
        typeof raw.slice === 'function') {
        return raw.slice(0);
    }
    return null;
}
''')


# decodeAudioData returns either an AudioBuffer (sync, in some test
# fakes) or a Promise<AudioBuffer>. Bind a small wrapper that runs
# the synchronous path through immediately and dispatches the promise
# path via a Python callback. The channel/sound is passed in so the
# callback can attach the decoded buffer to the right object.
_decode_audio = __pragma__('js', '{}', '''
function (ctx, ab, onResolved, onRejected) {
    var maybe = ctx.decodeAudioData(ab);
    if (maybe && typeof maybe.then === 'function') {
        maybe.then(onResolved, onRejected);
    } else {
        onResolved(maybe);
    }
}
''')


class Mixer:
    """
    Mixer object.
    """

    def __init__(self):
        """
        Initialize mixer object.
        """
        global _ctx, _master
        # Construct (or reuse) a single AudioContext per page. Browsers start
        # the context in 'suspended' state until a user gesture calls
        # resume(); _do_play() handles the resume() call. In non-browser
        # environments (e.g. Node), leave _ctx as None so the rest of the
        # API still constructs and is testable.
        __pragma__('js', '{}', '''
            if (typeof window !== 'undefined') {
                if (!window._mixerAudioCtx) {
                    var Ctx = window.AudioContext || window.webkitAudioContext;
                    if (Ctx) { window._mixerAudioCtx = new Ctx(); }
                }
                _ctx = window._mixerAudioCtx;
            }
        ''')
        if _ctx is not None:
            _master = _ctx.createGain()
            _master.gain.value = 1.0
            _master.connect(_ctx.destination)

        Sound._mixer = self
        Channel._mixer = self
        Channel._ctx = _ctx
        Sound._ctx = _ctx
        self.Sound = Sound
        self.Channel = self._get_channel
        self._channel_max = 8
        self._channels = {}
        self._channel_available = [id for id in
                                   range(self._channel_max-1,-1,-1)]
        self._channel_active = []
        self._channel_reserved = []
        self._channel_reserved_num = 0
        self._channel_process = set()
        self._channel_process_end = set()
        for id in range(self._channel_max):
            self._get_channel(id)
        self.music = Music()
        self._time = Time()
        self._timerid = 0
        self._processing = False
        self._active = False
        self._initialized = True

    def init(self, *args, **kwargs):
        """
        Mixer initialization.
        """
        if not self._initialized:
            self._initialized = True
        return None

    def pre_init(self,  *args, **kwargs):
        """
        Mixer initialization.
        """
        self.init()
        return None

    def quit(self):
        """
        Stop mixer processing and release resources.
        """
        self.music._channel.stop()
        self.stop()
        self._initialized = False
        return None

    def get_init(self):
        """
        Get the audio format initialized.
        """
        if self._initialized:
            return self._initialized
        else:
            return None

    def stop(self):
        """
        Stop mixer channels.
        """
        for id in self._channel_active:
            ch = self._channels.get(id)
            if ch is not None and self._is_user_controllable(ch):
                ch.stop()
        return None

    def fadeout(self, time):
        """
        Fadeout mixer channels in given time.
        """
        for id in self._channel_active:
            ch = self._channels.get(id)
            if ch is not None and self._is_user_controllable(ch):
                ch.fadeout(time)
        return None

    def pause(self):
        """
        Pause mixer channels.
        """
        for id in self._channel_active:
            ch = self._channels.get(id)
            if ch is not None and self._is_user_controllable(ch):
                ch.pause()
        return None

    def unpause(self):
        """
        Unpause mixer channels.
        """
        for id in self._channel_active:
            ch = self._channels.get(id)
            if ch is not None and self._is_user_controllable(ch):
                ch.unpause()
        return None

    def set_num_channels(self, count):
        """
        Set maximum mixer channels.

        Argument channel count.
        """
        if count >= self._channel_max:
            current = self._channel_max
            self._channel_max = count
            for id in range(current, count):
                self._get_channel(id)
                self._channel_available.insert(0, id)
        elif count >= 0:
            current = self._channel_max
            self._channel_max = count
            for id in range(count, current):
                if str(id) in self._channels.keys():
                    if self._channels[id] is not None:
                        self._channels[id].stop()
                    self._channels.pop(id)
                if id in self._channel_available:
                    self._channel_available.remove(id)
        return None

    def get_num_channels(self):
        """
        Get maximum mixer channels.
        """
        return self._channel_max

    def set_reserved(self, count):
        """
        Reserve channel.

        Argument reserved channel count.
        """
        if count > self._channel_max:
            count = self._channel_max
        elif count < 0:
            count = 0
        self._channel_reserved_num = count
        self._channel_reserved = []
        for id in range(self._channel_reserved_num):
            self._channel_reserved.append(id)
            if id in self._channel_available:
                self._channel_available.remove(id)
        return None

    def find_channel(self, force=False):
        """
        Get an inactive mixer channel.

        Optional force attribute return longest running channel if all active.
        """
        if len(self._channel_available) > 0:
            id = self._channel_available.pop()
            self._channel_available.insert(0, id)
            return self._channels[id]
        if self._channel_reserved_num:
            if len(self._channel_reserved) > 0:
                id = self._channel_reserved.pop()
                self._channel_reserved.insert(0, id)
                return self._channels[id]
        if not force:
            return None
        longest = None
        longest_reserved = None
        for id in self._channel_active:
            ch = self._channels.get(id)
            if ch is None or not self._is_user_controllable(ch):
                continue
            if id > self._channel_reserved_num-1:
                longest = id
                break
            elif id > -1:
                if longest_reserved is None:
                    longest_reserved = id
        if longest is not None:
            channel = longest
        else:
            if longest_reserved is not None:
                channel = longest_reserved
            else:
                channel = 0
        return self._channels[channel]

    def get_busy(self):
        """
        Check if mixer channels are actively processing.
        """
        for id in self._channel_active:
            ch = self._channels.get(id)
            if ch is not None and self._is_user_controllable(ch):
                if ch._active:
                    return True
        return False

    def _process(self, id):
        # Web Audio does fades on the audio thread, so this is a no-op now.
        # Kept for API compatibility.
        return None

    def run(self):
        """
        Mixer processing.
        """
        # Driven by Time.set_interval(self, 10). Polls nothing meaningful
        # in the Web Audio version; kept as a no-op so the timed interval
        # can be safely armed/disarmed.
        if self._active:
            for id in list(self._channel_process):
                if self._channels[id]._process():
                    self._channel_process_end.add(id)
            if len(self._channel_process_end) > 0:
                for i in range(len(self._channel_process_end)):
                    id = self._channel_process_end.pop()
                    self._channel_process.discard(id)
                if len(self._channel_process) == 0:
                    self._processing = False
                    self._time.clear_interval(self._timerid)
        else:
            if len(self._channel_process) > 0:
                for i in range(len(self._channel_process)):
                    self._channel_process.pop()
            self._processing = False
            self._time.clear_interval(self._timerid)

    def _activate_channel(self, id):
        # Idempotent: if the channel is already active, just ensure the
        # bookkeeping is consistent. (Sound.play() may have already
        # allocated a channel before the buffer finished decoding.)
        if id in self._channel_active:
            return None
        ch = self._channels.get(id)
        if ch is not None and not self._is_user_controllable(ch):
            # ChannelStream tracks its own active state via ch._active;
            # it never enters _channel_active so iteration loops in
            # Mixer.stop/etc. don't touch it.
            return None
        if id > self._channel_reserved_num-1:
            if id in self._channel_available:
                self._channel_available.remove(id)
        elif id > -1:
            if id in self._channel_reserved:
                self._channel_reserved.remove(id)
        self._channel_active.append(id)
        self._active = True
        return None

    def _deactivate_channel(self, id):
        self._channel_active.remove(id)
        if len(self._channel_active) == 0:
            self._active = False

    def _restore_channel(self, id):
        if id > self._channel_reserved_num-1:
            self._channel_available.append(id)
        elif id > -1:
            self._channel_reserved.append(id)

    def _is_user_controllable(self, channel):
        """
        True if `channel` participates in bulk mixer operations
        (Mixer.stop/pause/unpause/fadeout/get_busy, Sound.stop/fadeout/
        get_num_channels). False for ChannelStream — Music has its own
        playback lifecycle that the music-facing API (Music.stop/pause/
        unpause) owns.

        ChannelStream instances skip _channel_active entirely (see
        _activate_channel below), so iteration loops in Mixer.stop/etc.
        don't need to filter by id at all.
        """
        return not isinstance(channel, ChannelStream)

    def _retrieve_channel(self):
        if len(self._channel_available) > 0:
            id = self._channel_available.pop()
            self._channel_active.append(id)
            self._active = True
            return self._channels[id]
        else:
            return None

    def _get_channel(self, id):
        if str(id) in self._channels.keys():
            return self._channels[id]
        else:
            return Channel(id)

    def _register_channel(self, channel):
        id = channel._id
        if id < self._channel_max:
            self._channels[id] = channel
        else:
            raise IndexError('invalid channel index')


class Sound:
    """
    Sound object
    """

    _id = 0
    _mixer = None
    _ctx = None

    def __init__(self, sound_file):
        """
        Initialize sound object.

        Argument sound_file is sound file.
        """
        self._id = Sound._id
        Sound._id += 1
        self._url = None
        self._buffer = None
        self._ready = False
        self._pending = []
        self._volume = 1.0
        self._channel = None
        if isinstance(sound_file, str):
            self._url = sound_file.replace("\\", "/")
            self._fetch_and_decode()
        else:
            # Accept (1) a pre-existing AudioBuffer, or (2) a bytes-like
            # object (Uint8Array / ArrayBuffer / Node Buffer / any object
            # with byteLength + slice) — mirror pygame's Sound(buffer)
            # constructor. The bytes are normalized to an ArrayBuffer via
            # _to_array_buffer, then decoded via the AudioContext.
            self._decode_or_store(sound_file)
            self._ready = True

    def _decode_or_store(self, sound_file):

        # Fast path: already an AudioBuffer (duck-typed). Store as-is.
        if (hasattr(sound_file, 'numberOfChannels') and
                hasattr(sound_file, 'duration') and
                hasattr(sound_file, 'getChannelData')):
            self._buffer = sound_file
            return None
        # No browser AudioContext (Node test or pre-init browser) — keep
        # the raw input as the buffer so callers can still inspect it.
        c = Sound._ctx
        if c is None:
            self._buffer = sound_file
            return None
        # Normalize the bytes-like input to an ArrayBuffer via the
        # module-level shim. Returns null when the input isn't bytes-like.
        ab = _to_array_buffer(sound_file)
        if ab is None:
            self._buffer = sound_file
            return None
        # Decode via the AudioContext. The shim handles both sync and
        # promise-returning decodeAudioData implementations.
        snd = self
        def _on_resolved(decoded):
            snd._buffer = decoded
        def _on_rejected(err):
            try:
                if _typeof(console) != 'undefined':
                    console.error('Sound bytes-decode failed', err)
            except Exception:
                pass
            snd._buffer = ab
        _decode_audio(c, ab, _on_resolved, _on_rejected)
        return None

    def _fetch_and_decode(self):

        url = self._url
        c = Sound._ctx
        snd = self
        __pragma__('js', '{}', '''
            if (c && typeof fetch === 'function') {
                fetch(url).then(function (r) {
                    return r.arrayBuffer();
                }).then(function (ab) {
                    return c.decodeAudioData(ab);
                }).then(function (decoded) {
                    snd._buffer = decoded;
                    snd._ready = true;
                    var pending = snd._pending;
                    snd._pending = [];
                    for (var i = 0; i < pending.length; i++) {
                        try { pending[i](); } catch (e) { if (typeof console !== 'undefined') console.error(e); }
                    }
                }).catch(function (e) {
                    if (typeof console !== 'undefined') console.error('Sound decode failed', url, e);
                });
            } else if (typeof console !== 'undefined') {
                console.warn('AudioContext unavailable; Sound will not play.');
            }
        ''')

    def when_ready(self, cb):

        if self._ready:
            cb()
        else:
            self._pending.append(cb)

    def play(self, loops=0, maxtime=0, fade_ms=0):
        """
        Play sound on mixer channel.

        Argument loops is repeat number or -1 for continuous,
        maxtime is maximum play time, and fade_ms is fade-in time.
        """
        sound = self
        l = loops
        m = maxtime
        f = fade_ms
        # Reserve the channel synchronously so the caller gets a stable
        # reference. The buffer may not be decoded yet, so we leave the
        # channel sitting in _channel_active; _do_play_inner reuses it
        # (and calls _activate_channel which is now idempotent).
        ch = self._mixer._retrieve_channel()
        if ch is None:
            # No free channel. Queue; if/when one frees up this won't
            # auto-start (matches pygame: play() returns None when full).
            def _noop_when_ready():
                pass
            self.when_ready(_noop_when_ready)
            return None
        self._channel = ch
        # when_ready() fires the callback immediately if the buffer is
        # already decoded, so a single queue is sufficient — no separate
        # "ready" branch needed (and avoid creating two competing
        # AudioBufferSourceNodes on the same channel).
        def _do_play():
            if sound._channel is None:
                return None
            sound._channel._play(sound, l, m, f)
            return sound._channel
        self.when_ready(_do_play)
        return self._channel

    def stop(self):
        """
        Stop sound on active channels.
        """
        channels = self._mixer._channels
        for id in self._mixer._channel_active:
            ch = channels.get(id)
            if ch is None:
                continue
            if not self._mixer._is_user_controllable(ch):
                continue
            if ch._sound is not None and ch._sound._id == self._id:
                ch.stop()
        return None

    def fadeout(self, time):
        """
        Fadeout sound on active channels in given time.
        """
        channels = self._mixer._channels
        for id in self._mixer._channel_active:
            ch = channels.get(id)
            if ch is None:
                continue
            if not self._mixer._is_user_controllable(ch):
                continue
            if ch._sound is not None and ch._sound._id == self._id:
                ch.fadeout(time)
        return None

    def set_volume(self, volume):
        """
        Set sound volume.

        Argument volume of value 0.0 to 1.0.
        """
        if volume < 0.0:
            volume = 0.0
        elif volume > 1.0:
            volume = 1.0
        self._volume = volume
        return None

    def get_volume(self):
        """
        Get sound volume.
        """
        return self._volume

    def get_num_channels(self):
        """
        Get number of channels sound is active.
        """
        channels = self._mixer._channels
        channel = 0
        for id in self._mixer._channel_active:
            ch = channels.get(id)
            if ch is None:
                continue
            if not self._mixer._is_user_controllable(ch):
                continue
            if ch._sound is not None and ch._sound._id == self._id:
                channel += 1
        return channel

    def get_length(self):
        """
        Get length of sound sample.
        """
        if self._buffer is not None:
            return self._buffer.duration
        return 0

    # pygame: Sound.get_raw() -> bytes. Returns a copy of the Sound's
    # sample buffer. In Web Audio the buffer is an AudioBuffer, not raw
    # bytes, so we return a copy of channel 0's PCM samples as a
    # Uint8Array — the browser-native bytes-equivalent callers can iterate
    # or wrap as DataView / ArrayBuffer. The copy is independent of the
    # live AudioBuffer (mutating the source PCM afterwards does not
    # change the returned bytes), matching pygame's "Return a copy of
    # the Sound object buffer" semantics.
    def get_raw(self):
        """
        Get sound data.
        """
        if self._buffer is None:
            return None
        try:
            buf = self._buffer
            # AudioBuffer.getChannelData(0) returns a Float32Array. We
            # just need the underlying bytes — slicing the typed array's
            # .buffer gives us a plain ArrayBuffer, which we then wrap
            # via Transcrypt's __new__(Uint8Array, ...) (compiles to
            # `new Uint8Array(<slice>)`). The copy is independent of
            # the live Float32Array, satisfying pygame's "Return a copy"
            # contract.
            ch = buf.getChannelData(0) if hasattr(buf, 'getChannelData') else None
            if ch is None:
                return None
            ch_buf = ch.buffer
            ch_off = ch.byteOffset
            ch_len = ch.byteLength
            src_bytes = ch_buf.slice(ch_off, ch_off + ch_len)
            return __new__(Uint8Array(src_bytes))
        except Exception:
            # Console access is the only JS-only path remaining. Guard
            # so Node (no console) doesn't blow up and so the diagnostic
            # doesn't shadow the original exception. _typeof is the
            # module-level shim defined at the top of this file.
            try:
                if _typeof(console) != 'undefined':
                    console.error('Sound.get_raw failed')
            except Exception:
                pass
            return None

    # Legacy compatibility: get the underlying "Audio" object. With Web
    # Audio, the closest equivalent is the decoded AudioBuffer. Prefer
    # get_raw() for sample bytes — this stays for callers that want the
    # raw AudioBuffer instance.
    def _get_sound_object(self):

        return self._buffer


class Channel:
    """
    Channel object.
    """

    _mixer = None
    _ctx = None

    def __init__(self, id):
        """
        Initialize channel object.

        Argument id specifies channel, value between 0 and maximum mixer channels.
        """
        ctx = Channel._ctx
        self._id = id
        self._sound = None
        self._source = None
        # Per-voice Web Audio graph: source -> gain -> panner -> master.
        self._gain = None
        self._panner = None
        if ctx is not None:
            self._gain = ctx.createGain()
            self._panner = ctx.createStereoPanner()
            self._gain.gain.value = 1.0
            self._panner.pan.value = 0.0
            self._gain.connect(self._panner)
            if _master is not None:
                self._panner.connect(_master)
            else:
                self._panner.connect(ctx.destination)
        self._active = False
        self._pause = False
        self._loops = 0
        self._volume = 1.0
        self._pan = 0.0
        self._queue = None
        self._endevent = None
        self._maxtime = 0
        self._fadein = 0
        self._fadeout = 0
        self._max_timer = 0
        self._fade_timer = 0
        self._started_at = 0
        self._pause_offset = 0
        # Source-location state for set_source_location(angle, distance).
        # angle is in degrees (0 = front, 90 = right, -90/270 = left,
        # 180/±180 = behind). distance is 0..255 — 0 = no attenuation,
        # 255 = max attenuation. Stored as the raw input so subsequent
        # get_source_location-style queries can echo the same scale.
        self._source_angle = 0.0
        self._source_distance = 0.0
        # Lazily-created PannerNode. The current channel graph uses a
        # StereoPannerNode (`_panner`) because set() only models L/R
        # balance. set_source_location needs full 3D positioning, so we
        # graft a PannerNode between `_gain` and `_panner` on first use
        # and remember the wiring so subsequent calls reuse it.
        self._spatial = None
        # Streaming-mode state lives on ChannelStream (Music's channel
        # subclass), not here.
        # Read `_mixer` from the class attribute (`Channel._mixer`) rather
        # than `self._mixer`. Transcrypt's __class__ factory copies base
        # class attributes onto subclasses at class-definition time, so a
        # ChannelStream instance has its own `_mixer` descriptor frozen at
        # `None` and can't see the live `Channel._mixer = self` assignment
        # Mixer.__init__ makes later. Reading the class attribute directly
        # bypasses that shadowing. `_mixer` is set on the class only — no
        # per-instance mutation — so this is safe.
        Channel._mixer._register_channel(self)
        self._ended_handler = lambda event: self._onended(event)

    def _set_sound(self, sound):

        self._sound = sound

    def play(self, sound, loops=0, maxtime=0, fade_ms=0):
        """
        Play sound on channel.

        Argument sound to play, loops is repeat number or -1 for continuous,
        maxtime is maximum play time, and fade_ms is fade-in time.
        """
        if self._sound:
            volume = self._volume
            pan = self._pan
            self.stop()
            self._volume = volume
            self._pan = pan
        self._set_sound(sound)
        self._do_play(sound, loops, maxtime, fade_ms)
        return None

    def _play(self, sound, loops, maxtime, fade_ms):

        self._set_sound(sound)
        self._do_play(sound, loops, maxtime, fade_ms)
        return None

    def _do_play(self, sound, loops, maxtime, fade_ms):

        # ChannelStream overrides this entirely; base Channel only handles
        # buffered-audio playback where the buffer must be decoded before
        # the source node can start.
        if not self._sound or not self._sound._ready:
            # Buffer not yet decoded; queue for when it is ready.
            self._sound = sound
            sound.when_ready(lambda: self._do_play_inner(loops, maxtime, fade_ms))
            return None
        self._do_play_inner(loops, maxtime, fade_ms)
        return None

    def _do_play_inner(self, loops, maxtime, fade_ms):

        # Ensure the AudioContext is running (autoplay policy).
        c = Channel._ctx
        if c is not None and c.state == 'suspended':
            try:
                c.resume()
            except Exception:
                pass

        self._mixer._activate_channel(self._id)
        self._loops = loops
        self._maxtime = maxtime / 1000.0 if maxtime else 0
        self._fadein = fade_ms / 1000.0 if fade_ms else 0
        self._fadeout = 0

        # Base Channel only handles buffered audio. ChannelStream overrides
        # _do_play_inner to route through HTMLMediaElement + MediaElementAudioSourceNode.
        ctx = Channel._ctx
        src = ctx.createBufferSource()
        src.buffer = self._sound._buffer
        src.connect(self._gain)
        src.loop = (loops == -1)
        src.onended = self._ended_handler
        self._source = src

        target = self._volume * self._sound._volume
        now = ctx.currentTime
        self._gain.gain.cancelScheduledValues(now)
        if self._fadein:
            self._gain.gain.setValueAtTime(0.0001, now)
            self._gain.gain.linearRampToValueAtTime(target, now + self._fadein)
        else:
            self._gain.gain.setValueAtTime(target, now)

        src.start(0)
        self._started_at = now
        self._pause_offset = 0
        self._active = True

        if maxtime:
            self._max_timer = self._mixer._time.set_timeout(self, maxtime)

    def _replay(self, offset=0):

        if not self._sound or not self._sound._ready:
            return None
        # ChannelStream overrides _replay to reset el.currentTime on the
        # persistent HTMLMediaElement instead of tearing down a
        # AudioBufferSourceNode.
        ctx = Channel._ctx
        if self._source is not None:
            try:
                self._source.onended = None
            except Exception:
                pass
            try:
                self._source.disconnect()
            except Exception:
                pass
            self._source = None

        src = ctx.createBufferSource()
        src.buffer = self._sound._buffer
        src.connect(self._gain)
        src.loop = (self._loops == -1)
        src.onended = self._ended_handler
        self._source = src

        target = self._volume * self._sound._volume
        now = ctx.currentTime
        self._gain.gain.cancelScheduledValues(now)
        self._gain.gain.setValueAtTime(target, now)

        if offset > 0:
            src.start(0, offset)
        else:
            src.start(0)
        self._started_at = now
        self._active = True
        return None

    # Streaming-mode helpers (_streaming_play/_streaming_stop/_streaming_replay/
    # _attach_stream/_detach_stream) live on ChannelStream, the Music-only
    # subclass defined later in this file.

    def _process(self):
        # Web Audio handles fades on the audio thread; nothing to poll.
        if not self._active:
            return True
        return True

    def run(self):
        """
        Channel processing.
        """
        # Called by the timer stub for either the maxtime timeout or the
        # fadeout timeout. Whichever fired, the action is the same: stop.
        if self._fade_timer:
            self._fade_timer = 0
        if self._max_timer:
            self._max_timer = 0
        if self._sound:
            self._loops = 0
            self.stop()
        return None

    def _onended(self, event=None):

        if not self._active:
            return None
        if self._loops == -1:
            # Source.loop was true; defensive replay only if user didn't
            # call stop manually.
            self._replay()
            return None
        if self._loops > 0:
            self._loops -= 1
            self._replay()
            return None
        # No more loops
        if self._queue:
            snd = self._queue
            self._queue = None
            self.play(snd)
        else:
            self.stop()
        return None

    def stop(self):
        """
        Stop sound on channel.
        """
        if self._sound:
            self._active = False
            # ChannelStream overrides stop() to route through its own
            # _streaming_stop, so this base implementation only handles
            # the buffered case.
            try:
                if self._source is not None:
                    self._source.onended = None
                    self._source.stop()
            except Exception:
                pass
            if self._source is not None:
                try:
                    self._source.disconnect()
                except Exception:
                    pass
                self._source = None
            if self._max_timer:
                self._mixer._time.clear_timeout(self._max_timer)
                self._max_timer = 0
            if self._fade_timer:
                self._mixer._time.clear_timeout(self._fade_timer)
                self._fade_timer = 0
            self._mixer._deactivate_channel(self._id)
            self._sound = None
            self._queue = None
            self._pause = False
            self._loops = 0
            self._maxtime = 0
            self._fadein = 0
            self._fadeout = 0
        # Always reset to defaults, mirroring original behavior.
        self._volume = 1.0
        self._pan = 0.0
        if self._gain is not None:
            ctx = Channel._ctx
            now = ctx.currentTime
            try:
                self._gain.gain.cancelScheduledValues(now)
                self._gain.gain.setValueAtTime(1.0, now)
            except Exception:
                pass
            try:
                self._panner.pan.setValueAtTime(0.0, now)
            except Exception:
                pass
        self._mixer._restore_channel(self._id)
        # Guard `env.event` so partial-import users (those who import
        # `pyjsdl.mixer` without running `pyjsdl.init()`) can still load
        # and play sounds without dragging in the full event system. The
        # event queue is empty in that mode, so dropping the post has no
        # observable effect.
        if self._endevent is not None and env.event is not None:
            env.event.post(self._endevent)
        return None

    def pause(self):
        """
        Pause sound on channel.
        """
        if self._sound:
            if not self._pause:
                # ChannelStream overrides pause() to call audioEl.pause()
                # natively. Base Channel only handles the buffered case
                # with manual offset tracking.
                # Track how far we are into the buffer so unpause can
                # resume from the right position. For looping sources,
                # fold elapsed time into one buffer length.
                ctx = Channel._ctx
                if self._source is not None:
                    elapsed = 0
                    try:
                        elapsed = ctx.currentTime - self._started_at
                    except Exception:
                        elapsed = 0
                    buf = self._sound._buffer
                    if buf is not None and buf.duration and elapsed > 0:
                        try:
                            elapsed = elapsed % buf.duration
                        except Exception:
                            pass
                    try:
                        self._pause_offset = elapsed + self._pause_offset
                    except Exception:
                        self._pause_offset = elapsed
                # Detach the onended handler BEFORE stopping so a
                # _onended invocation cannot trigger a replay.
                try:
                    if self._source is not None:
                        self._source.onended = None
                        self._source.stop()
                except Exception:
                    pass
                if self._source is not None:
                    try:
                        self._source.disconnect()
                    except Exception:
                        pass
                    self._source = None
                self._active = False
                self._pause = True
        return None

    def unpause(self):
        """
        Unpause sound on channel.
        """
        if self._sound:
            if self._pause:
                self._pause = False
                # ChannelStream overrides unpause() to call audioEl.play()
                # natively. _replay() below handles the buffered case:
                # it sets _active = True and starts a fresh source from
                # _pause_offset.
                self._replay(self._pause_offset)
        return None

    def fadeout(self, time):
        """
        Stop sound after fade out time.
        """
        if self._sound:
            ctx = Channel._ctx
            now = ctx.currentTime
            try:
                self._gain.gain.cancelScheduledValues(now)
                self._gain.gain.setValueAtTime(self._gain.gain.value, now)
                self._gain.gain.linearRampToValueAtTime(0.0001, now + time/1000.0)
            except Exception:
                pass
            self._fadeout = time / 1000.0
            # Schedule a stop after the fade completes. The timer's
            # callback (Channel.run) explicitly sets _loops = 0 first so
            # _onended doesn't try to replay.
            self._fade_timer = self._mixer._time.set_timeout(self, time)
        return None

    def set_volume(self, vol_left=None, vol_right=None):
        """
        Set channel volume of sound playing.

        Argument for volume of both speakers.
        Optional second argument for volume of left and right speakers.
        The volume value is 0.0 to 1.0.
        """
        if vol_right is None and vol_left is not None:
            vol_right = vol_left
        if vol_left is None:
            vol_left = 1.0
        if vol_right is None:
            vol_right = 1.0
        if vol_left < 0.0:
            vol_left = 0.0
        elif vol_left > 1.0:
            vol_left = 1.0
        if vol_right < 0.0:
            vol_right = 0.0
        elif vol_right > 1.0:
            vol_right = 1.0
        self._volume = max(vol_left, vol_right)
        pan = vol_right - vol_left
        if pan < -1.0:
            pan = -1.0
        elif pan > 1.0:
            pan = 1.0
        self._pan = pan
        if self._panner is not None:
            ctx = Channel._ctx
            now = ctx.currentTime
            try:
                self._panner.pan.setValueAtTime(pan, now)
            except Exception:
                pass
            if self._active and self._sound:
                g = self._volume * self._sound._volume
                try:
                    self._gain.gain.setValueAtTime(g, now)
                except Exception:
                    pass
        return None

    def get_volume(self):
        """
        Get channel volume for current sound.
        """
        return self._volume

    def set_source_location(self, angle, distance):
        """
        Set channel sound position.
        """
        # pygame-ce: Channel.set_source_location(angle, distance) -> None
        #   angle:    degrees (front=0, right=90, back=180, left=270/-90)
        #   distance: 0..255 (0 = no attenuation, 255 = silent)
        #
        # We model this with Web Audio's PannerNode (HRTF panning model),
        # grafted between `_gain` and `_panner` on first call. The gain
        # node keeps the existing volume math intact; the panner handles
        # L/R balance from set(). All connections are made once and
        # reused on subsequent calls.
        try:
            angle_f = float(angle)
            dist_f = float(distance)
        except Exception:
            return None
        # Clamp inputs to the documented pygame-ce contract.
        if dist_f < 0.0:
            dist_f = 0.0
        elif dist_f > 255.0:
            dist_f = 255.0
        self._source_angle = angle_f
        self._source_distance = dist_f
        ctx = Channel._ctx
        if ctx is None or self._gain is None or self._panner is None:
            return None
        panner = self._spatial
        if panner is None:
            # Wire gain -> PannerNode -> StereoPanner once. Break the
            # existing gain -> panner connection that Channel.__init__
            # created so we can swap in the spatial node. Both
            # connections are deterministic — `disconnect()` with no
            # args removes everything the node emitted.
            try:
                self._gain.disconnect()
            except Exception:
                # disconnect() throws if there are no outgoing edges
                # (e.g. already torn down on a prior call); ignore.
                pass
            try:
                new_panner = ctx.createPanner()
            except Exception:
                # Old Web Audio implementations may not expose
                # createPanner; fall back to a GainNode passthrough so
                # the rest of the channel still works.
                new_panner = None
            if new_panner is not None:
                try:
                    new_panner.panningModel = 'equalpower'
                    new_panner.distanceModel = 'inverse'
                    # inverse distance model: refDistance = 1, max=255 so
                    # distance=255 attenuates to ~0; rolloff=1 (pygame's
                    # 8-bit scale roughly tracks a 1/r curve over [1..255]).
                    new_panner.refDistance = 1
                    new_panner.maxDistance = 255
                    new_panner.rolloffFactor = 1
                    new_panner.connect(self._panner)
                except Exception:
                    new_panner = None
            try:
                self._gain.connect(new_panner if new_panner is not None else self._panner)
            except Exception:
                # If the primary connect failed, fall back to wiring
                # gain -> stereo panner directly. Either way the
                # channel still has a path to the destination.
                try:
                    self._gain.connect(self._panner)
                except Exception:
                    pass
                new_panner = None
            panner = new_panner
            self._spatial = panner
        if panner is None:
            return None
        # Convert pygame's polar (angle°, distance) to Web Audio's
        # right-handed Cartesian (x right, y up, z out of screen).
        # pygame: 0° front, clockwise looking down (so 90° = right,
        # 180° = behind, ±90° = right/left). We map:
        #   x = sin(rad) * distance
        #   z = -cos(rad) * distance   (z positive = away from listener)
        # y stays 0 (the listener is in the horizontal plane).
        try:
            sin_r = 0.0
            cos_r = 1.0
            __pragma__('js', '{}', '''
                var rad = angle_f * Math.PI / 180;
                sin_r = Math.sin(rad);
                cos_r = Math.cos(rad);
            ''')
            x = sin_r * dist_f
            z = -cos_r * dist_f
            now = ctx.currentTime if hasattr(ctx, 'currentTime') else 0
            pos = panner.positionX if hasattr(panner, 'positionX') else None
            if pos is not None:
                # AudioParam-style position (modern browsers).
                try:
                    panner.positionX.setValueAtTime(x, now)
                    panner.positionY.setValueAtTime(0, now)
                    panner.positionZ.setValueAtTime(z, now)
                except Exception:
                    pass
            else:
                # Legacy single-vector interface.
                try:
                    panner.setPosition(x, 0, z)
                except Exception:
                    pass
        except Exception:
            pass
        return None

    def get_source_location(self):
        """
        Get channel sound position.
        """
        # pygame-ce companion to set_source_location — return a
        # 2-tuple of (angle_degrees, distance). Reads back the raw
        # values, NOT the post-transform (x,y,z) the panner stores.
        return (self._source_angle, self._source_distance)

    def get_busy(self):
        """
        Check if channel is processing sound.
        """
        return self._active

    def get_sound(self):
        """
        Get sound open by channel.
        """
        return self._sound

    def queue(self, sound):
        """
        Queue sound to play after current sound ends.
        """
        if not self._sound:
            self.play(sound)
        else:
            self._queue = sound

    def get_queue(self):
        """
        Return queue sound.
        """
        return self._queue

    def set_endevent(self, eventType=None):
        """
        Set endevent for sound channel.

        Argument eventType is event type (eg. USEREVENT+num).
        Without an argument resets endevent to NOEVENT type.

        When `pyjsdl.mixer` is imported without the full `pyjsdl.init()` —
        i.e., `env.event` was never bound to an `Event` instance — there is
        no queue to post to. UserEvent construction would crash on
        `env.event._register_event(...)`. Treating the call as a no-op is
        consistent with the partial-import story: no event queue means no
        events, full stop.
        """
        if env.event is None:
            return None
        if eventType is not None:
            if ( self._endevent is None or
                 self._endevent.type != eventType ):
                self._endevent = env.event.Event(eventType)
        else:
            self._endevent = None

    def get_endevent(self):
        """
        Get endevent type for sound channel.
        """
        if self._endevent is not None:
            return self._endevent.type
        else:
            return Const.NOEVENT


class ChannelStream(Channel):
    """
    Streaming-music channel.

    ChannelStream wraps a persistent HTMLMediaElement + MediaElementAudioSourceNode
    instead of creating a fresh AudioBufferSourceNode per play. Music is the
    only caller. Single-arg set_volume (no stereo pan). Excluded from bulk
    mixer operations (Mixer.stop/pause/unpause/fadeout/get_busy) — Music has
    its own stop/pause/unpause/unload lifecycle that the predicate
    `Mixer._is_user_controllable` enables.
    """

    def __init__(self, id):
        # Inherit _gain + base initialization. Note: base Channel.__init__
        # also creates a StereoPannerNode (_panner) which this subclass
        # never uses; that's a minor waste of two graph nodes per music
        # stream. Acceptable — splitting the constructor to skip _panner
        # would force duplicating ~20 lines of base init.
        #
        # Explicit Channel.__init__(self, id) instead of super().__init__(id):
        # Transcrypt's super() support is finicky with multi-level
        # class hierarchies, and the base Channel class is plain (no
        # super() chain of its own), so calling the parent directly is
        # safe and avoids an extra hop through __class__.
        Channel.__init__(self, id)
        # Re-bind self._mixer to the live class attribute. Transcrypt's
        # __class__ factory copies Channel._mixer = None onto
        # ChannelStream at class-definition time, so even after
        # Mixer.__init__ sets Channel._mixer = self, ChannelStream
        # instances still see their own (frozen) null descriptor.
        # Reset it to a per-instance property pointing at the live
        # Mixer so ChannelStream methods that touch self._mixer
        # (stop / fadeout / _streaming_play) work without rewriting
        # every call site.
        self._mixer = Channel._mixer
        # Streaming-only state. Previously lived on the base Channel class.
        self._streaming = False
        self._stream_element = None
        self._stream_source = None
        # Channel._mixer._register_channel(self) is already called by
        # Channel.__init__, so mixer._channels[-1] ends up holding this.
        # The dict entry is harmless and not consulted during bulk
        # iteration since ChannelStream never enters _channel_active.

    def set_volume(self, volume):
        """
        Single-arg scalar volume. No pan. Writes only to _gain.

        Mirrors Music's actual usage pattern (always called with one
        scalar). The base Channel.set_volume(vol_left, vol_right) is
        unsuitable here because Music never pans and the dual-arg form
        would compute a phantom pan offset against _panner.
        """
        if volume is None:
            return None
        try:
            v = float(volume)
        except Exception:
            return None
        if v < 0.0:
            v = 0.0
        elif v > 1.0:
            v = 1.0
        self._volume = v
        if self._gain is not None:
            ctx = Channel._ctx
            now = ctx.currentTime if ctx is not None else 0
            try:
                self._gain.gain.setValueAtTime(v, now)
            except Exception:
                pass
        return None

    # ---- Entry points that Music calls (overridden to drop the
    # `_use_streaming()` branches from the base class) ----

    def play(self, sound, loops=0, maxtime=0, fade_ms=0):
        """
        Same stop-and-restart guard as base Channel.play, minus pan
        save/restore (ChannelStream has no pan).
        """
        if self._sound:
            volume = self._volume
            self.stop()
            self._volume = volume
        self._set_sound(sound)
        self._do_play(sound, loops, maxtime, fade_ms)
        return None

    def _do_play(self, sound, loops, maxtime, fade_ms):
        # Buffer-ready check is irrelevant in streaming mode — the
        # persistent element is ready as soon as its load() resolves.
        self._sound = sound
        self._do_play_inner(loops, maxtime, fade_ms)
        return None

    def _do_play_inner(self, loops, maxtime, fade_ms):
        # No _mixer._activate_channel call — ChannelStream is not
        # user-controllable, so it never enters _channel_active.
        c = Channel._ctx
        if c is not None and c.state == 'suspended':
            try:
                c.resume()
            except Exception:
                pass
        self._loops = loops
        self._maxtime = maxtime / 1000.0 if maxtime else 0
        self._fadein = fade_ms / 1000.0 if fade_ms else 0
        self._fadeout = 0
        self._streaming_play(loops, maxtime, fade_ms)
        return None

    def _replay(self, offset=0):
        # Reset currentTime on the existing element instead of tearing
        # down + recreating an AudioBufferSourceNode. The element's
        # native onended handler (attached by _streaming_play for finite
        # plays) is preserved across replay.
        el = self._stream_element
        if el is None:
            return None
        try:
            el.currentTime = offset
        except Exception:
            pass
        self._started_at = Channel._ctx.currentTime if Channel._ctx is not None else 0
        self._pause_offset = 0
        self._active = True
        try:
            promise = el.play()
            if promise is not None and hasattr(promise, 'catch'):
                promise.catch(__pragma__('js', '{}', '''
                    function (e) {
                        if (typeof console !== 'undefined') {
                            console.error('music replay rejected', e);
                        }
                    }
                '''))
        except Exception:
            pass
        return None

    def stop(self):
        """
        Stop the streaming channel.

        Routes through _streaming_stop instead of tearing down a
        AudioBufferSourceNode. No _mixer._deactivate_channel call —
        ChannelStream is never in _channel_active.
        """
        if self._sound:
            self._active = False
            self._streaming_stop()
            if self._max_timer:
                self._mixer._time.clear_timeout(self._max_timer)
                self._max_timer = 0
            if self._fade_timer:
                self._mixer._time.clear_timeout(self._fade_timer)
                self._fade_timer = 0
            self._sound = None
            self._queue = None
            self._pause = False
            self._loops = 0
            self._maxtime = 0
            self._fadein = 0
            self._fadeout = 0
        # Always reset gain to defaults, mirroring base behavior.
        # _panner is reset too even though ChannelStream doesn't pan;
        # the write is a harmless setValueAtTime to a node that's at 0.
        self._volume = 1.0
        if self._gain is not None:
            ctx = Channel._ctx
            now = ctx.currentTime if ctx is not None else 0
            try:
                self._gain.gain.cancelScheduledValues(now)
                self._gain.gain.setValueAtTime(1.0, now)
            except Exception:
                pass
            try:
                self._panner.pan.setValueAtTime(0.0, now)
            except Exception:
                pass
        self._mixer._restore_channel(self._id)
        # Same guard as Channel.stop — see note there. ChannelStream inherits
        # the partial-import behavior unchanged.
        if self._endevent is not None and env.event is not None:
            env.event.post(self._endevent)
        return None

    def pause(self):
        # audioEl retains currentTime natively, so unpause resumes from
        # the same offset with no arithmetic required.
        if self._sound:
            if not self._pause:
                try:
                    self._stream_element.pause()
                except Exception:
                    pass
                self._active = False
                self._pause = True
        return None

    def unpause(self):
        if self._sound:
            if self._pause:
                self._pause = False
                try:
                    self._stream_element.play()
                except Exception:
                    pass
                self._active = True
        return None

    def fadeout(self, time):
        # Identical to base Channel.fadeout — gain ramp + set_timeout.
        # The Channel.run timer callback fires self.stop() when the
        # fade completes, which routes through _streaming_stop.
        if self._sound:
            ctx = Channel._ctx
            now = ctx.currentTime if ctx is not None else 0
            try:
                self._gain.gain.cancelScheduledValues(now)
                self._gain.gain.setValueAtTime(self._gain.gain.value, now)
                self._gain.gain.linearRampToValueAtTime(0.0001, now + time/1000.0)
            except Exception:
                pass
            self._fadeout = time / 1000.0
            self._fade_timer = self._mixer._time.set_timeout(self, time)
        return None

    def _onended(self, event=None):
        # Mirrors base Channel._onended. The onended handler is attached
        # by _streaming_play for finite plays; for infinite (loop=true)
        # plays, ended never fires — the browser handles looping
        # natively — and this method is never called.
        if not self._active:
            return None
        if self._loops == -1:
            self._replay()
            return None
        if self._loops > 0:
            self._loops -= 1
            self._replay()
            return None
        if self._queue:
            snd = self._queue
            self._queue = None
            self.play(snd)
        else:
            self.stop()
        return None

    # ---- Streaming helpers (moved from base Channel) ----

    def _streaming_play(self, loops, maxtime, fade_ms):
        ctx = Channel._ctx
        el = self._stream_element
        if el is None:
            return None
        # audioEl.loop=true → the browser loops natively and `ended`
        # never fires. For finite plays the natural end fires `ended`
        # and _onended takes over.
        try:
            el.loop = (loops == -1)
        except Exception:
            pass
        if loops != -1:
            try:
                el.onended = self._ended_handler
            except Exception:
                pass
        else:
            try:
                el.onended = None
            except Exception:
                pass
        target = self._volume * (self._sound._volume if self._sound else 1.0)
        now = ctx.currentTime if ctx is not None else 0
        try:
            self._gain.gain.cancelScheduledValues(now)
        except Exception:
            pass
        if self._fadein:
            try:
                self._gain.gain.setValueAtTime(0.0001, now)
                self._gain.gain.linearRampToValueAtTime(target, now + self._fadein)
            except Exception:
                pass
        else:
            try:
                self._gain.gain.setValueAtTime(target, now)
            except Exception:
                pass
        self._started_at = now
        self._pause_offset = 0
        self._active = True
        try:
            promise = el.play()
            if promise is not None and hasattr(promise, 'catch'):
                promise.catch(__pragma__('js', '{}', '''
                    function (e) {
                        if (typeof console !== 'undefined') {
                            console.error('music play rejected', e);
                        }
                    }
                '''))
        except Exception:
            pass
        if maxtime:
            self._max_timer = self._mixer._time.set_timeout(self, maxtime)
        return None

    def _streaming_stop(self):
        el = self._stream_element
        if el is None:
            return None
        try:
            el.onended = None
        except Exception:
            pass
        try:
            el.pause()
        except Exception:
            pass
        try:
            el.currentTime = 0
        except Exception:
            pass
        return None

    def _attach_stream(self):
        """
        Lazily create the persistent Audio element + MediaElementAudioSourceNode
        and wire it into this channel's _gain.

        Music calls this once during Music.load() and never again until
        Music.unload() runs _detach_stream().
        """
        if self._stream_element is not None:
            return None
        if Channel._ctx is None:
            return None
        ctx = Channel._ctx
        ch_ref = self
        el = None
        src_node = None
        __pragma__('js', '{}', '''
            try {
                var AudioCtor = (typeof window !== 'undefined' && window.Audio) ||
                                (typeof Audio !== 'undefined' ? Audio : null);
                if (!AudioCtor) {
                    throw new Error('HTMLMediaElement Audio constructor not available');
                }
                el = new AudioCtor();
                el.preload = 'auto';
                el.crossOrigin = 'anonymous';
                src_node = ctx.createMediaElementSource(el);
                src_node.connect(ch_ref._gain);
            } catch (e) {
                if (typeof console !== 'undefined') {
                    console.error('music attach stream failed', e);
                }
            }
        ''')
        self._stream_element = el
        self._stream_source = src_node
        self._streaming = True
        return None

    def _detach_stream(self):
        """
        Tear down the persistent element/source.

        removeAttribute('src') + load() releases the decoder and any
        buffered network data. disconnect() on the source node releases
        the audio-graph connection so a future _attach_stream can
        create a fresh one without InvalidStateError.
        """
        el = self._stream_element
        if el is not None:
            try:
                el.onended = None
                el.pause()
                el.currentTime = 0
                el.removeAttribute('src')
                el.load()
            except Exception:
                pass
        if self._stream_source is not None:
            try:
                self._stream_source.disconnect()
            except Exception:
                pass
        self._stream_element = None
        self._stream_source = None
        self._streaming = False
        return None


class Music:
    """
    Music object.
    """

    def __init__(self):
        """
        Initialize music channel.
        """
        self._channel = ChannelStream(-1)
        self._sound = None
        self._queue = None
        self._volume = 1.0
        self._url = None
        # _pos_offset is the audioEl.currentTime anchor used by
        # get_pos() to compute playback-since-last-seek in ms.
        # _pos_relative_mode mirrors pygame's MP3-relative-vs-absolute
        # distinction: True after the first play() within a track,
        # False after load() / unload() / rewind().
        self._pos_offset = 0.0
        self._pos_relative_mode = False

    def load(self, sound_file):
        """
        Load music file.
        """
        # Release any previously loaded stream so the decoder/network
        # buffers from the old URL are freed before we attach a new one.
        if self._channel._stream_element is not None or self._sound is not None:
            self.unload()

        if isinstance(sound_file, str):
            url = sound_file.replace('\\', '/')
            self._url = url
            # Sound(url) just records the URL; streaming bypasses its
            # _buffer (kept for API consistency with Channel.play which
            # expects a Sound with ._volume).
            self._sound = Sound(url)
            self._attach_stream()
        else:
            # Non-string fallback: treat as a pre-built Sound object
            # (kept for API compat — plays via the buffer path).
            self._sound = Sound(sound_file)
            self._url = None
        # Reset seek state on every fresh load.
        self._pos_offset = 0.0
        self._pos_relative_mode = False
        return None

    def _attach_stream(self):

        # ChannelStream owns the Audio element + MediaElementAudioSourceNode
        # creation; Music just supplies the URL after the wiring is done.
        self._channel._attach_stream()
        el = self._channel._stream_element
        if el is not None and self._url is not None:
            # Set src + load after wiring (some browsers reset src on the
            # first connection to the AudioContext). load() kicks off the
            # network/decode pipeline so the first play() doesn't block.
            try:
                el.src = self._url
                el.load()
            except Exception:
                pass
        return None

    def unload(self):
        """
        Unload music file.
        """
        ch = self._channel
        # ChannelStream._detach_stream does the heavy lifting (release
        # the persistent element, disconnect the source node, clear
        # streaming flags). Music retains the surrounding bookkeeping.
        ch._detach_stream()
        ch._active = False
        ch._pause = False
        ch._sound = None
        self._sound = None
        self._url = None
        # Reset seek state so a future load starts fresh.
        self._pos_offset = 0.0
        self._pos_relative_mode = False
        return None

    def play(self, loops=0, maxtime=0, fade_ms=0):
        """
        Play music.

        Argument loops is repeat number or -1 for continuous,
        maxtime is maximum play time, and fade_ms is fade-in time.
        """
        ch = self._channel
        ch.set_volume(self._volume)
        if self._sound is not None and ch._stream_element is not None:
            # Route through Channel.play so the existing _do_play path
            # picks up streaming mode and calls _streaming_play().
            ch.play(self._sound, loops, maxtime, fade_ms)
        if self._queue:
            self._sound = self._queue
            self._queue = None
        # Once playback has started in this session, future set_pos
        # calls are MP3-relative (matches pygame semantics). The
        # _streaming_play path resets audioEl.currentTime to 0.
        self._pos_relative_mode = True
        return None

    def rewind(self):
        """
        Rewind music.
        """
        if not self._channel._sound or not self._channel.get_busy():
            return None
        # Web Audio sources are one-shot; replay from offset 0. In
        # streaming mode _replay() resets currentTime and replays.
        self._channel._replay(0)
        # Rewind → next set_pos is absolute (matches pygame
        # "rewind first for absolute MP3" docs).
        self._pos_offset = 0.0
        self._pos_relative_mode = False
        return None

    def stop(self):
        """
        Stop music.
        """
        self._channel.stop()
        return None

    def pause(self):
        """
        Pause music.
        """
        self._channel.pause()
        return None

    def unpause(self):
        """
        Unpause music.
        """
        self._channel.unpause()
        return None

    def fadeout(self, time):
        """
        Stop music after fade out time.
        """
        self._channel.fadeout(time)
        return None

    def set_volume(self, volume):
        """
        Set music volume.

        Argument volume of value 0.0 to 1.0.
        """
        if volume < 0.0:
            volume = 0.0
        elif volume > 1.0:
            volume = 1.0
        self._volume = volume
        if self._channel.get_busy():
            self._channel.set_volume(volume)
        return None

    def get_volume(self):
        """
        Get volume for current music.
        """
        return self._volume

    def get_busy(self):
        """
        Check if music playing.
        """
        return self._channel.get_busy()

    def set_pos(self, pos):
        """
        Set music position.
        """
        ch = self._channel
        el = ch._stream_element
        if el is None:
            return None
        try:
            pos_f = float(pos)
        except Exception:
            return None
        # pygame: MP3 seek is relative to current position once
        # playback is active; OGG / first-time / after rewind is
        # absolute. We track "active playback" via _pos_relative_mode
        # (set by play(), cleared by load/unload/rewind).
        if ch.get_busy() and self._pos_relative_mode:
            try:
                new_t = el.currentTime + pos_f
            except Exception:
                return None
            try:
                el.currentTime = new_t
            except Exception:
                pass
        else:
            try:
                el.currentTime = pos_f
            except Exception:
                pass
        # After every seek, reset the offset anchor so get_pos()
        # reports playback time since THIS seek (pygame docs:
        # "does not take into account any starting position offsets").
        try:
            self._pos_offset = el.currentTime
        except Exception:
            self._pos_offset = pos_f
        # A successful seek counts as an explicit absolute anchor —
        # even during a play session, the next set_pos now has the
        # chosen reference point. Keep relative mode True so subsequent
        # seeks still treat pos as offset relative to currentTime.
        self._pos_relative_mode = True
        return None

    def get_pos(self):
        """
        Get music position.
        """
        ch = self._channel
        el = ch._stream_element
        if el is None or not ch.get_busy():
            return 0
        try:
            elapsed_s = el.currentTime - self._pos_offset
        except Exception:
            return 0
        if elapsed_s < 0:
            elapsed_s = 0
        # pygame returns int milliseconds.
        return int(elapsed_s * 1000)

    def queue(self, sound_file):
        """
        Queue sound to play after current sound ends.
        """
        if not self._sound:
            return None
        if not self._channel.get_busy():
            self._queue = Sound(sound_file)
        else:
            self._sound = Sound(sound_file)
            self._channel.queue(self._sound)

    def set_endevent(self, eventType=None):
        """
        Set endevent for music channel.

        Argument eventType is event type (eg. USEREVENT+num).
        Without an argument resets endevent to NOEVENT type.
        """
        self._channel.set_endevent(eventType)
        return None

    def get_endevent(self):
        """
        Get endevent type for music channel.
        """
        return self._channel.get_endevent()

