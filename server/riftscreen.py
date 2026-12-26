#!/usr/bin/env python3
# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""RiftScreen server: streams a (virtual) monitor of this Windows PC to a browser
on another device in the local network and injects that device's touch, mouse
and keyboard input back.

    python riftscreen.py               # stream the virtual monitor (auto)
    python riftscreen.py --list        # show monitors
    python riftscreen.py --demo        # test pattern, works without a driver / on any OS
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import os
import re
import secrets
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aiohttp import WSMsgType, web

import win32
import rates
import video
from capture import CaptureWorker, DemoProvider, WindowsProvider, resolve_target
from encoder import TileEncoder, motion_fraction, pack_frame

VERSION = '1.3.4'
REFINE_DELAY = 0.4      # seconds of quiet before blurry regions are re-sent sharp
VIDEO_IDLE = 0.5        # seconds of a still screen before leaving H.264 mode
MAX_INFLIGHT = 2        # JPEG updates sent but not yet drawn by the client
MAX_INFLIGHT_VIDEO = 4  # H.264 frames sent but not yet taken by the decoder
log = logging.getLogger('riftscreen')
LANGS = ('en', 'ru', 'zh', 'de', 'fr', 'it', 'ja', 'hi', 'es')


def event(key, text, level=logging.INFO, **params):
    """Log a message the window can show translated: key + params; text is the English form."""
    log.log(level, text, extra={'ev': key, 'p': params})


def resource_dir() -> Path:
    base = getattr(sys, '_MEIPASS', None)        # PyInstaller one-file bundle
    return Path(base) if base else Path(__file__).resolve().parent


WEB_DIR = resource_dir() / 'web'


# --------------------------------------------------------------------------
class CaptureHub:
    """One capture thread per streamed monitor, shared by all its viewers."""

    def __init__(self, provider, fps, loop):
        self.provider = provider
        self.fps = fps
        self.loop = loop
        self.workers = {}
        self.subs = {}
        self.started = []           # every worker ever started, to join on shutdown

    def _notify_threadsafe(self, key):
        with contextlib.suppress(RuntimeError):      # loop already closed
            self.loop.call_soon_threadsafe(self._notify, key)

    def _notify(self, key):
        for session in self.subs.get(key, ()):
            session.wake.set()

    def subscribe(self, key, session):
        self.subs.setdefault(key, set()).add(session)
        if key not in self.workers:
            worker = CaptureWorker(key, self.provider, self.fps, self._notify_threadsafe)
            self.workers[key] = worker
            self.started = [w for w in self.started if w.is_alive()] + [worker]
            worker.start()
        session.wake.set()

    def unsubscribe(self, key, session):
        subs = self.subs.get(key)
        if subs is not None:
            subs.discard(session)
        if not subs:
            self.subs.pop(key, None)
            worker = self.workers.pop(key, None)
            if worker:
                worker.stop()

    def state(self, key):
        worker = self.workers.get(key)
        return worker.state if worker else None

    def stop_all(self, timeout=3.0):
        """Stop capture threads and wait until they have released the screen DC."""
        for worker in self.started:
            worker.stop()
        deadline = time.monotonic() + timeout
        for worker in self.started:
            worker.join(max(0.0, deadline - time.monotonic()))
        self.workers.clear()
        self.subs.clear()


# --------------------------------------------------------------------------
class Session:
    def __init__(self, server, ws, hello, peer):
        self.server = server
        self.ws = ws
        self.peer = peer
        a = server.args
        self.encoder = TileEncoder(a.tile, a.quality, a.motion_quality)
        self.wake = asyncio.Event()
        self.key = server.normalize_key(hello.get('monitor'))
        self.sub_key = None
        self.geom = None
        self.msg_seq = 0
        self.inflight = 0
        self.force_full = False
        self.auto_fit_done = False
        self.client_res = None
        self.hz = None              # refresh rate of the device's screen, measured in its browser
        self.cstats = None          # diagnostic build: the device's own statistics of the last second
        self.update_screen(hello)
        self.ua = str(hello.get('ua') or '')[:200]
        self.touch = bool(hello.get('touch'))
        # 1.3.3: can this page decode H.264? Over plain http the browser does not allow it.
        self.secure = hello.get('secure') is not False
        self.h264 = bool(hello.get('h264'))
        self.pressed_buttons = set()
        self.pressed_keys = set()
        # smooth video (H.264)
        self.mode = 'tiles'
        self.video = None
        self.video_on = bool(hello.get('video'))
        self.video_failed = False
        self.force_key = False
        self.motion = video.MotionDetector(always=(a.video == 'always'))
        self.seg = None   # statistics of the current video segment (for the log)
        self.counters = {'frames': 0, 'bytes': 0, 'enc': 0.0, 'enc_n': 0, 't': time.monotonic()}

    # ---- helpers ----------------------------------------------------------
    def update_screen(self, data):
        try:
            sw, sh = float(data['sw']), float(data['sh'])
            dpr = float(data.get('dpr') or 1)
            if sw > 0 and sh > 0 and 0 < dpr < 8:
                self.client_res = (int(round(sw * dpr)), int(round(sh * dpr)))
        except (KeyError, TypeError, ValueError):
            pass

    def target_fps(self):
        a = self.server.args
        return rates.session_target(self.hz, a.fps_auto, a.fps)

    def video_wanted(self):
        return bool(self.video_on and not self.video_failed and self.server.video_codec
                    and self.server.args.video != 'off')

    async def send_json(self, obj):
        await self.ws.send_str(json.dumps(obj, ensure_ascii=False))

    async def notice(self, code, text, level='info', **params):
        """A toast on the client: code + params are translated there, text is the English form."""
        with contextlib.suppress(ConnectionError, RuntimeError):
            await self.send_json({'t': 'notice', 'code': code, 'p': params, 'text': text, 'level': level})

    async def _send_binary(self, data):
        self.inflight += 1
        self.counters['frames'] += 1
        self.counters['bytes'] += len(data)
        await self.ws.send_bytes(data)

    async def send_tiles(self, tiles, geom):
        self.msg_seq += 1
        await self._send_binary(pack_frame(self.msg_seq, geom.width, geom.height, tiles))

    def to_desktop(self, x, y):
        g = self.geom
        if g is None:
            return None
        x = min(max(float(x), 0.0), 1.0)
        y = min(max(float(y), 0.0), 1.0)
        return g.left + round(x * (g.width - 1)), g.top + round(y * (g.height - 1))

    # ---- main loops -------------------------------------------------------
    async def run(self):
        srv = self.server
        await self.send_json({
            't': 'welcome', 'version': VERSION, 'host': socket.gethostname(),
            'mode': srv.provider.kind, 'monitors': srv.monitors_json(), 'lang': srv.lang,
            'monitor': self.key, 'input': srv.allow_input, 'clientRes': self.client_res,
            'video': ({'codec': srv.video_codec, 'desc': srv.video_desc,
                       'httpsPort': srv.https_port} if srv.video_codec else None),
            'diag': srv.diag is not None,
        })
        tasks = [asyncio.create_task(self.sender()), asyncio.create_task(self.stats_loop())]
        try:
            async for msg in self.ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        self.handle(json.loads(msg.data))
                    except Exception as exc:       # bad message must not kill the session
                        log.debug('bad message from %s: %s', self.peer, exc)
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
            self.release_input()
            if self.sub_key:
                srv.hub.unsubscribe(self.sub_key, self)
            await self.close_video()

    async def close_video(self):
        enc, self.video = self.video, None
        if enc is not None:
            with contextlib.suppress(Exception):
                await asyncio.get_running_loop().run_in_executor(self.server.pool, enc.close)

    async def stats_loop(self):
        while True:
            await asyncio.sleep(1.0)
            with contextlib.suppress(Exception):
                self.server.apply_rates()    # cheap; also retries the refresh after a driver update
            c = self.counters
            now = time.monotonic()
            span = max(0.001, now - c['t'])
            worker = self.server.hub.workers.get(self.sub_key)
            with contextlib.suppress(ConnectionError, RuntimeError):
                await self.send_json(stats := {
                    't': 'stats', 'mode': self.mode,
                    'codec': self.server.video_codec if self.mode == 'video' else 'jpeg',
                    'grabFps': round(worker.grab_fps, 1) if worker else 0,
                    'changeFps': round(worker.change_fps, 1) if worker else 0,
                    'grabMs': round(worker.grab_ms, 1) if worker else 0,
                    'grabApi': worker.api if worker else '',
                    'deviceHz': self.hz or 0,
                    'targetFps': worker.fps if worker else 0,
                    'displayHz': self.server.display_hz(self.geom),
                    'sentFps': round(c['frames'] / span, 1),
                    'mbps': round(c['bytes'] * 8 / span / 1e6, 2),
                    'encMs': round(1000 * c['enc'] / c['enc_n'], 1) if c['enc_n'] else 0,
                    'encPending': self.video.pending if (self.video and self.mode == 'video') else 0,
                })
                diag = self.server.diag
                if diag is not None:
                    with contextlib.suppress(Exception):
                        diag.client(self.peer, self.ua)
                        diag.record(self.peer, stats, self.cstats)
                    self.cstats = None
            self.counters = {'frames': 0, 'bytes': 0, 'enc': 0.0, 'enc_n': 0, 't': now}

    async def sender(self):
        try:
            await self._sender()
        except (ConnectionError, RuntimeError) as exc:
            log.debug('sender stopped: %s', exc)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception('sender failed')
        finally:
            if not self.ws.closed:
                with contextlib.suppress(Exception):
                    await self.ws.close()

    async def _encode_tiles(self, frame, refine=False):
        loop = asyncio.get_running_loop()
        t0 = time.perf_counter()
        fn = self.encoder.refine if refine else self.encoder.encode
        tiles = await loop.run_in_executor(self.server.pool, fn, *(() if refine else (frame,)))
        self.counters['enc'] += time.perf_counter() - t0
        self.counters['enc_n'] += 1
        return tiles

    async def _send_video_frame(self, st):
        """Encode and send one H.264 frame. False if the encoder is unusable."""
        srv, g = self.server, st.geom
        worker = srv.hub.workers.get(self.sub_key)
        fps = worker.fps if worker else srv.args.fps
        if self.video is None or (self.video.width, self.video.height, self.video.fps) != (g.width & ~1, g.height & ~1, fps):
            if self.video is not None:
                await self.close_video()
            self.video = video.H264Encoder(
                srv.video_codec, g.width, g.height, fps,
                video.auto_bitrate(g.width, g.height, srv.args.bitrate, fps))
            self.force_key = True
        force, self.force_key = self.force_key, False
        loop = asyncio.get_running_loop()
        t0 = time.perf_counter()
        try:
            data, key = await loop.run_in_executor(srv.pool, self.video.encode, st.frame, force)
            if self.seg is None:
                self.seg = {'t': time.monotonic(), 'frames': 0, 'sent': 0, 'keys': 0,
                            'bytes': 0, 'enc': 0.0}
            self.seg['frames'] += 1
            self.seg['enc'] += time.perf_counter() - t0
            if data:
                self.seg['sent'] += 1
                self.seg['bytes'] += len(data)
                self.seg['keys'] += int(key)
        except Exception:
            log.exception('H.264 encoding failed, falling back to JPEG')
            self.video_failed = True
            self.video = None
            await self.notice('enc_failed', 'The video encoder failed, switching to JPEG images', 'warn')
            return False
        self.counters['enc'] += time.perf_counter() - t0
        self.counters['enc_n'] += 1
        if data:
            self.msg_seq += 1
            await self._send_binary(video.VIDEO_HEADER.pack(
                video.MSG_VIDEO, self.msg_seq & 0xFFFFFFFF, g.width, g.height, 1 if key else 0) + data)
        return True

    async def _leave_video(self, st):
        """Back to JPEG tiles: send one sharp full frame over the last video frame."""
        self.mode = 'tiles'
        seg, self.seg = self.seg, None
        if seg:
            secs, mb = round(time.monotonic() - seg['t'], 1), round(seg['bytes'] / 1e6, 1)
            event('video_end', f'Video {self.peer}: {secs} s, {seg["frames"]} frames, {mb} MB '
                  '— back to images, the screen is still', ip=self.peer, sec=secs,
                  frames=seg['frames'], mb=mb)
            log.debug('video %s: sent %d (keys %d), encoding %.1f ms, encoder holds %d',
                      self.peer, seg['sent'], seg['keys'], 1000 * seg['enc'] / max(1, seg['frames']),
                      self.video.pending if self.video else 0)
        if self.video:
            await asyncio.get_running_loop().run_in_executor(self.server.pool, self.video.end_segment)
        self.motion.reset()
        self.encoder.reset()
        if st is not None and st.frame is not None:
            tiles = await self._encode_tiles(st.frame)
            if tiles:
                await self.send_tiles(tiles, st.geom)

    async def _sender(self):
        srv = self.server
        hub = srv.hub
        last_seq = None
        last_change = time.monotonic()
        status = None
        prev_frame = None
        while True:
            if self.key != self.sub_key:
                if self.sub_key:
                    hub.unsubscribe(self.sub_key, self)
                self.sub_key = self.key
                hub.subscribe(self.key, self)
                srv.apply_rates()
                self.geom, last_seq, status, prev_frame = None, None, None, None
                if self.mode == 'video':
                    await self._leave_video(None)

            now = time.monotonic()
            if self.mode == 'video':
                timeout = max(0.02, VIDEO_IDLE - (now - last_change))
            elif self.encoder.needs_refine():
                timeout = max(0.02, REFINE_DELAY - (now - last_change))
            else:
                timeout = None
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.wake.wait(), timeout)
            self.wake.clear()
            if self.key != self.sub_key:
                continue

            st = hub.state(self.sub_key)
            if st is None or st.seq == 0:
                continue                       # capture thread has not produced anything yet
            if st.frame is None:
                if self.mode == 'video':
                    await self._leave_video(None)
                if status != 'waiting':
                    status, self.geom = 'waiting', None
                    await self.send_json({'t': 'status', 'state': 'waiting',
                                          'monitor': self.sub_key,
                                          'monitors': srv.monitors_json()})
                continue

            if st.geom != self.geom:
                if self.mode == 'video':
                    await self._leave_video(None)
                self.geom = st.geom
                if st.geom.virtual and not st.geom.fallback:
                    srv.streamed_virtual.add(st.geom.device)
                self.encoder.reset()
                self.motion.reset()
                last_seq, status, prev_frame = None, 'live', None
                srv.forget_display(st.geom.device)     # new resolution: choose the refresh again
                srv.apply_rates()
                await self.send_json({'t': 'config', **st.geom.to_json(),
                                      'monitor': self.sub_key,
                                      'monitors': srv.monitors_json()})
                if (srv.args.match_client and not self.auto_fit_done
                        and st.geom.virtual and not st.geom.fallback):
                    self.auto_fit_done = True
                    asyncio.create_task(self.fit(auto=True))

            if self.force_full:
                self.force_full = False
                if self.mode == 'video':
                    self.force_key = True
                else:
                    self.encoder.reset()
                last_seq = None

            limit = MAX_INFLIGHT_VIDEO if self.mode == 'video' else MAX_INFLIGHT
            if self.inflight >= limit:
                continue                       # woken again by the next ack

            now = time.monotonic()
            if self.mode == 'video' and not self.video_wanted():
                await self._leave_video(st)
                last_seq, prev_frame = st.seq, st.frame
                continue

            if st.seq != last_seq:
                last_seq = st.seq
                frac = motion_fraction(prev_frame, st.frame, srv.args.tile)
                prev_frame = st.frame
                last_change = now
                if self.video_wanted():
                    go_video = self.motion.update(now, frac, self.mode == 'video')
                    if go_video and self.mode == 'tiles':
                        self.mode = 'video'
                        self.force_key = True
                        event('video_start', f'Video {self.peer}: started ({srv.video_codec})',
                              ip=self.peer, codec=srv.video_codec)
                    elif not go_video and self.mode == 'video':
                        log.debug('%s: back to tiles (small changes)', self.peer)
                        await self._leave_video(st)
                        continue
                if self.mode == 'video':
                    if not await self._send_video_frame(st):
                        await self._leave_video(st)
                else:
                    tiles = await self._encode_tiles(st.frame)
                    if tiles:
                        await self.send_tiles(tiles, st.geom)
            elif self.mode == 'video' and now - last_change >= VIDEO_IDLE:
                log.debug('%s: back to tiles (still screen)', self.peer)
                await self._leave_video(st)
            elif (self.mode == 'tiles' and self.encoder.needs_refine() and self.inflight == 0
                  and now - last_change >= REFINE_DELAY):
                tiles = await self._encode_tiles(None, refine=True)
                if tiles:
                    await self.send_tiles(tiles, st.geom)

    # ---- client messages --------------------------------------------------
    def handle(self, data):
        t = data.get('t')
        if t == 'ack':
            self.inflight = max(0, self.msg_seq - int(data.get('seq', 0)))
            self.wake.set()
        elif t in ('m', 'b', 'w', 'k'):
            if self.server.allow_input:
                self.handle_input(t, data)
        elif t == 'key':
            self.force_key = True
            self.wake.set()
        elif t == 'video':
            self.video_on = bool(data.get('on'))
            self.wake.set()
        elif t == 'select':
            self.key = self.server.normalize_key(data.get('monitor'))
            self.wake.set()
        elif t == 'refresh':
            self.force_full = True
            self.wake.set()
        elif t == 'screen':
            self.update_screen(data)
        elif t == 'fit':
            self.update_screen(data)
            asyncio.create_task(self.fit())
        elif t == 'lang':
            self.server.set_lang(data.get('lang'), source=self.peer)
        elif t == 'cstats':
            if self.server.diag is not None:
                self.cstats = {k: data.get(k) for k in ('fps', 'mbps', 'decode', 'vin', 'vshown',
                                                         'skipped', 'errors', 'queue', 'sw', 'vdec')}
                self.cstats['h264'] = 'yes' if self.h264 else ('no (http)' if not self.secure else 'no (browser)')
        elif t == 'hz':
            hz = rates.round_hz(data.get('hz'))
            if hz and hz != self.hz:
                self.hz = hz
                fps = self.target_fps()
                event('client_hz', f'{self.peer}: device screen {hz} Hz, sending up to {fps} fps',
                      ip=self.peer, hz=hz, fps=fps)
                self.server.apply_rates()

    def handle_input(self, t, data):
        inj = self.server.provider.injector
        if t == 'm':
            pos = self.to_desktop(data['x'], data['y'])
            if pos:
                inj.move(*pos)
        elif t == 'b':
            button, down = int(data.get('b', 0)), bool(data.get('d'))
            if 'x' in data and 'y' in data:
                pos = self.to_desktop(data['x'], data['y'])
                if pos:
                    inj.move(*pos)
            if down:
                self.pressed_buttons.add(button)
            elif button not in self.pressed_buttons:
                return
            else:
                self.pressed_buttons.discard(button)
            inj.button(button, down)
        elif t == 'w':
            dy = max(-2400, min(2400, int(data.get('dy', 0))))
            dx = max(-2400, min(2400, int(data.get('dx', 0))))
            inj.wheel(dy, dx)
        elif t == 'k':
            code, down = str(data.get('c', ''))[:32], bool(data.get('d'))
            if not down and code not in self.pressed_keys:
                return
            if inj.key(code, down):
                (self.pressed_keys.add if down else self.pressed_keys.discard)(code)

    def release_input(self):
        """Never leave a button or key stuck down when a client disconnects."""
        inj = self.server.provider.injector
        for button in list(self.pressed_buttons):
            with contextlib.suppress(Exception):
                inj.button(button, False)
        for code in list(self.pressed_keys):
            with contextlib.suppress(Exception):
                inj.key(code, False)
        self.pressed_buttons.clear()
        self.pressed_keys.clear()

    async def fit(self, auto=False):
        g = self.geom
        if not self.client_res:
            return await self.notice('fit_nores', "Could not detect this device's screen resolution", 'warn')
        if g is None:
            return await self.notice('fit_nomon', 'No active display right now', 'warn')
        if g.fallback or not g.virtual:
            if not auto:
                await self.notice('fit_notvirtual', 'Only the virtual display can change resolution', 'warn')
            return
        width, height = self.client_res
        provider = self.server.provider
        ok, msg = await asyncio.get_running_loop().run_in_executor(
            None, provider.set_resolution, g.device, width, height)
        if ok:
            event('fit_ok', f'{self.peer}: resolution set to {width}×{height}', ip=self.peer, w=width, h=height)
            await self.notice('fit_ok', f'Resolution set to {width}×{height}', w=width, h=height)
        else:
            event('fit_fail', f'{self.peer}: resolution {width}×{height} not applied ({msg})',
                  logging.WARNING, ip=self.peer, w=width, h=height, detail=msg)
            await self.notice('fit_fail', f'Resolution {width}×{height} was not applied: {msg}. '
                              f'Add the mode on the PC: driver\\vdd_config.bat -AddResolution {width}x{height}',
                              'warn', w=width, h=height, detail=msg)


# --------------------------------------------------------------------------
class RiftScreenServer:
    def __init__(self, args, provider, default_key):
        self.args = args
        self.provider = provider
        self.default_key = default_key
        self.pin = None if args.no_pin else (args.pin or f'{secrets.randbelow(10 ** 6):06d}')
        self.allow_input = not args.view_only
        self.pool = ThreadPoolExecutor(max_workers=max(2, min(4, os.cpu_count() or 2)),
                                       thread_name_prefix='jpeg')
        self.hub = None
        self.sessions = set()
        self.failures = {}            # peer -> (wrong PIN count, blocked until)
        self.stopped = threading.Event()  # set when shutdown has fully finished
        self.running = False
        self.video_codec = None       # e.g. 'h264_amf'; None = JPEG only
        self.streamed_virtual = set()   # virtual monitors shown this run (turned off on exit)
        self.video_desc = ''
        self.https_port = None
        self.lang = 'en'
        self.on_lang = None           # callback(lang) from the window: save the setting
        self.display = {}             # virtual display -> refresh-rate state (apply_rates)
        self.diag = None              # diagnostic build: diag.Recorder writing the statistics

    def set_lang(self, lang, source=None):
        """Change the interface language everywhere (loop thread). True if it changed."""
        if lang not in LANGS or lang == self.lang:
            return False
        self.lang = lang
        log.debug('language: %s (from %s)', lang, source or 'PC')
        for session in list(self.sessions):
            asyncio.ensure_future(session.send_json({'t': 'lang', 'lang': lang}))
        if self.on_lang is not None and source is not None:
            with contextlib.suppress(Exception):
                self.on_lang(lang)
        return True

    # ---- refresh-rate matching (1.3) ----------------------------------------
    def apply_rates(self):
        """Loop thread. Capture rate of each monitor = its fastest viewer (rates.py); the
        virtual display gets a refresh rate that can deliver it."""
        hub, a = self.hub, self.args
        if hub is None:
            return
        groups = {}
        for session in self.sessions:
            if session.sub_key is not None:
                groups.setdefault(session.sub_key, []).append(session)
        for key, worker in list(hub.workers.items()):
            viewers = groups.get(key, [])
            fps = rates.worker_fps([v.target_fps() for v in viewers], a.fps_auto, a.fps)
            if fps != worker.fps:
                log.debug('capture %s: %d fps', key, fps)
                worker.set_fps(fps)
            geom = worker.state.geom
            if geom is not None and geom.virtual and not geom.fallback:
                measured = [v.target_fps() for v in viewers if v.hz] if a.fps_auto else []
                self._want_display(geom.device, fps, measured)

    def forget_display(self, device):
        info = self.display.get(device)
        if info is not None:
            info['want'] = None

    def display_hz(self, geom):
        if geom is None or not geom.virtual or geom.fallback:
            return 0
        return self.display.get(geom.device, {}).get('hz', 0)

    def rate_info(self):
        """For the window (any thread): capture rate, virtual display refresh, driver hint."""
        hub = self.hub
        fps = max([w.fps for w in list(hub.workers.values())] or [0]) if hub else 0
        infos = list(self.display.values())
        hz = max([i['hz'] for i in infos] or [0])
        attn = next((i['attn'] for i in infos if i.get('attn')), None)
        return {'auto': bool(self.args.fps_auto), 'manual': self.args.fps, 'fps': fps,
                'displayHz': hz, 'attn': attn}

    def _want_display(self, device, fps, measured):
        info = self.display.setdefault(device, {'want': None, 'hz': 0, 'avail': [], 'attn': None,
                                                'busy': False, 'at': 0.0})
        info['measured'] = measured
        now = time.monotonic()
        # retry now and then when the driver could not give enough: it may have been updated
        short = info['hz'] < max(rates.DISPLAY_MIN, fps) - 1 and now - info['at'] > 5
        if info['busy'] or (info['want'] == fps and not short):
            self._update_attention(info)
            return
        info['want'], info['busy'], info['at'] = fps, True, now
        fut = asyncio.get_running_loop().run_in_executor(None, self._set_display, device, fps)

        def done(f):
            info['busy'] = False
            try:
                info['avail'], info['hz'] = f.result()
            except Exception:
                log.exception('refresh rate of %s', device)
            self._update_attention(info)
        fut.add_done_callback(done)

    def _update_attention(self, info):
        attn = rates.driver_attention(info.get('measured') or [], info['avail'])
        if attn and attn != info['attn']:
            event('drv_need_hz', f'The device screen is {attn["hz"]} Hz, but the driver offers only '
                  f'{attn["have"]} Hz. Press "Driver…" to add 90-144 Hz (once, needs administrator rights)',
                  logging.WARNING, hz=attn['hz'], have=attn['have'])
        info['attn'] = attn

    def _set_display(self, device, fps):
        """Worker thread: switch the virtual display to a refresh rate for `fps`."""
        provider = self.provider
        if not hasattr(provider, 'list_rates'):
            return [], 0
        avail = sorted(provider.list_rates(device))
        cur = provider.current_rate(device)
        target = rates.display_rate(fps, avail, cur)
        if not target or target == cur:
            return avail, cur
        ok, msg = provider.set_rate(device, target)
        if ok:
            event('display_hz', f'Virtual display: {target} Hz (was {cur} Hz)', hz=target, was=cur)
            return avail, target
        event('display_hz_fail', f'Virtual display: {target} Hz not applied ({msg})', logging.WARNING,
              hz=target, detail=msg)
        return avail, cur

    def monitors_json(self):
        try:
            return [m.to_json() for m in self.provider.list_monitors()]
        except Exception:
            log.exception('monitor list failed')
            return []

    def normalize_key(self, value):
        if value == 'auto':
            return 'auto'
        if isinstance(value, str) and value:
            if any(m.device == value for m in self.provider.list_monitors()):
                return value
        return self.default_key

    # ---- HTTP -------------------------------------------------------------
    async def index(self, request):
        # /static/… links get ?v=<version>: after an update the browser fetches the new scripts and
        # translations instead of keeping yesterday's for a day (1.3.4)
        page = getattr(self, '_index_html', None)
        if page is None:
            text = (WEB_DIR / 'index.html').read_text('utf-8')
            page = self._index_html = re.sub(r'((?:href|src)="/static/[^"?]+)"', rf'\1?v={VERSION}"', text)
        return web.Response(text=page, content_type='text/html', headers={'Cache-Control': 'no-store'})

    async def static(self, request):
        name = request.match_info['name']
        path = (WEB_DIR / 'static' / name).resolve()
        if WEB_DIR.resolve() not in path.parents or not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={'Cache-Control': 'max-age=86400'})

    async def lang_info(self, request):
        return web.json_response({'lang': self.lang, 'host': socket.gethostname()},
                                 headers={'Cache-Control': 'no-store'})

    async def manifest(self, request):
        return web.json_response({
            'name': 'RiftScreen', 'short_name': 'RiftScreen', 'start_url': '/',
            'display': 'fullscreen', 'orientation': 'any',
            'background_color': '#1e0b03', 'theme_color': '#1e0b03',
        }, content_type='application/manifest+json')

    async def websocket(self, request):
        ws = web.WebSocketResponse(heartbeat=15, compress=False, max_msg_size=1 << 20)
        await ws.prepare(request)
        peer = request.remote or '?'
        try:
            msg = await ws.receive(timeout=15)
            hello = json.loads(msg.data) if msg.type == WSMsgType.TEXT else {}
        except (asyncio.TimeoutError, ValueError):
            hello = {}
        if hello.get('t') != 'hello':
            await ws.close()
            return ws

        if self.pin:
            count, until = self.failures.get(peer, (0, 0.0))
            now = time.monotonic()
            if until > now:
                await ws.send_json({'t': 'error', 'code': 'blocked', 'lang': self.lang,
                                    'text': 'Too many wrong PINs. Wait 5 minutes.'})
                await ws.close()
                return ws
            given = str(hello.get('pin') or '')
            if not secrets.compare_digest(given.encode(), self.pin.encode()):
                if given:
                    count += 1
                    self.failures[peer] = (0, now + 300) if count >= 10 else (count, 0.0)
                    await asyncio.sleep(1.0)
                await ws.send_json({'t': 'error', 'code': 'pin' if given else 'needpin',
                                    'lang': self.lang,
                                    'text': 'Wrong PIN' if given else 'PIN required'})
                await ws.close()
                return ws
            self.failures.pop(peer, None)

        session = Session(self, ws, hello, peer)
        self.sessions.add(session)
        res = '×'.join(map(str, session.client_res)) if session.client_res else '?'
        event('client_on', f'{peer} connected, {res} screen', ip=peer, res=res)
        try:
            await session.run()
        finally:
            self.sessions.discard(session)
            event('client_off', f'{peer} disconnected', ip=peer)
            with contextlib.suppress(Exception):
                self.apply_rates()
        return ws

    async def on_startup(self, app):
        self.hub = CaptureHub(self.provider, self.args.fps, asyncio.get_running_loop())
        if getattr(self.args, 'diag', None):
            try:
                import diag
                self.diag = diag.Recorder(self.args.diag, self.provider, VERSION + '-diag',
                                          'demo' if self.args.demo else 'screen')
            except Exception:
                log.exception('diagnostics')

    async def on_shutdown(self, app):
        print('\nStopping: disconnecting clients and closing the video encoder (a couple of seconds)…', flush=True)
        for session in list(self.sessions):
            with contextlib.suppress(Exception):
                await session.ws.close(code=1001, message=b'server shutdown')
        for _ in range(50):                      # wait until sessions have freed their encoders
            if not self.sessions:
                break
            await asyncio.sleep(0.1)

    async def on_cleanup(self, app):
        if self.hub:
            await asyncio.get_running_loop().run_in_executor(None, self.hub.stop_all)
        if self.diag is not None:
            self.diag.close()
            self.diag = None

    def request_stop(self):
        """Thread-safe: ask serve() to shut down."""
        self._stop_requested = True
        loop, event = getattr(self, 'loop', None), getattr(self, 'stop_event', None)
        if loop is not None and event is not None:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(event.set)

    async def serve(self, ssl_ctx, console=True):
        self.loop = asyncio.get_running_loop()
        runner = web.AppRunner(self.make_app(), access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, self.args.host, self.args.port).start()
            if ssl_ctx is not None:
                try:
                    await web.TCPSite(runner, self.args.host, self.args.https_port,
                                      ssl_context=ssl_ctx).start()
                except OSError as exc:
                    event('https_fail', f'HTTPS port {self.args.https_port} is unavailable: {exc}',
                          logging.WARNING, port=self.args.https_port, detail=str(exc))
                    self.https_port = None
            self.stop_event = asyncio.Event()
            if getattr(self, '_stop_requested', False):
                self.stop_event.set()
            if console:
                install_console_close_handler(self.loop, self.stop_event, self.stopped)
            self.running = True
            await self.stop_event.wait()
        finally:
            await runner.cleanup()

    def make_app(self):
        app = web.Application()
        app.router.add_get('/', self.index)
        app.router.add_get('/manifest.webmanifest', self.manifest)
        app.router.add_get('/api/lang', self.lang_info)
        app.router.add_get('/static/{name:[A-Za-z0-9_.-]+}', self.static)
        app.router.add_get('/ws', self.websocket)
        app.on_startup.append(self.on_startup)
        app.on_shutdown.append(self.on_shutdown)
        app.on_cleanup.append(self.on_cleanup)
        return app


# --------------------------------------------------------------------------
_console_handler = None


def install_console_close_handler(loop, stop_event, stopped):
    """Closing the console window normally kills the process at once. Catch it
    and shut down the same way as on Ctrl+C (Windows allows about 5 seconds)."""
    global _console_handler
    if not win32.IS_WINDOWS or _console_handler is not None:
        return
    import ctypes
    handler_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint32)

    def handler(ctrl_type):
        if ctrl_type in (2, 5, 6):      # CTRL_CLOSE_EVENT, CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(stop_event.set)
            stopped.wait(4.5)
            return 1
        return 0                        # Ctrl+C / Ctrl+Break: Python's KeyboardInterrupt

    _console_handler = handler_type(handler)
    ctypes.windll.kernel32.SetConsoleCtrlHandler(_console_handler, True)


def local_ipv4_addresses():
    ips = []
    with contextlib.suppress(OSError):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('10.254.254.254', 1))          # no packet is sent; picks the LAN route
        ips.append(s.getsockname()[0])
        s.close()
    with contextlib.suppress(OSError):
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.append(info[4][0])
    seen = []
    for ip in ips:
        if ip not in seen and not ip.startswith(('127.', '169.254.')):
            seen.append(ip)
    seen.sort(key=lambda ip: (not ip.startswith('192.168.'), not ip.startswith('10.')))
    return seen or ['127.0.0.1']


def parse_size(text):
    try:
        w, h = text.lower().replace('×', 'x').split('x')
        return int(w), int(h)
    except ValueError:
        raise argparse.ArgumentTypeError('format: 1280x720')


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog='riftscreen',
        description='RiftScreen — a second screen over the local network (Windows server).')
    p.add_argument('--port', type=int, default=8765, help='TCP port (default 8765)')
    p.add_argument('--host', default='0.0.0.0', help='address to listen on')
    p.add_argument('--monitor', default='auto',
                   help='auto (virtual display), a number from --list or \\\\.\\DISPLAYn')
    p.add_argument('--fps', default='auto',
                   help='capture rate: auto (as fast as the device screen, up to 144) or 1-144')
    p.add_argument('--video', choices=('auto', 'always', 'off'), default='auto',
                   help='H.264 for motion: auto (video/scrolling), always, off')
    p.add_argument('--encoder', default='auto',
                   help='H.264 encoder: auto, h264_amf, h264_nvenc, h264_qsv, h264_mf, libx264')
    p.add_argument('--bitrate', type=float, default=0,
                   help='video bitrate, Mbit/s (0 = auto: 16 for 1080p)')
    p.add_argument('--https-port', type=int, default=8766,
                   help='HTTPS port for smooth video in the browser (0 = off)')
    p.add_argument('--quality', type=int, default=85, help='JPEG quality for text, 1-95')
    p.add_argument('--motion-quality', type=int, default=60,
                   help='JPEG quality while things move, 1-95')
    p.add_argument('--tile', type=int, default=128, help='tile size for change detection')
    p.add_argument('--pin', help='your own PIN (random otherwise)')
    p.add_argument('--no-pin', action='store_true', help='connect without a PIN')
    p.add_argument('--view-only', action='store_true', help='no control from the client')
    p.add_argument('--match-client', action='store_true',
                   help="set the virtual display's resolution to the client screen at once")
    p.add_argument('--no-cursor', action='store_true', help='do not draw the cursor')
    p.add_argument('--capture', choices=('auto', 'gdi'), default='auto',
                   help='auto: DXGI Desktop Duplication, GDI when it is not available (default); gdi: always GDI')
    p.add_argument('--no-captureblt', action='store_true',
                   help='capture without CAPTUREBLT (if the cursor flickers on the PC)')
    p.add_argument('--keep-display', action='store_true',
                   help='do not turn the virtual display on at start and off at stop')
    p.add_argument('--lang', choices=LANGS, default='en', help='interface language of the client page')
    p.add_argument('--list', action='store_true', help='list displays and exit')
    p.add_argument('--demo', action='store_true', help='test pattern instead of the screen')
    p.add_argument('--demo-size', type=parse_size, default=(1280, 720), help='demo screen size')
    p.add_argument('--no-qr', action='store_true', help='do not print a QR code')
    p.add_argument('--diag', metavar='DIR', help='diagnostics: write the statistics of every second to DIR')
    p.add_argument('-v', '--verbose', action='store_true', help='verbose log')
    args = p.parse_args(argv)
    args.quality = max(1, min(95, args.quality))
    args.motion_quality = max(1, min(95, args.motion_quality))
    fps = rates.parse_fps(args.fps)
    if fps is None:
        p.error(f'--fps: use auto or a number, not {args.fps!r}')
    args.fps_auto = fps == 'auto'
    args.fps = 60 if args.fps_auto else fps
    args.tile = max(32, min(512, args.tile))
    return args


def pick_default_key(arg, monitors):
    if arg == 'auto':
        return 'auto'
    if arg.isdigit():
        idx = int(arg) - 1
        if 0 <= idx < len(monitors):
            return monitors[idx].device
        raise SystemExit(f'There is no display #{arg}. See --list')
    name = arg if arg.startswith('\\\\.\\') else '\\\\.\\' + arg.upper()
    if any(m.device == name for m in monitors) or arg.upper() == 'DEMO':
        return name if arg.upper() != 'DEMO' else 'DEMO'
    raise SystemExit(f'Display {arg} not found. See --list')


def print_monitors(monitors, provider, with_modes=False):
    print('Displays:')
    for i, m in enumerate(monitors, 1):
        flags = []
        if m.primary:
            flags.append('main')
        if m.virtual:
            flags.append('VIRTUAL')
        print(f'  [{i}] {m.device:<14} {m.width}×{m.height} at ({m.left},{m.top})  '
              f'{", ".join(flags)}  — {m.adapter or "?"} / {m.name or "?"}')
        if with_modes:
            modes = sorted(provider.list_modes(m.device), reverse=True)
            print('      modes:', ', '.join(f'{w}×{h}' for w, h in modes[:24]),
                  '…' if len(modes) > 24 else '')


def create_provider(args):
    if args.demo:
        return DemoProvider(*args.demo_size)
    if not win32.IS_WINDOWS:
        raise SystemExit('Screen capture works only on Windows. To try it on this OS, run with --demo.')
    win32.set_dpi_awareness()
    return WindowsProvider(draw_cursor=not args.no_cursor, captureblt=not args.no_captureblt,
                           method=args.capture)


def prepare(args, provider, pin=None):
    """Everything before serving: virtual display on, encoder probe, HTTPS.
    Returns a namespace the console and the window both use. notes are (key, text, params)."""
    from types import SimpleNamespace
    notes = []
    turned_on = []
    if not args.keep_display:
        try:
            if provider.power_managed():
                ok, msg = provider.power_virtual(True)
                if ok and msg == 'on':
                    notes.append(('vd_power_on', 'The virtual display was switched on.', {}))
                elif not ok:
                    notes.append(('vd_power_fail', f'Could not switch the virtual display on: {msg}',
                                  {'detail': msg}))
        except Exception:
            log.exception('switching the virtual display on failed')
        try:
            turned_on = provider.ensure_extended()
        except Exception:
            log.exception('auto-extend failed')
        if turned_on:
            notes.append(('display_auto_on', 'The virtual display was off — turned it on '
                          '(like Win+P → Extend).', {}))
    monitors = provider.list_monitors()
    default_key = pick_default_key(args.monitor, monitors)
    server = RiftScreenServer(args, provider, default_key)
    server.lang = args.lang if args.lang in LANGS else 'en'
    if pin is not None:
        server.pin = pin or None
    server.streamed_virtual.update(turned_on)

    video_note = 'off'
    video_error = ''
    if args.video != 'off':
        server.video_codec, desc = video.probe(args.encoder)
        if server.video_codec:
            server.video_desc = desc
            video_note = f'{server.video_codec} ({desc})'
        else:
            video_error = desc
            video_note = f'unavailable: {desc}'
            notes.append(('enc_none', f'Smooth video is unavailable: {desc}', {'detail': desc}))
    ssl_ctx = None
    if server.video_codec and args.https_port:
        try:
            import certs
            ssl_ctx = certs.ssl_context(local_ipv4_addresses())
            server.https_port = args.https_port
        except Exception as exc:
            video_note += f'; HTTPS not started: {exc}'
            notes.append(('https_fail', f'HTTPS was not started: {exc}',
                          {'port': args.https_port, 'detail': str(exc)}))
    ips = local_ipv4_addresses()
    pin_q = f'?pin={server.pin}' if server.pin else ''
    target, fallback = resolve_target(default_key, monitors)
    return SimpleNamespace(
        server=server, ssl_ctx=ssl_ctx, monitors=monitors, notes=notes,
        target=target, fallback=(default_key == 'auto' and fallback), video_note=video_note,
        video_error=video_error, ips=ips, pin_q=pin_q,
        urls=[f'http://{ip}:{args.port}/' for ip in ips],
        https_urls=([f'https://{ip}:{server.https_port}/' for ip in ips]
                    if server.video_codec and server.https_port else []))


def run_blocking(server, ssl_ctx, console=True):
    """Serve until Ctrl+C / request_stop(). Raises OSError if the port is busy."""
    try:
        asyncio.run(server.serve(ssl_ctx, console))
    except KeyboardInterrupt:
        pass
    finally:
        server.running = False
        server.pool.shutdown(wait=True)


def power_off_messages(provider):
    """Switch the virtual display device off, so that no virtual monitor is left in Windows
    while RiftScreen is not serving (another monitor or a projector can then be connected
    safely). Returns messages as (key, text, params)."""
    try:
        if not provider.power_managed():
            return []
        ok, msg = provider.power_virtual(False)
    except Exception as exc:
        ok, msg = False, str(exc)
    if ok:
        return [] if msg == 'already off' else [('vd_power_off', 'The virtual display was switched off.', {})]
    return [('vd_power_off_fail', f'Could not switch the virtual display off: {msg}', {'detail': msg})]


def finalize(args, provider, server, detach=True):
    """After serving: turn off the virtual displays we showed.
    Returns messages as (key, text, params)."""
    messages = []
    if detach and not args.keep_display and provider.kind == 'windows':
        for device in sorted(server.streamed_virtual):
            try:
                ok, msg = provider.detach_virtual(device)
            except Exception as exc:
                ok, msg = False, str(exc)
            name = device.replace('\\\\.\\', '')
            if ok:
                messages.append(('vd_off_ok', f'Virtual display {name} is off — windows are back '
                                 'on the main screen.', {'name': name}))
            else:
                messages.append(('vd_off_fail', f'Virtual display {name} was not turned off ({msg}). '
                                 'You can do it by hand: Win+P → PC screen only.',
                                 {'name': name, 'detail': msg}))
        messages += power_off_messages(provider)
    server.stopped.set()
    return messages


def main(argv=None):
    args = parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(Exception):
            stream.reconfigure(errors='replace')
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format='%(asctime)s %(message)s', datefmt='%H:%M:%S')
    logging.getLogger('aiohttp.access').setLevel(logging.WARNING)

    provider = create_provider(args)
    if args.list:
        print_monitors(provider.list_monitors(), provider, with_modes=True)
        return
    p = prepare(args, provider)
    server = p.server
    for _key, text, _params in p.notes:
        print(text)

    print(f'\nRiftScreen {VERSION} — a second screen over the local network\n')
    print_monitors(p.monitors, provider)
    if p.fallback:
        print('\n  ! No virtual display found. Showing the main screen for now.\n'
              '    Install the driver (driver\\install_driver.bat) and press Win+P → Extend.')
    elif p.target:
        print(f'\nStreaming: {p.target.label()}')
    print('\nOpen in a browser on the second device:')
    for url in p.urls:
        print(f'  {url}{p.pin_q}')
    print(f'PIN: {server.pin}' if server.pin else 'No PIN (--no-pin)')
    if p.https_urls:
        print('\nSmooth video (H.264) in the browser works only over HTTPS:')
        for url in p.https_urls:
            print(f'  {url}{p.pin_q}')
        print('  The browser will warn about the certificate: Advanced → Proceed.')
    print('Control from the client:', 'off (--view-only)' if args.view_only else 'allowed')
    print('Smooth video:', p.video_note)
    if not args.no_qr:
        with contextlib.suppress(ImportError, UnicodeEncodeError, OSError):
            import qrcode
            qr = qrcode.QRCode(border=1)
            qr.add_data(p.urls[0] + p.pin_q)
            qr.make(fit=True)
            print('\nQR code for the tablet/phone:')
            qr.print_ascii(invert=True)
    print('Stop: Ctrl+C\n')

    try:
        run_blocking(server, p.ssl_ctx)
    except OSError as exc:
        raise SystemExit(f'Could not open port {args.port}: {exc}. '
                         f'Maybe the server is already running — try --port 8770.')
    finally:
        for _key, text, _params in finalize(args, provider, server):
            print(text)
    print('Server stopped.', flush=True)


if __name__ == '__main__':
    main()
