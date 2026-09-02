#Copyright (c) 2021 - MIT License

"""
**Mixer module**

The module provides function to load sounds and mixer to play sounds.
"""

from pyjsdl.time import Time
from pyjsdl import env
from pyjsdl import constants as Const


_ctx = None
_master = None


_typeof = __pragma__('js', '{}', """
function (obj) {
    return typeof obj;
};
""")


_to_array_buffer = __pragma__('js', '{}', """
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
""")


_decode_audio = __pragma__('js', '{}', """
function (ctx, ab, onResolved, onRejected) {
    var maybe = ctx.decodeAudioData(ab);
    if (maybe && typeof maybe.then === 'function') {
        maybe.then(onResolved, onRejected);
    } else {
        onResolved(maybe);
    }
}
""")


class Mixer:
    """
    Mixer object.
    """

    def __init__(self):
        """
        Initialize mixer object.
        """
        global _ctx, _master
        __pragma__('js', '{}', """
            if (typeof window !== 'undefined') {
                if (!window._mixerAudioCtx) {
                    var Ctx = window.AudioContext || window.webkitAudioContext;
                    if (Ctx) { window._mixerAudioCtx = new Ctx(); }
                }
                _ctx = window._mixerAudioCtx;
            }
        """)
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
        return None

    def run(self):
        """
        Mixer processing.
        """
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
        if id in self._channel_active:
            return None
        ch = self._channels.get(id)
        if ch is not None and not self._is_user_controllable(ch):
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
        True if channel participates in bulk mixer operations methods, False for ChannelStream, Music has its own playback methods.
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
            self._decode_or_store(sound_file)
            self._ready = True

    def _decode_or_store(self, sound_file):
        if (hasattr(sound_file, 'numberOfChannels') and
                hasattr(sound_file, 'duration') and
                hasattr(sound_file, 'getChannelData')):
            self._buffer = sound_file
            return None
        c = Sound._ctx
        if c is None:
            self._buffer = sound_file
            return None
        ab = _to_array_buffer(sound_file)
        if ab is None:
            self._buffer = sound_file
            return None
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
        __pragma__('js', '{}', """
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
        """)

    def when_ready(self, cb):
        """
        Register a callback to run when the sound is ready to play.

        Argument cb is the callback function. If the sound is already
        ready, the callback is called immediately.
        """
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
        ch = self._mixer._retrieve_channel()
        if ch is None:
            def _noop_when_ready():
                pass
            self.when_ready(_noop_when_ready)
            return None
        self._channel = ch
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

    def get_raw(self):
        """
        Get sound data.
        """
        if self._buffer is None:
            return None
        try:
            buf = self._buffer
            ch = buf.getChannelData(0) if hasattr(buf, 'getChannelData') else None
            if ch is None:
                return None
            ch_buf = ch.buffer
            ch_off = ch.byteOffset
            ch_len = ch.byteLength
            src_bytes = ch_buf.slice(ch_off, ch_off + ch_len)
            return __new__(Uint8Array(src_bytes))
        except Exception:
            try:
                if _typeof(console) != 'undefined':
                    console.error('Sound.get_raw failed')
            except Exception:
                pass
            return None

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
        self._source_angle = 0.0
        self._source_distance = 0.0
        self._spatial = None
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
        if not self._sound or not self._sound._ready:
            self._sound = sound
            sound.when_ready(lambda: self._do_play_inner(loops, maxtime, fade_ms))
            return None
        self._do_play_inner(loops, maxtime, fade_ms)
        return None

    def _do_play_inner(self, loops, maxtime, fade_ms):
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

    def _process(self):
        if not self._active:
            return True
        return True

    def run(self):
        """
        Channel processing.
        """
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

    def stop(self):
        """
        Stop sound on channel.
        """
        if self._sound:
            self._active = False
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
        if self._endevent is not None and env.event is not None:
            env.event.post(self._endevent)
        return None

    def pause(self):
        """
        Pause sound on channel.
        """
        if self._sound:
            if not self._pause:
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
        try:
            angle_f = float(angle)
            dist_f = float(distance)
        except Exception:
            return None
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
            try:
                self._gain.disconnect()
            except Exception:
                pass
            try:
                new_panner = ctx.createPanner()
            except Exception:
                new_panner = None
            if new_panner is not None:
                try:
                    new_panner.panningModel = 'equalpower'
                    new_panner.distanceModel = 'inverse'
                    new_panner.refDistance = 1
                    new_panner.maxDistance = 255
                    new_panner.rolloffFactor = 1
                    new_panner.connect(self._panner)
                except Exception:
                    new_panner = None
            try:
                self._gain.connect(new_panner if new_panner is not None else self._panner)
            except Exception:
                try:
                    self._gain.connect(self._panner)
                except Exception:
                    pass
                new_panner = None
            panner = new_panner
            self._spatial = panner
        if panner is None:
            return None
        try:
            sin_r = 0.0
            cos_r = 1.0
            __pragma__('js', '{}', """
                var rad = angle_f * Math.PI / 180;
                sin_r = Math.sin(rad);
                cos_r = Math.cos(rad);
            """)
            x = sin_r * dist_f
            z = -cos_r * dist_f
            now = ctx.currentTime if hasattr(ctx, 'currentTime') else 0
            pos = panner.positionX if hasattr(panner, 'positionX') else None
            if pos is not None:
                try:
                    panner.positionX.setValueAtTime(x, now)
                    panner.positionY.setValueAtTime(0, now)
                    panner.positionZ.setValueAtTime(z, now)
                except Exception:
                    pass
            else:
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

        When pyjsdl.mixer is imported without the full pyjsdl.init(), there is no events.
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

    ChannelStream wraps a persistent HTMLMediaElement + MediaElementAudioSourceNode.
    """

    def __init__(self, id):
        Channel.__init__(self, id)
        self._mixer = Channel._mixer
        self._streaming = False
        self._stream_element = None
        self._stream_source = None

    def set_volume(self, volume):
        """
        Single-arg scalar volume, channel has no pan.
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

    def play(self, sound, loops=0, maxtime=0, fade_ms=0):
        """
        Same stop-and-restart guard as base Channel.play, minus pan
        save/restore.
        """
        if self._sound:
            volume = self._volume
            self.stop()
            self._volume = volume
        self._set_sound(sound)
        self._do_play(sound, loops, maxtime, fade_ms)
        return None

    def _do_play(self, sound, loops, maxtime, fade_ms):
        self._sound = sound
        self._do_play_inner(loops, maxtime, fade_ms)
        return None

    def _do_play_inner(self, loops, maxtime, fade_ms):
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
                promise.catch(__pragma__('js', '{}', """
                    function (e) {
                        if (typeof console !== 'undefined') {
                            console.error('music replay rejected', e);
                        }
                    }
                """))
        except Exception:
            pass
        return None

    def stop(self):
        """
        Stop the streaming channel.

        Routes through _streaming_stop instead of tearing down a
        AudioBufferSourceNode.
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
        if self._endevent is not None and env.event is not None:
            env.event.post(self._endevent)
        return None

    def pause(self):
        """
        Pause sound on channel.
        """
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
        """
        Unpause sound on channel.
        """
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
        """
        Stop sound after fade out time.
        """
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

    def _streaming_play(self, loops, maxtime, fade_ms):
        ctx = Channel._ctx
        el = self._stream_element
        if el is None:
            return None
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
                promise.catch(__pragma__('js', '{}', """
                    function (e) {
                        if (typeof console !== 'undefined') {
                            console.error('music play rejected', e);
                        }
                    }
                """))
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
        if self._stream_element is not None:
            return None
        if Channel._ctx is None:
            return None
        ctx = Channel._ctx
        ch_ref = self
        el = None
        src_node = None
        __pragma__('js', '{}', """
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
        """)
        self._stream_element = el
        self._stream_source = src_node
        self._streaming = True
        return None

    def _detach_stream(self):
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
        self._pos_offset = 0.0
        self._pos_relative_mode = False

    def load(self, sound_file):
        """
        Load music file.
        """
        if self._channel._stream_element is not None or self._sound is not None:
            self.unload()
        if isinstance(sound_file, str):
            url = sound_file.replace('\\', '/')
            self._url = url
            self._sound = Sound(url)
            self._attach_stream()
        else:
            self._sound = Sound(sound_file)
            self._url = None
        self._pos_offset = 0.0
        self._pos_relative_mode = False
        return None

    def _attach_stream(self):
        self._channel._attach_stream()
        el = self._channel._stream_element
        if el is not None and self._url is not None:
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
        ch._detach_stream()
        ch._active = False
        ch._pause = False
        ch._sound = None
        self._sound = None
        self._url = None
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
            ch.play(self._sound, loops, maxtime, fade_ms)
        if self._queue:
            self._sound = self._queue
            self._queue = None
        self._pos_relative_mode = True
        return None

    def rewind(self):
        """
        Rewind music.
        """
        if not self._channel._sound or not self._channel.get_busy():
            return None
        self._channel._replay(0)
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
        try:
            self._pos_offset = el.currentTime
        except Exception:
            self._pos_offset = pos_f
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

