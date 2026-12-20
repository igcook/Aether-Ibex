/**
 * IBEX // AETHER RK-2038 — Floating Trigger Button, 10s Radial Countdown Ring & Caption HUD
 */

const RING_CIRCUMFERENCE = 2 * Math.PI * 54; // ~339.292

export class IbexHud {
  constructor({ onTrigger, onDismiss }) {
    this.onTrigger = onTrigger;
    this.onDismiss = onDismiss;

    this.overlayEl = document.getElementById('ibex-overlay');
    this.emitterRingEl = document.querySelector('.ibex-emitter-ring');
    this.timerProgressEl = document.getElementById('ibex-timer-progress');
    this.timerLabelEl = document.getElementById('ibex-timer-label');
    this.statusPillEl = document.getElementById('ibex-status-pill');
    this.ledDotEl = this.statusPillEl?.querySelector('.ibex-led-dot');
    this.statusTextEl = document.getElementById('ibex-status-text');
    this.captionBarEl = document.getElementById('ibex-caption-bar');
    this.dismissBtnEl = document.getElementById('ibex-dismiss-btn');
    this.wakeFabEl = document.getElementById('ibex-wake-fab');

    this._countdownRaf = null;
    this._deadlineMs = 0;
    this._totalSec = 10.0;
    this._paused = false;
    this._isVisible = false;

    this._bindEvents();
  }

  _bindEvents() {
    if (this.wakeFabEl) {
      this.wakeFabEl.addEventListener('click', () => {
        if (this.onTrigger) this.onTrigger();
      });
    }
    if (this.dismissBtnEl) {
      this.dismissBtnEl.addEventListener('click', () => {
        if (this.onDismiss) this.onDismiss();
      });
    }

    window.addEventListener('keydown', (e) => {
      // Ctrl+Shift+I -> activate Ibex
      if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 'i') {
        e.preventDefault();
        if (this.onTrigger) this.onTrigger();
        return;
      }

      // ESC when Ibex overlay is active -> dismiss Ibex
      if (e.key === 'Escape' && this._isVisible) {
        e.preventDefault();
        if (this.onDismiss) this.onDismiss();
        return;
      }

      // 'V' hotkey fallback when not typing in an input/textarea
      const tag = (e.target && e.target.tagName) || '';
      if (
        !e.ctrlKey &&
        !e.metaKey &&
        !e.altKey &&
        e.key.toLowerCase() === 'v' &&
        tag !== 'INPUT' &&
        tag !== 'TEXTAREA' &&
        !e.target?.isContentEditable
      ) {
        e.preventDefault();
        if (this.onTrigger) this.onTrigger();
      }
    });
  }

  setWakeTooltip(tooltip) {
    if (this.wakeFabEl && tooltip) {
      this.wakeFabEl.title = `${tooltip} (Click or press Ctrl+Shift+I / V)`;
    }
  }

  setActiveVisibility(visible) {
    this._isVisible = visible;
    if (this.wakeFabEl) {
      this.wakeFabEl.classList.toggle('ibex-fab-hidden', visible);
    }
    if (!visible) {
      this.stopCountdown();
      this.hideCaption();
    }
  }

  setStatus(text, ledMode = 'listening') {
    if (this.statusTextEl) {
      this.statusTextEl.textContent = text;
    }
    if (this.ledDotEl) {
      this.ledDotEl.className = 'ibex-led-dot';
      if (ledMode && ledMode !== 'listening') {
        this.ledDotEl.classList.add(ledMode);
      }
    }
  }

  showCaption(text, isWarn = false) {
    if (!this.captionBarEl) return;
    if (!text) {
      this.hideCaption();
      return;
    }
    this.captionBarEl.textContent = text;
    this.captionBarEl.classList.remove('ibex-caption-hidden');
    this.captionBarEl.classList.toggle('ibex-caption-warn', Boolean(isWarn));
  }

  hideCaption() {
    if (!this.captionBarEl) return;
    this.captionBarEl.classList.add('ibex-caption-hidden');
    this.captionBarEl.classList.remove('ibex-caption-warn');
  }

  startCountdown(timeoutSec = 10.0, deadlineEpochMs = null) {
    this._totalSec = Math.max(1.0, Number(timeoutSec) || 10.0);
    this._deadlineMs = deadlineEpochMs || Date.now() + this._totalSec * 1000;
    this._paused = false;

    if (this.emitterRingEl) {
      this.emitterRingEl.classList.add('visible');
      this.emitterRingEl.classList.remove('paused', 'urgent');
    }

    if (!this._countdownRaf) {
      this._tickCountdown();
    }
  }

  pauseCountdown(labelText = 'REC') {
    this._paused = true;
    if (this._countdownRaf) {
      cancelAnimationFrame(this._countdownRaf);
      this._countdownRaf = null;
    }
    if (this.emitterRingEl) {
      this.emitterRingEl.classList.add('visible', 'paused');
      this.emitterRingEl.classList.remove('urgent');
    }
    if (this.timerLabelEl) {
      this.timerLabelEl.textContent = labelText;
    }
  }

  stopCountdown() {
    this._paused = false;
    if (this._countdownRaf) {
      cancelAnimationFrame(this._countdownRaf);
      this._countdownRaf = null;
    }
    if (this.emitterRingEl) {
      this.emitterRingEl.classList.remove('visible', 'paused', 'urgent');
    }
    if (this.timerProgressEl) {
      this.timerProgressEl.style.strokeDashoffset = '0';
    }
    if (this.timerLabelEl) {
      this.timerLabelEl.textContent = '10.0s';
    }
  }

  _tickCountdown() {
    if (this._paused) return;
    const remMs = Math.max(0, this._deadlineMs - Date.now());
    const remSec = remMs / 1000;
    const ratio = Math.max(0, Math.min(1, remSec / this._totalSec));

    if (this.timerProgressEl) {
      this.timerProgressEl.style.strokeDashoffset = String(
        (RING_CIRCUMFERENCE * (1 - ratio)).toFixed(2)
      );
    }
    if (this.timerLabelEl) {
      this.timerLabelEl.textContent = `${remSec.toFixed(1)}s`;
    }
    if (this.emitterRingEl) {
      this.emitterRingEl.classList.toggle('urgent', remSec <= 2.5);
    }

    if (remMs > 0) {
      this._countdownRaf = requestAnimationFrame(() => this._tickCountdown());
    } else {
      this._countdownRaf = null;
    }
  }
}
