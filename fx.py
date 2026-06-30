#!/usr/bin/env python3
"""
fx.py - Real-time audio effects for raspotify, pure Python/numpy/scipy DSP.

Daemon mode (run by systemd):  python3 /usr/local/bin/fx.py daemon
Switch preset (from anywhere): python3 /usr/local/bin/fx.py vhs
"""
import sys, os, subprocess, time
import numpy as np
from scipy.signal import lfilter, butter

FIFO_IN = "/run/spotify-fx/audio_bridge"
CONTROL_FILE = "/run/spotify-fx/preset_cmd"
ALSA_DEVICE = "plughw:3,0"
RATE = 44100
CHANNELS = 2
BLOCK_FRAMES = 2048
BYTES_PER_FRAME = 2 * CHANNELS

PRESETS = ["clean", "distortion", "bass_boost", "robot", "echo",
           "telephone", "bitcrush", "tremolo", "vhs"]


def lowpass_coeffs(cutoff, order=2):
    return butter(order, cutoff / (RATE / 2), btype="low")


def highpass_coeffs(cutoff, order=2):
    return butter(order, cutoff / (RATE / 2), btype="high")


class Effects:
    def __init__(self):
        self.preset = "clean"
        self.t = 0
        self.echo_buf = np.zeros((int(RATE * 0.35), CHANNELS), dtype=np.float32)
        self.echo_pos = 0
        self._filters = {}

    def _filt(self, x, name, b, a):
        if name not in self._filters:
            self._filters[name] = [np.zeros(max(len(a), len(b)) - 1) for _ in range(CHANNELS)]
        zis = self._filters[name]
        out = np.zeros_like(x)
        for ch in range(CHANNELS):
            out[:, ch], zis[ch] = lfilter(b, a, x[:, ch], zi=zis[ch])
        return out

    def process(self, x):
        p = self.preset
        n = len(x)

        if p == "clean":
            return x

        if p == "distortion":
            return np.tanh(x * 8.0) * 0.6

        if p == "bass_boost":
            b, a = lowpass_coeffs(150)
            boost = self._filt(x, "bass_lp", b, a)
            return np.clip(x + boost * 1.5, -1, 1)

        if p == "robot":
            tt = (np.arange(n) + self.t) / RATE
            carrier = np.sin(2 * np.pi * 90 * tt)
            return np.clip(x * carrier[:, None] * 2.5, -1, 1)

        if p == "echo":
            out = x.copy()
            buflen = len(self.echo_buf)
            for i in range(n):
                idx = self.echo_pos
                delayed = self.echo_buf[idx]
                out[i] += delayed * 0.5
                self.echo_buf[idx] = x[i] + delayed * 0.35
                self.echo_pos = (idx + 1) % buflen
            return np.clip(out, -1, 1)

        if p == "telephone":
            b1, a1 = highpass_coeffs(400)
            b2, a2 = lowpass_coeffs(3000)
            y = self._filt(x, "tel_hp", b1, a1)
            y = self._filt(y, "tel_lp", b2, a2)
            return np.tanh(y * 2.0) * 0.7

        if p == "bitcrush":
            steps = 16
            return np.round(x * steps) / steps

        if p == "tremolo":
            tt = (np.arange(n) + self.t) / RATE
            lfo = 0.5 + 0.5 * np.sin(2 * np.pi * 6 * tt)
            return x * lfo[:, None]

        if p == "vhs":
            b1, a1 = highpass_coeffs(120)
            b2, a2 = lowpass_coeffs(6500)
            y = self._filt(x, "vhs_hp", b1, a1)
            y = self._filt(y, "vhs_lp", b2, a2)
            tt = (np.arange(n) + self.t) / RATE
            wobble = 1.0 + 0.015 * np.sin(2 * np.pi * 5 * tt)
            y = y * wobble[:, None]
            y = np.tanh(y * 1.8) * 0.7
            noise = (np.random.rand(n, CHANNELS).astype(np.float32) - 0.5) * 0.004
            return np.clip(y + noise, -1, 1)

        return x

    def set_preset(self, name):
        if name in PRESETS:
            self.preset = name
            self._filters = {}
            return True
        return False


def daemon_main():
    os.makedirs(os.path.dirname(FIFO_IN), exist_ok=True)
    if not os.path.exists(CONTROL_FILE):
        with open(CONTROL_FILE, "w") as f:
            f.write("clean")

    aplay = subprocess.Popen(
        ["aplay", "-D", ALSA_DEVICE, "-f", "S16_LE", "-r", str(RATE), "-c", str(CHANNELS), "-q"],
        stdin=subprocess.PIPE,
    )

    fx = Effects()
    last_mtime = 0
    block_bytes = BLOCK_FRAMES * BYTES_PER_FRAME

    with open(FIFO_IN, "rb") as fifo:
        while True:
            raw = fifo.read(block_bytes)
            if not raw:
                time.sleep(0.05)
                continue

            try:
                mtime = os.path.getmtime(CONTROL_FILE)
                if mtime != last_mtime:
                    last_mtime = mtime
                    with open(CONTROL_FILE) as f:
                        name = f.read().strip()
                    if fx.set_preset(name):
                        print(f"[fx] switched to preset: {name}", flush=True)
            except FileNotFoundError:
                pass

            n_frames = len(raw) // BYTES_PER_FRAME
            raw = raw[: n_frames * BYTES_PER_FRAME]
            samples = np.frombuffer(raw, dtype="<i2").reshape(-1, CHANNELS).astype(np.float32) / 32768.0

            out = fx.process(samples)
            fx.t += n_frames

            out_i16 = np.clip(out * 32767, -32768, 32767).astype("<i2")
            try:
                aplay.stdin.write(out_i16.tobytes())
            except BrokenPipeError:
                break


def client_main(preset_name):
    if preset_name not in PRESETS:
        print(f"Unknown preset '{preset_name}'. Options: {', '.join(PRESETS)}")
        sys.exit(1)
    os.makedirs(os.path.dirname(CONTROL_FILE), exist_ok=True)
    with open(CONTROL_FILE, "w") as f:
        f.write(preset_name)
    print(f"Switched to: {preset_name}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: fx.py [daemon|" + "|".join(PRESETS) + "]")
        sys.exit(1)
    arg = sys.argv[1]
    if arg == "daemon":
        daemon_main()
    else:
        client_main(arg)