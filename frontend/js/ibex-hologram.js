/**
 * IBEX // AETHER RK-2038 — Three.js Shoulders-Up Holographic Humanoid
 *
 * Features:
 *  - Custom Fresnel + scanline + vertical laser-dissolve GLSL ShaderMaterial
 *  - Dual-mode geometry: attempts /assets/models/ibex_bust.glb via local GLTFLoader,
 *    with a sculpted procedural CyberLife android bust as mandatory instant fallback
 *  - Articulated jaw segment + right-temple Android LED ring synchronized to audio RMS
 *  - Rotating holographic emitter ring & rising cyan scanline micro-particles
 *  - Strictly 0% idle GPU usage in STANDBY (RAF loop stopped & canvas cleared)
 */

import * as THREE from '../vendor/three.module.min.js';
import { GLTFLoader } from '../vendor/GLTFLoader.js';

const HOLOGRAM_VERT = /* glsl */ `
  varying vec3 vNormalWorld;
  varying vec3 vViewDir;
  varying float vWorldY;

  void main() {
    vec4 worldPos = modelMatrix * vec4(position, 1.0);
    vWorldY = worldPos.y;
    vNormalWorld = normalize(mat3(modelMatrix) * normal);
    vViewDir = normalize(cameraPosition - worldPos.xyz);
    gl_Position = projectionMatrix * viewMatrix * worldPos;
  }
`;

const HOLOGRAM_FRAG = /* glsl */ `
  uniform float uTime;
  uniform float uDissolve;
  uniform float uAudioLevel;
  uniform float uYMin;
  uniform float uYMax;
  uniform vec3 uBaseColor;
  uniform vec3 uRimColor;
  uniform vec3 uCoreTint;

  varying vec3 vNormalWorld;
  varying vec3 vViewDir;
  varying float vWorldY;

  void main() {
    float scanY = mix(uYMin - 0.08, uYMax + 0.08, clamp(uDissolve, 0.0, 1.0));
    if (vWorldY > scanY) {
      discard;
    }

    vec3 N = normalize(vNormalWorld);
    vec3 V = normalize(vViewDir);
    float ndotv = clamp(abs(dot(N, V)), 0.0, 1.0);
    float fresnel = pow(1.0 - ndotv, 2.35);

    // Fine horizontal holographic scanlines + subtle audio-reactive ripple
    float ripple = sin(vWorldY * 32.0 - uTime * 7.5) * uAudioLevel * 0.14;
    float scanline = 0.84 + 0.16 * sin(vWorldY * 145.0 - uTime * 5.2);
    float drift = 0.90 + 0.10 * sin(vWorldY * 7.0 - uTime * 1.8);

    // Core-to-rim mix designed to read crisply over light porcelain/cyan glass
    vec3 col = mix(uCoreTint, uBaseColor, 0.38 + fresnel * 0.62);
    col = mix(col, uRimColor, pow(fresnel, 1.45) * (0.72 + uAudioLevel * 0.45));
    col *= scanline * drift;
    col += uBaseColor * (uAudioLevel * 0.28 + max(0.0, ripple));

    // Bright 2.5x white-cyan vertical laser materialization band within 0.04 units of scanY
    float bandDist = abs(scanY - vWorldY);
    float laserBand = (1.0 - smoothstep(0.0, 0.045, bandDist)) * step(0.01, uDissolve) * step(uDissolve, 0.995);
    col += vec3(0.85, 0.98, 1.0) * laserBand * 2.5;

    float alpha = clamp(0.24 + fresnel * 0.68 + laserBand * 0.65 + uAudioLevel * 0.14, 0.0, 0.96);
    gl_FragColor = vec4(col, alpha);
  }
`;

function easeOutCubic(x) {
  return 1 - Math.pow(1 - x, 3);
}

function easeInCubic(x) {
  return x * x * x;
}

export class IbexHologram {
  constructor(canvas, overlayEl) {
    this.canvas = canvas;
    this.overlayEl = overlayEl;
    this.renderer = null;
    this.scene = null;
    this.camera = null;
    this.bustGroup = null;
    this.jawPivot = null;
    this.templeLedMat = null;
    this.emitterGroup = null;
    this.particles = null;
    this.particleData = [];
    this.glbMorphTargets = [];
    this.glbJawBone = null;

    this.rafId = null;
    this.active = false;
    this.audioLevel = 0;
    this.smoothedAudio = 0;
    this.audioSampler = null;
    this.startTime = 0;

    // Dissolve tween state
    this.dissolve = 0.0;
    this.tween = null;

    this.uniforms = {
      uTime: { value: 0 },
      uDissolve: { value: 0.0 },
      uAudioLevel: { value: 0.0 },
      uYMin: { value: -0.95 },
      uYMax: { value: 1.05 },
      uBaseColor: { value: new THREE.Color(0.05, 0.76, 1.0) },
      uRimColor: { value: new THREE.Color(0.88, 0.98, 1.0) },
      uCoreTint: { value: new THREE.Color(0.02, 0.24, 0.40) },
    };

    this.holoMaterial = new THREE.ShaderMaterial({
      vertexShader: HOLOGRAM_VERT,
      fragmentShader: HOLOGRAM_FRAG,
      uniforms: this.uniforms,
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
    });

    this.wireMaterial = new THREE.MeshBasicMaterial({
      color: 0x38d9ff,
      wireframe: true,
      transparent: true,
      opacity: 0.16,
      depthWrite: false,
    });

    this._initScene();
    this._buildProceduralBust();
    this._buildEmitterRing();
    this._buildParticles();
    this._tryLoadCustomGlb();

    window.addEventListener('resize', () => this._handleResize());
  }

  _initScene() {
    this.scene = new THREE.Scene();

    const width = this.canvas.clientWidth || 440;
    const height = this.canvas.clientHeight || 520;

    this.camera = new THREE.PerspectiveCamera(34, width / height, 0.1, 30);
    this.camera.position.set(0.0, 0.16, 3.15);
    this.camera.lookAt(0, 0.08, 0);

    this.renderer = new THREE.WebGLRenderer({
      canvas: this.canvas,
      alpha: true,
      antialias: true,
      powerPreference: 'high-performance',
    });
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(width, height, false);
  }

  _handleResize() {
    if (!this.renderer || !this.camera) return;
    const width = this.canvas.clientWidth || 440;
    const height = this.canvas.clientHeight || 520;
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height, false);
  }

  _addHoloMesh(geometry, parent, withWireframe = true) {
    const mesh = new THREE.Mesh(geometry, this.holoMaterial);
    parent.add(mesh);
    if (withWireframe) {
      const wire = new THREE.Mesh(geometry, this.wireMaterial);
      wire.scale.setScalar(1.015);
      parent.add(wire);
    }
    return mesh;
  }

  _buildProceduralBust() {
    this.bustGroup = new THREE.Group();
    this.scene.add(this.bustGroup);

    // 1. Sculpted Android Cranium (smooth lathe profile)
    const headPoints = [
      new THREE.Vector2(0.01, -0.34),
      new THREE.Vector2(0.18, -0.28),
      new THREE.Vector2(0.28, -0.10),
      new THREE.Vector2(0.32, 0.10),
      new THREE.Vector2(0.31, 0.28),
      new THREE.Vector2(0.25, 0.43),
      new THREE.Vector2(0.14, 0.51),
      new THREE.Vector2(0.01, 0.54),
    ];
    const craniumGeo = new THREE.LatheGeometry(headPoints, 36);
    craniumGeo.scale(0.92, 1.02, 1.06);
    const craniumGroup = new THREE.Group();
    craniumGroup.position.set(0, 0.34, 0);
    this._addHoloMesh(craniumGeo, craniumGroup, true);

    // Subtle sculpted facial visor / brow ridge plate
    const visorGeo = new THREE.CylinderGeometry(0.305, 0.275, 0.14, 28, 1, true, -Math.PI * 0.34, Math.PI * 0.68);
    const visorMesh = new THREE.Mesh(visorGeo, this.holoMaterial);
    visorMesh.position.set(0, 0.12, 0.03);
    craniumGroup.add(visorMesh);

    // Subtle nose bridge ridge
    const noseGeo = new THREE.ConeGeometry(0.045, 0.16, 4);
    noseGeo.rotateY(Math.PI / 4);
    const noseMesh = new THREE.Mesh(noseGeo, this.holoMaterial);
    noseMesh.position.set(0, 0.02, 0.31);
    noseMesh.scale.set(0.8, 1.0, 0.6);
    craniumGroup.add(noseMesh);

    // 2. Articulated Lower Jaw Segment (pivots on audioLevel)
    this.jawPivot = new THREE.Group();
    this.jawPivot.position.set(0, 0.16, 0.05);
    const jawGeo = new THREE.CylinderGeometry(0.21, 0.11, 0.22, 24, 2, false, -Math.PI * 0.45, Math.PI * 0.9);
    jawGeo.scale(0.95, 1.0, 1.12);
    const jawMesh = new THREE.Mesh(jawGeo, this.holoMaterial);
    jawMesh.position.set(0, -0.14, 0.10);
    this.jawPivot.add(jawMesh);
    const jawWire = new THREE.Mesh(jawGeo, this.wireMaterial);
    jawWire.position.copy(jawMesh.position);
    jawWire.scale.setScalar(1.015);
    this.jawPivot.add(jawWire);
    this.bustGroup.add(this.jawPivot);

    // 3. Floating Android Temple LED Ring on right temple
    const ledGeo = new THREE.TorusGeometry(0.055, 0.011, 14, 32);
    this.templeLedMat = new THREE.MeshBasicMaterial({
      color: 0x00d4ff,
      transparent: true,
      opacity: 0.95,
    });
    const templeLed = new THREE.Mesh(ledGeo, this.templeLedMat);
    templeLed.position.set(-0.295, 0.19, 0.13);
    templeLed.rotation.y = -Math.PI * 0.42;
    craniumGroup.add(templeLed);

    this.bustGroup.add(craniumGroup);

    // 4. Slender Neck + 3 Segmented Cybernetic Collar Rings
    const neckGeo = new THREE.CylinderGeometry(0.145, 0.185, 0.34, 28, 3);
    const neckGroup = new THREE.Group();
    neckGroup.position.set(0, -0.14, -0.02);
    this._addHoloMesh(neckGeo, neckGroup, true);

    for (let i = 0; i < 3; i++) {
      const ringGeo = new THREE.TorusGeometry(0.168 + i * 0.016, 0.008, 10, 36);
      ringGeo.rotateX(Math.PI / 2);
      const ring = new THREE.Mesh(ringGeo, this.holoMaterial);
      ring.position.set(0, 0.07 - i * 0.09, 0);
      neckGroup.add(ring);
    }
    this.bustGroup.add(neckGroup);

    // 5. Swept Shoulders / Clavicle Silhouette
    const torsoPoints = [
      new THREE.Vector2(0.68, -0.58),
      new THREE.Vector2(0.74, -0.36),
      new THREE.Vector2(0.64, -0.16),
      new THREE.Vector2(0.36, -0.04),
      new THREE.Vector2(0.19, 0.02),
    ];
    const shouldersGeo = new THREE.LatheGeometry(torsoPoints, 36);
    shouldersGeo.scale(1.12, 1.0, 0.56);
    const shouldersGroup = new THREE.Group();
    shouldersGroup.position.set(0, -0.28, -0.02);
    this._addHoloMesh(shouldersGeo, shouldersGroup, true);
    this.bustGroup.add(shouldersGroup);

    this.uniforms.uYMin.value = -0.90;
    this.uniforms.uYMax.value = 0.94;
  }

  _buildEmitterRing() {
    this.emitterGroup = new THREE.Group();
    this.emitterGroup.position.set(0, -0.88, 0);

    const outerGeo = new THREE.RingGeometry(0.74, 0.78, 64);
    outerGeo.rotateX(-Math.PI / 2);
    const outerMat = new THREE.MeshBasicMaterial({
      color: 0x00b8f0,
      transparent: true,
      opacity: 0.55,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    this.emitterGroup.add(new THREE.Mesh(outerGeo, outerMat));

    const innerGeo = new THREE.RingGeometry(0.56, 0.585, 48);
    innerGeo.rotateX(-Math.PI / 2);
    const innerMat = new THREE.MeshBasicMaterial({
      color: 0x38d9ff,
      transparent: true,
      opacity: 0.42,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    this.emitterGroup.add(new THREE.Mesh(innerGeo, innerMat));

    // Concentric radial ticks
    const tickGeo = new THREE.PlaneGeometry(0.018, 0.09);
    tickGeo.rotateX(-Math.PI / 2);
    for (let i = 0; i < 24; i++) {
      const angle = (i / 24) * Math.PI * 2;
      const tick = new THREE.Mesh(tickGeo, outerMat);
      tick.position.set(Math.cos(angle) * 0.67, 0.002, Math.sin(angle) * 0.67);
      tick.rotation.y = -angle + Math.PI / 2;
      this.emitterGroup.add(tick);
    }

    this.scene.add(this.emitterGroup);
  }

  _buildParticles() {
    const count = 48;
    const positions = new Float32Array(count * 3);
    this.particleData = [];
    for (let i = 0; i < count; i++) {
      const angle = Math.random() * Math.PI * 2;
      const radius = 0.22 + Math.random() * 0.55;
      const y = -0.88 + Math.random() * 1.8;
      positions[i * 3] = Math.cos(angle) * radius;
      positions[i * 3 + 1] = y;
      positions[i * 3 + 2] = Math.sin(angle) * radius * 0.65;
      this.particleData.push({
        angle,
        radius,
        speed: 0.25 + Math.random() * 0.45,
        y,
      });
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    const mat = new THREE.PointsMaterial({
      color: 0x38d9ff,
      size: 0.028,
      transparent: true,
      opacity: 0.68,
      depthWrite: false,
    });
    this.particles = new THREE.Points(geo, mat);
    this.scene.add(this.particles);
  }

  async _tryLoadCustomGlb() {
    try {
      const resp = await fetch('/assets/models/manifest.json');
      if (!resp.ok) return;
      const manifest = await resp.json();
      if (!manifest || !manifest.hasCustomBust) return;
    } catch (_) {
      return;
    }

    const loader = new GLTFLoader();
    loader.load(
      '/assets/models/ibex_bust.glb',
      (gltf) => {
        const root = gltf.scene;
        const box = new THREE.Box3().setFromObject(root);
        const size = new THREE.Vector3();
        const center = new THREE.Vector3();
        box.getSize(size);
        box.getCenter(center);

        const maxDim = Math.max(size.x, size.y, size.z) || 1;
        const scale = 1.75 / maxDim;
        root.scale.setScalar(scale);
        root.position.set(-center.x * scale, -center.y * scale + 0.05, -center.z * scale);

        this.glbMorphTargets = [];
        this.glbJawBone = null;

        root.traverse((obj) => {
          if (obj.isBone && /jaw/i.test(obj.name)) {
            this.glbJawBone = obj;
          }
          if (obj.isMesh) {
            obj.material = this.holoMaterial;
            if (obj.morphTargetDictionary && obj.morphTargetInfluences) {
              for (const key of ['jawOpen', 'viseme_aa', 'mouthOpen']) {
                if (key in obj.morphTargetDictionary) {
                  this.glbMorphTargets.push({
                    influences: obj.morphTargetInfluences,
                    index: obj.morphTargetDictionary[key],
                  });
                }
              }
            }
          }
        });

        // Swap procedural bust for custom GLB
        this.scene.remove(this.bustGroup);
        this.bustGroup = new THREE.Group();
        this.bustGroup.add(root);
        this.scene.add(this.bustGroup);
        this.jawPivot = null;
      },
      undefined,
      () => {
        // Optional ibex_bust.glb not present — keep procedural CyberLife bust silently
      }
    );
  }

  setAudioSampler(fn) {
    this.audioSampler = fn;
  }

  setAudioLevel(level) {
    this.audioLevel = Math.max(0, Math.min(1, Number(level) || 0));
  }

  setMode(mode) {
    if (!this.templeLedMat) return;
    if (mode === 'speaking') {
      this.templeLedMat.color.setHex(0xffffff);
    } else if (mode === 'processing') {
      this.templeLedMat.color.setHex(0xffaa00);
    } else {
      this.templeLedMat.color.setHex(0x00d4ff);
    }
  }

  materialize() {
    this.overlayEl.classList.remove('ibex-hidden');
    this.overlayEl.setAttribute('aria-hidden', 'false');
    this._handleResize();

    this.active = true;
    this.tween = {
      from: this.dissolve,
      to: 1.0,
      start: performance.now(),
      duration: 750,
      ease: easeOutCubic,
      onComplete: null,
    };

    if (!this.rafId) {
      this.startTime = performance.now();
      this._loop(this.startTime);
    }
  }

  dematerialize(onDone) {
    if (!this.active && this.dissolve <= 0.001) {
      this._stopLoop();
      if (onDone) onDone();
      return;
    }

    this.tween = {
      from: this.dissolve,
      to: 0.0,
      start: performance.now(),
      duration: 650,
      ease: easeInCubic,
      onComplete: () => {
        this.active = false;
        this._stopLoop();
        if (onDone) onDone();
      },
    };
  }

  _stopLoop() {
    if (this.rafId) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    this.smoothedAudio = 0;
    this.audioLevel = 0;
    this.uniforms.uAudioLevel.value = 0;
    if (this.renderer) {
      this.renderer.clear();
    }
    this.overlayEl.classList.add('ibex-hidden');
    this.overlayEl.setAttribute('aria-hidden', 'true');
  }

  _loop(now) {
    this.rafId = requestAnimationFrame((t) => this._loop(t));

    const elapsed = (now - this.startTime) * 0.001;
    this.uniforms.uTime.value = elapsed;

    // Sample live Web Audio RMS if available
    if (typeof this.audioSampler === 'function') {
      this.audioLevel = this.audioSampler();
    }
    this.smoothedAudio += (this.audioLevel - this.smoothedAudio) * 0.35;
    this.uniforms.uAudioLevel.value = this.smoothedAudio;

    // Update dissolve tween
    if (this.tween) {
      const p = Math.max(0, Math.min(1, (performance.now() - this.tween.start) / this.tween.duration));
      this.dissolve = this.tween.from + (this.tween.to - this.tween.from) * this.tween.ease(p);
      this.uniforms.uDissolve.value = this.dissolve;
      if (p >= 1) {
        const done = this.tween.onComplete;
        this.tween = null;
        if (done) {
          done();
          return;
        }
      }
    }

    // Subtle organic idle hover & head micro-motion
    if (this.bustGroup) {
      this.bustGroup.position.y = Math.sin(elapsed * 1.45) * 0.025;
      this.bustGroup.rotation.y = Math.sin(elapsed * 0.55) * 0.12 - 0.14;
      this.bustGroup.rotation.x = Math.sin(elapsed * 0.85) * 0.03;
    }

    // Lip-sync jaw articulation
    if (this.jawPivot) {
      this.jawPivot.rotation.x = this.smoothedAudio * 0.16;
    }
    if (this.glbJawBone) {
      this.glbJawBone.rotation.x = this.smoothedAudio * 0.18;
    }
    for (const target of this.glbMorphTargets) {
      target.influences[target.index] = Math.min(1, this.smoothedAudio * 1.2);
    }

    // Emitter rotation
    if (this.emitterGroup) {
      this.emitterGroup.rotation.y = elapsed * 0.45;
      this.emitterGroup.scale.setScalar(0.75 + 0.25 * this.dissolve);
    }

    // Rising cyan micro-particles along scanline
    if (this.particles) {
      const posAttr = this.particles.geometry.getAttribute('position');
      const scanY = this.uniforms.uYMin.value + (this.uniforms.uYMax.value - this.uniforms.uYMin.value) * this.dissolve;
      for (let i = 0; i < this.particleData.length; i++) {
        const p = this.particleData[i];
        p.y += p.speed * 0.012;
        if (p.y > scanY + 0.08) {
          p.y = this.uniforms.uYMin.value;
        }
        p.angle += 0.004;
        posAttr.setXYZ(
          i,
          Math.cos(p.angle) * p.radius,
          p.y,
          Math.sin(p.angle) * p.radius * 0.65
        );
      }
      posAttr.needsUpdate = true;
      this.particles.material.opacity = 0.65 * this.dissolve;
    }

    this.renderer.render(this.scene, this.camera);
  }
}
