/**
 * IBEX // AETHER RK-2038 — Storage Adapter, Web Audio Lip-Sync Player & Event Dispatcher
 *
 * Audio Ownership Rule:
 *   All Ibex voice WAVs play exclusively inside the frontend Web Audio API
 *   (AudioContext + AnalyserNode), providing real-time RMS amplitude for hologram
 *   lip-sync and calling window.pywebview.api.on_speech_finished() on exact onended.
 */

import { IbexHologram } from './ibex-hologram.js';
import { IbexHud } from './ibex-hud.js';

const AUDIO_ASSETS = [
  '/assets/audio/greet_morning.wav',
  '/assets/audio/greet_afternoon.wav',
  '/assets/audio/greet_evening.wav',
  '/assets/audio/complete.wav',
];

class IbexAudioPlayer {
  constructor() {
    this.ctx = null;
    this.analyser = null;
    this.timeData = null;
    this.buffers = new Map();
    this.currentSource = null;
    this.isPlaying = false;
  }

  _ensureContext() {
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      this.ctx = new AudioCtx();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 256;
      this.analyser.smoothingTimeConstant = 0.45;
      this.analyser.connect(this.ctx.destination);
      this.timeData = new Uint8Array(this.analyser.fftSize);
    }
    if (this.ctx.state === 'suspended') {
      this.ctx.resume().catch(() => {});
    }
  }

  async preloadAll() {
    // Pre-fetch raw ArrayBuffers so decodeAudioData is instant on first AudioContext unlock
    this._rawCache = new Map();
    await Promise.all(
      AUDIO_ASSETS.map(async (url) => {
        try {
          const resp = await fetch(url);
          if (resp.ok) {
            this._rawCache.set(url, await resp.arrayBuffer());
          }
        } catch (err) {
          console.warn('[IbexAudio] Preload skipped:', url, err);
        }
      })
    );
  }

  async _getBuffer(url) {
    this._ensureContext();
    if (this.buffers.has(url)) {
      return this.buffers.get(url);
    }
    let raw = this._rawCache?.get(url);
    if (!raw) {
      const resp = await fetch(url);
      if (!resp.ok) throw new Error(`HTTP ${resp.status} loading ${url}`);
      raw = await resp.arrayBuffer();
    } else {
      raw = raw.slice(0);
    }
    const decoded = await this.ctx.decodeAudioData(raw);
    this.buffers.set(url, decoded);
    return decoded;
  }

  stop() {
    if (this.currentSource) {
      try {
        this.currentSource.onended = null;
        this.currentSource.stop();
      } catch (_) {}
      this.currentSource = null;
    }
    this.isPlaying = false;
  }

  async play(url, onEnded) {
    this.stop();
    try {
      const buffer = await this._getBuffer(url);
      const src = this.ctx.createBufferSource();
      src.buffer = buffer;
      src.connect(this.analyser);
      this.currentSource = src;
      this.isPlaying = true;

      src.onended = () => {
        if (this.currentSource === src) {
          this.currentSource = null;
        }
        this.isPlaying = false;
        if (onEnded) onEnded();
      };
      src.start(0);
    } catch (err) {
      console.warn('[IbexAudio] Playback failed:', err);
      this.isPlaying = false;
      if (onEnded) onEnded();
    }
  }

  sampleRms() {
    if (!this.isPlaying || !this.analyser || !this.timeData) {
      return 0;
    }
    this.analyser.getByteTimeDomainData(this.timeData);
    let sumSq = 0;
    for (let i = 0; i < this.timeData.length; i++) {
      const norm = (this.timeData[i] - 128) / 128;
      sumSq += norm * norm;
    }
    const rms = Math.sqrt(sumSq / this.timeData.length);
    return Math.min(1.0, rms * 3.6);
  }
}

function getGreetingForLocalClock() {
  const hr = new Date().getHours();
  if (hr >= 5 && hr < 12) {
    return { url: '/assets/audio/greet_morning.wav', text: 'Good morning. How can I help?' };
  }
  if (hr >= 12 && hr < 18) {
    return { url: '/assets/audio/greet_afternoon.wav', text: 'Good afternoon. How can I help?' };
  }
  return { url: '/assets/audio/greet_evening.wav', text: 'Good evening. How can I help?' };
}

function initIbexBridge() {
  const overlayEl = document.getElementById('ibex-overlay');
  const canvasEl = document.getElementById('ibex-hologram-canvas');
  if (!overlayEl || !canvasEl) return;

  const audio = new IbexAudioPlayer();
  audio.preloadAll();

  const hologram = new IbexHologram(canvasEl, overlayEl);
  hologram.setAudioSampler(() => audio.sampleRms());

  let standaloneTimer = null;

  const notifySpeechFinished = () => {
    hologram.setAudioLevel(0);
    if (window.pywebview?.api?.on_speech_finished) {
      window.pywebview.api.on_speech_finished().catch(() => {});
    }
  };

  const triggerIbex = () => {
    if (window.pywebview?.api?.trigger_ibex) {
      window.pywebview.api.trigger_ibex().catch((err) => console.warn(err));
      return;
    }
    // Standalone browser preview mode (no pywebview backend attached)
    const g = getGreetingForLocalClock();
    window.__IBEX_DISPATCH__({
      type: 'IBEX_STATE',
      state: 'MATERIALIZE',
      audioUrl: g.url,
      caption: g.text,
      _standalone: true,
    });
  };

  const dismissIbex = () => {
    if (standaloneTimer) {
      clearTimeout(standaloneTimer);
      standaloneTimer = null;
    }
    if (window.pywebview?.api?.dismiss_ibex) {
      window.pywebview.api.dismiss_ibex().catch((err) => console.warn(err));
      return;
    }
    window.__IBEX_DISPATCH__({
      type: 'IBEX_STATE',
      state: 'DEMATERIALIZE',
      reason: 'user_command',
    });
  };

  const hud = new IbexHud({
    onTrigger: triggerIbex,
    onDismiss: dismissIbex,
  });

  // Main Python -> JS event dispatcher
  window.__IBEX_DISPATCH__ = function (event) {
    if (!event || typeof event !== 'object') return;

    switch (event.type) {
      case 'IBEX_RUNTIME_READY': {
        if (event.wakeModel?.tooltip) {
          hud.setWakeTooltip(event.wakeModel.tooltip);
        }
        break;
      }

      case 'IBEX_STATE': {
        if (event.state === 'MATERIALIZE') {
          hud.setActiveVisibility(true);
          hud.stopCountdown();
          hud.setStatus('IBEX // MATERIALIZING', 'speaking');
          hud.showCaption(event.caption || '');
          hologram.setMode('speaking');
          hologram.materialize();

          if (event.audioUrl) {
            audio.play(event.audioUrl, () => {
              notifySpeechFinished();
              if (event._standalone) {
                window.__IBEX_DISPATCH__({
                  type: 'IBEX_STATE',
                  state: 'ACTIVE_WINDOW',
                  timeoutSec: 10.0,
                  deadlineEpochMs: Date.now() + 10000,
                });
                standaloneTimer = setTimeout(() => {
                  window.__IBEX_DISPATCH__({
                    type: 'IBEX_STATE',
                    state: 'DEMATERIALIZE',
                    reason: 'timeout',
                  });
                }, 10000);
              }
            });
          } else {
            notifySpeechFinished();
          }
        } else if (event.state === 'ACTIVE_WINDOW') {
          hud.setActiveVisibility(true);
          hud.setStatus('IBEX // LISTENING', 'listening');
          hologram.setMode('listening');
          hud.startCountdown(event.timeoutSec || 10.0, event.deadlineEpochMs || null);
        } else if (event.state === 'DEMATERIALIZE') {
          audio.stop();
          hud.stopCountdown();
          hud.setStatus('IBEX // STANDBY', 'listening');
          hologram.setMode('listening');
          hologram.dematerialize(() => {
            hud.setActiveVisibility(false);
          });
        }
        break;
      }

      case 'IBEX_SPEECH_STATUS': {
        if (event.status === 'CAPTURING') {
          hud.setStatus('IBEX // CAPTURING VOICE', 'capturing');
          hud.pauseCountdown('REC');
          hologram.setMode('listening');
        } else if (event.status === 'TRANSCRIBING') {
          hud.setStatus('IBEX // PROCESSING', 'processing');
          hud.pauseCountdown('...');
          hologram.setMode('processing');
        }
        break;
      }

      case 'IBEX_SPEAK': {
        hud.setStatus('IBEX // CONFIRMING', 'speaking');
        hud.pauseCountdown('OK');
        hud.showCaption(event.caption || 'Complete.');
        hologram.setMode('speaking');
        if (event.audioUrl) {
          audio.play(event.audioUrl, notifySpeechFinished);
        } else {
          notifySpeechFinished();
        }
        break;
      }

      case 'IBEX_ADD_ENTRY': {
        if (event.entry && window.__PLANNER_HOOKS__?.addEntry) {
          window.__PLANNER_HOOKS__.addEntry(event.entry, { fromBackend: true });
        }
        if (event.transcript) {
          hud.showCaption(`"${event.transcript}" — Complete.`);
        }
        break;
      }

      case 'IBEX_SYNC_ALL': {
        if (Array.isArray(event.entries) && window.__PLANNER_HOOKS__?.replaceAllEntries) {
          window.__PLANNER_HOOKS__.replaceAllEntries(event.entries, { fromBackend: true });
        }
        if (event.transcript) {
          hud.showCaption(`"${event.transcript}" — Complete.`);
        }
        break;
      }

      case 'IBEX_FEEDBACK': {
        const isWarn = event.level === 'warn';
        hud.setStatus('IBEX // CLARIFICATION', isWarn ? 'warn' : 'listening');
        hud.showCaption(event.message || event.transcript || '', isWarn);
        break;
      }

      default:
        break;
    }
  };

  // PyWebView backend hydration & one-time localStorage migration
  const hydrateFromBackend = async () => {
    if (!window.pywebview?.api?.get_initial_state) return;
    try {
      const res = await window.pywebview.api.get_initial_state();
      if (!res || !res.ok) return;

      if (res.wakeModel?.tooltip) {
        hud.setWakeTooltip(res.wakeModel.tooltip);
      }

      const hooks = window.__PLANNER_HOOKS__;
      if (!hooks) return;

      if (Array.isArray(res.entries) && res.entries.length > 0) {
        hooks.replaceAllEntries(res.entries, { fromBackend: true });
      } else {
        const localEntries = hooks.getEntries ? hooks.getEntries() : [];
        if (Array.isArray(localEntries) && localEntries.length > 0) {
          await window.pywebview.api.save_entries(localEntries);
        }
      }

      if (res.settings && typeof res.settings === 'object' && Object.keys(res.settings).length > 0) {
        hooks.applySettings && hooks.applySettings(res.settings);
      }
    } catch (err) {
      console.warn('[IbexBridge] Backend hydration failed:', err);
    }
  };

  window.addEventListener('pywebviewready', hydrateFromBackend);
  if (window.pywebview?.api) {
    hydrateFromBackend();
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initIbexBridge);
} else {
  initIbexBridge();
}
