import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import gsap from 'gsap';
import type { World } from './World';
import { IS_MOBILE } from './World';

/**
 * First-person walkthrough of the furnished sample flat (type A).
 * Light is baked in Blender Cycles into lightmap atlases (no real-time lights needed), the polished vitrified
 * floor gets a live planar reflection, and the real 14th-floor Surat view surrounds the flat.
 * Blender is z-up metres; glTF/three is y-up with three.z = -blender.y.
 */
type Box = [number, number, number, number];          // three-space x0, x1, z0, z1
type Room = { id: string; name: string; dim?: string; rect: [number, number, number, number] };
type RoomsJson = { rooms: Room[]; spawn: number[]; spawnLook: number[]; balcony: number[]; balconyLook: number[] };

const BASE = '/walk';
const EYE = 1.6;
const R = 0.24;               // body radius (m)
const SPEED = IS_MOBILE ? 1.35 : 1.45;   // m/s walking
const RUN = 2.4;

export class Walkthrough {
  scene = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(IS_MOBILE ? 74 : 68, innerWidth / innerHeight, 0.03, 2000);
  active = false;
  ready = false;
  room?: Room;
  onRoom?: (r: Room | undefined) => void;
  private loaded?: Promise<void>;
  private boxes: Box[] = [];
  private rooms: Room[] = [];
  private data?: RoomsJson;
  private pos = new THREE.Vector3();
  private yaw = 0;
  private pitch = 0;
  private keys = new Set<string>();
  private joy = new THREE.Vector2();
  private walkT = 0;
  private auto?: gsap.core.Tween;
  private reflector?: THREE.Mesh;
  private ui?: HTMLElement;
  private disposers: (() => void)[] = [];
  private rcaster = new THREE.Raycaster();
  private floorPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);

  constructor(private world: World) {
    world.onTick((dt) => { if (this.active && this.ready) this.tick(Math.min(dt, 0.05)); });
  }

  // ---------------------------------------------------------------- loading
  private load(onProgress?: (p: number) => void) {
    if (this.loaded) return this.loaded;
    this.loaded = (async () => {
      const v = `?v=${__BUILD__}`;
      const [rj, cj] = await Promise.all([
        fetch(`${BASE}/rooms.json${v}`).then((r) => r.json()) as Promise<RoomsJson>,
        fetch(`${BASE}/colliders.json${v}`).then((r) => r.json()) as Promise<[number, number, number, number, string][]>,
      ]);
      this.data = rj;
      this.rooms = rj.rooms;
      this.boxes = cj.map(([x0, x1, y0, y1]) => [x0, x1, -y1, -y0] as Box);

      const loader = new GLTFLoader();
      loader.setMeshoptDecoder(MeshoptDecoder);
      const gltf = await loader.loadAsync(`${BASE}/walk.glb${v}`, (e) => e.total && onProgress?.(0.15 * e.loaded / e.total));
      const tl = new THREE.TextureLoader();
      const suffix = IS_MOBILE ? '_m' : '';
      const maps = new Map<string, THREE.Texture>();
      const names = new Set<string>();
      gltf.scene.traverse((o) => {
        const m = (o as THREE.Mesh).material as THREE.Material | undefined;
        if (m?.name?.startsWith('lm_')) names.add(m.name);
      });
      let done = 0;
      await Promise.all([...names].map(async (n) => {
        const t = await tl.loadAsync(`${BASE}/${n}${suffix}.webp${v}`);
        t.colorSpace = THREE.SRGBColorSpace;
        t.flipY = false;
        t.anisotropy = Math.min(8, this.world.renderer.capabilities.getMaxAnisotropy());
        maps.set(n, t);
        onProgress?.(0.15 + 0.75 * (++done / names.size));
      }));
      gltf.scene.traverse((o) => {
        const mesh = o as THREE.Mesh;
        if (!mesh.isMesh) return;
        const name = (mesh.material as THREE.Material).name;
        if (name.startsWith('lm_')) {
          mesh.material = new THREE.MeshBasicMaterial({ map: maps.get(name), toneMapped: false });
        } else if (name.startsWith('glass')) {
          mesh.material = new THREE.MeshBasicMaterial({ color: 0xd9e6ec, transparent: true, opacity: 0.12, depthWrite: false, side: THREE.DoubleSide, toneMapped: false });
          mesh.renderOrder = 3;
        } else if (name.startsWith('sheer')) {
          mesh.material = new THREE.MeshBasicMaterial({ color: 0xf6f3ee, transparent: true, opacity: 0.62, depthWrite: false, side: THREE.DoubleSide, toneMapped: false });
          mesh.renderOrder = 2;
        }
        mesh.matrixAutoUpdate = false;
        mesh.updateMatrix();
      });
      this.scene.add(gltf.scene);

      // the real 14th-floor view (stitched photo panorama from the balcony, 23 Nov 2026) all around the flat
      const view = await tl.loadAsync(`${BASE}/view${suffix}.jpg${v}`);
      view.colorSpace = THREE.SRGBColorSpace;
      view.mapping = THREE.EquirectangularReflectionMapping;
      this.scene.background = view;
      this.scene.backgroundRotation.set(0, -Math.PI / 2, 0);   // image centre = looking out of the balcony (+z, south)
      this.scene.backgroundIntensity = 1.0;
      onProgress?.(0.95);

      // polished vitrified floor: a faint live reflection over the baked floor
      if (!IS_MOBILE || this.world.renderer.capabilities.maxTextureSize >= 8192) this.addReflection();
      onProgress?.(1);
    })();
    return this.loaded;
  }

  private addReflection() {
    const xs = this.rooms.flatMap((r) => [r.rect[0], r.rect[1]]), ys = this.rooms.flatMap((r) => [r.rect[2], r.rect[3]]);
    const w = Math.max(...xs) - Math.min(...xs) + 1, d = Math.max(...ys) - Math.min(...ys) + 1;
    const cx = (Math.max(...xs) + Math.min(...xs)) / 2, cz = -(Math.max(...ys) + Math.min(...ys)) / 2;
    const geo = new THREE.PlaneGeometry(w, d);
    const scale = IS_MOBILE ? 0.35 : 0.6;
    const rt = new THREE.WebGLRenderTarget(Math.round(innerWidth * scale), Math.round(innerHeight * scale), { type: THREE.HalfFloatType });
    const texMatrix = new THREE.Matrix4();
    const mat = new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, toneMapped: false,
      uniforms: { tDiffuse: { value: rt.texture }, textureMatrix: { value: texMatrix }, opacity: { value: 0.16 } },
      vertexShader: `uniform mat4 textureMatrix; varying vec4 vUv; varying vec3 vW;
        void main(){ vUv = textureMatrix * vec4(position,1.0); vW = (modelMatrix*vec4(position,1.0)).xyz; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0); }`,
      fragmentShader: `uniform sampler2D tDiffuse; uniform float opacity; varying vec4 vUv; varying vec3 vW;
        void main(){ vec2 uv = vUv.xy / vUv.w;
          vec3 c = vec3(0.0); float k = 0.0;
          for (int i=-2;i<=2;i++){ for(int j=-2;j<=2;j++){ float wgt = 1.0/(1.0+float(i*i+j*j)); c += texture2D(tDiffuse, uv + vec2(float(i),float(j))*0.0016).rgb*wgt; k+=wgt; } }
          c /= k;
          float l = dot(c, vec3(0.299,0.587,0.114));
          gl_FragColor = vec4(c, opacity * smoothstep(0.08, 0.9, l)); }`,
    });
    const m = new THREE.Mesh(geo, mat);
    m.rotation.x = -Math.PI / 2;
    m.position.set(cx, 0.002, cz);
    m.renderOrder = 1;
    this.reflector = m;
    this.scene.add(m);
    const vcam = new THREE.PerspectiveCamera();
    const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -0.002);
    const reflect = new THREE.Matrix4().set(1, 0, 0, 0, 0, -1, 0, 0.004, 0, 0, 1, 0, 0, 0, 0, 1);
    const bias = new THREE.Matrix4().set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1);
    m.onBeforeRender = (renderer) => {
      vcam.copy(this.camera);
      vcam.matrixWorld.premultiply(reflect);
      vcam.matrixWorldInverse.copy(vcam.matrixWorld).invert();
      vcam.projectionMatrix.copy(this.camera.projectionMatrix);
      texMatrix.copy(bias).multiply(vcam.projectionMatrix).multiply(vcam.matrixWorldInverse);
      const cur = renderer.getRenderTarget();
      const clip = renderer.clippingPlanes;
      m.visible = false;
      renderer.clippingPlanes = [plane];
      renderer.setRenderTarget(rt);
      renderer.clear();
      renderer.render(this.scene, vcam);
      renderer.setRenderTarget(cur);
      renderer.clippingPlanes = clip;
      m.visible = true;
    };
    this.disposers.push(() => rt.dispose());
  }

  // ---------------------------------------------------------------- open / close
  async open(onProgress?: (p: number) => void, at: 'door' | 'balcony' = 'door') {
    this.active = true;
    this.world.controls.enabled = false;
    this.world.overrideScene = { scene: this.scene, camera: this.camera };
    this.world.overrideResize = (w, h) => { this.camera.aspect = w / h; this.camera.updateProjectionMatrix(); };
    this.camera.aspect = innerWidth / innerHeight;
    this.camera.updateProjectionMatrix();
    await this.load(onProgress);
    if (!this.active) return;
    this.place(at);
    this.ready = true;
    this.bindInput();
  }

  close() {
    this.active = false;
    this.ready = false;
    this.auto?.kill();
    this.keys.clear();
    this.joy.set(0, 0);
    this.world.controls.enabled = true;
    this.world.overrideScene = undefined;
    this.world.overrideResize = undefined;
    this.disposers.splice(0).forEach((f) => f());
    this.ui?.remove();
    this.ui = undefined;
    if (this.reflector) { this.scene.remove(this.reflector); this.reflector = undefined; this.loaded = this.loaded?.then(() => { if (!IS_MOBILE) this.addReflection(); }); }
  }

  place(at: 'door' | 'balcony') {
    const d = this.data!;
    const p = at === 'balcony' ? d.balcony : d.spawn, l = at === 'balcony' ? d.balconyLook : d.spawnLook;
    this.pos.set(p[0], EYE, -p[1]);
    const dx = l[0] - p[0], dz = -(l[1] - p[1]);
    this.yaw = Math.atan2(-dx, -dz);
    this.pitch = -0.06;
    this.apply(0);
  }

  /** Smoothly walk to a room (used by the room chips). */
  goRoom(id: string) {
    const r = this.rooms.find((x) => x.id === id);
    if (!r) return;
    const tx = (r.rect[0] + r.rect[1]) / 2, tz = -(r.rect[2] + r.rect[3]) / 2;
    this.walkTo(tx, tz, true);
  }

  private walkTo(tx: number, tz: number, face = false) {
    this.auto?.kill();
    const from = this.pos.clone();
    const dist = Math.hypot(tx - from.x, tz - from.z);
    if (dist < 0.05) return;
    const yaw0 = this.yaw;
    const target = Math.atan2(-(tx - from.x), -(tz - from.z));
    let dy = target - yaw0; dy = Math.atan2(Math.sin(dy), Math.cos(dy));
    const o = { t: 0 };
    this.auto = gsap.to(o, {
      t: 1, duration: Math.min(4, 0.6 + dist / 1.6), ease: 'power2.inOut',
      onUpdate: () => {
        const nx = from.x + (tx - from.x) * o.t, nz = from.z + (tz - from.z) * o.t;
        this.move(nx - this.pos.x, nz - this.pos.z);
        if (face || dist > 0.6) this.yaw = yaw0 + dy * Math.min(1, o.t * 2.2);
        this.walkT += 0.12;
      },
    });
  }

  // ---------------------------------------------------------------- input
  private bindInput() {
    const c = this.world.canvas;
    const on = <K extends keyof WindowEventMap>(t: EventTarget, ev: K | string, f: (e: never) => void, opt?: AddEventListenerOptions) => {
      t.addEventListener(ev, f as EventListener, opt);
      this.disposers.push(() => t.removeEventListener(ev, f as EventListener, opt));
    };
    on(window, 'keydown', (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest?.('input,textarea,select')) return;
      const k = e.key.toLowerCase();
      if (['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright', 'shift'].includes(k)) { this.keys.add(k); this.auto?.kill(); e.preventDefault(); }
    });
    on(window, 'keyup', (e: KeyboardEvent) => this.keys.delete(e.key.toLowerCase()));
    on(window, 'blur', () => this.keys.clear());

    // drag to look (mouse / touch outside the joystick)
    let look: { id: number; x: number; y: number; moved: number } | null = null;
    on(c, 'pointerdown', (e: PointerEvent) => {
      if (look) return;
      look = { id: e.pointerId, x: e.clientX, y: e.clientY, moved: 0 };
      c.setPointerCapture?.(e.pointerId);
    });
    on(c, 'pointermove', (e: PointerEvent) => {
      if (!look || e.pointerId !== look.id) return;
      const dx = e.clientX - look.x, dy = e.clientY - look.y;
      look.x = e.clientX; look.y = e.clientY; look.moved += Math.abs(dx) + Math.abs(dy);
      const s = (IS_MOBILE ? 0.0052 : 0.0034) * (70 / this.camera.fov);
      this.yaw += dx * s;
      this.pitch = THREE.MathUtils.clamp(this.pitch + dy * s, -1.35, 1.35);
      if (look.moved > 6) this.auto?.kill();
    });
    const up = (e: PointerEvent) => {
      if (!look || e.pointerId !== look.id) return;
      const tap = look.moved < 6;
      look = null;
      if (tap && (IS_MOBILE || e.detail >= 2)) this.tapWalk(e.clientX, e.clientY);   // double-click (desktop) / tap (phone) the floor to walk there
    };
    on(c, 'pointerup', up);
    on(c, 'pointercancel', up);
    on(c, 'wheel', (e: WheelEvent) => {
      this.camera.fov = THREE.MathUtils.clamp(this.camera.fov + e.deltaY * 0.02, 42, 80);
      this.camera.updateProjectionMatrix();
    }, { passive: true });

    // on-screen joystick + hint
    const ui = document.createElement('div');
    ui.className = 'walk-ui';
    ui.innerHTML = `<div class="joy" aria-label="Move"><i></i></div>
      <div class="walk-keys">${IS_MOBILE ? 'Joystick to walk · drag to look · tap the floor to go there' : '<b>W A S D</b> walk · <b>Shift</b> run · drag to look · double-click the floor to go there · scroll to zoom'}</div>`;
    document.body.appendChild(ui);
    this.ui = ui;
    const joy = ui.querySelector('.joy') as HTMLElement, knob = joy.querySelector('i') as HTMLElement;
    let jid: number | null = null;
    const jmove = (e: PointerEvent) => {
      if (e.pointerId !== jid) return;
      const r = joy.getBoundingClientRect();
      const rad = r.width / 2;
      let x = (e.clientX - r.left - rad) / rad, y = (e.clientY - r.top - rad) / rad;
      const l = Math.hypot(x, y);
      if (l > 1) { x /= l; y /= l; }
      this.joy.set(x, y);
      knob.style.transform = `translate(${x * rad * 0.55}px, ${y * rad * 0.55}px)`;
    };
    on(joy, 'pointerdown', (e: PointerEvent) => { e.stopPropagation(); jid = e.pointerId; joy.setPointerCapture(e.pointerId); this.auto?.kill(); jmove(e); });
    on(joy, 'pointermove', jmove);
    const jend = (e: PointerEvent) => { if (e.pointerId !== jid) return; jid = null; this.joy.set(0, 0); knob.style.transform = ''; };
    on(joy, 'pointerup', jend);
    on(joy, 'pointercancel', jend);
    setTimeout(() => ui.querySelector('.walk-keys')?.classList.add('fade'), 7000);
  }

  private tapWalk(cx: number, cy: number) {
    const ndc = new THREE.Vector2((cx / innerWidth) * 2 - 1, -(cy / innerHeight) * 2 + 1);
    this.rcaster.setFromCamera(ndc, this.camera);
    const hit = new THREE.Vector3();
    if (!this.rcaster.ray.intersectPlane(this.floorPlane, hit)) return;
    if (hit.distanceTo(this.pos) > 14) return;
    if (!this.inside(hit.x, hit.z)) return;
    this.walkTo(hit.x, hit.z);
  }

  // ---------------------------------------------------------------- simulation
  private tick(dt: number) {
    if (this.auto?.isActive()) { this.apply(dt); return; }
    let f = 0, s = 0;
    const k = this.keys;
    if (k.has('w') || k.has('arrowup')) f += 1;
    if (k.has('s') || k.has('arrowdown')) f -= 1;
    if (k.has('d')) s += 1;
    if (k.has('a')) s -= 1;
    if (k.has('arrowleft')) this.yaw += 1.8 * dt;
    if (k.has('arrowright')) this.yaw -= 1.8 * dt;
    f += -this.joy.y; s += this.joy.x;
    const mag = Math.min(1, Math.hypot(f, s));
    if (mag > 0.02) {
      const sp = (k.has('shift') ? RUN : SPEED) * mag * dt;
      const a = Math.atan2(s, f);
      const dirx = -Math.sin(this.yaw - a), dirz = -Math.cos(this.yaw - a);
      this.move(dirx * sp, dirz * sp);
      this.walkT += dt * 9 * mag;
    }
    this.apply(dt);
  }

  private inside(x: number, z: number) {
    const by = -z;
    return this.rooms.some((r) => x > r.rect[0] - 0.05 && x < r.rect[1] + 0.05 && by > r.rect[2] - 0.05 && by < r.rect[3] + 0.05);
  }

  /** move with circle-vs-box collision, sliding along walls */
  private move(dx: number, dz: number) {
    const steps = Math.max(1, Math.ceil(Math.hypot(dx, dz) / 0.08));
    for (let i = 0; i < steps; i++) {
      this.pos.x += dx / steps;
      this.resolve();
      this.pos.z += dz / steps;
      this.resolve();
    }
  }

  private resolve() {
    const p = this.pos;
    for (const [x0, x1, z0, z1] of this.boxes) {
      const cx = Math.max(x0, Math.min(p.x, x1)), cz = Math.max(z0, Math.min(p.z, z1));
      const dx = p.x - cx, dz = p.z - cz;
      const d2 = dx * dx + dz * dz;
      if (d2 >= R * R) continue;
      if (d2 > 1e-8) {
        const d = Math.sqrt(d2), push = (R - d) / d;
        p.x += dx * push; p.z += dz * push;
      } else {   // centre inside the box: push out along the shortest axis
        const opts = [[x0 - R - p.x, 0], [x1 + R - p.x, 0], [0, z0 - R - p.z], [0, z1 + R - p.z]];
        opts.sort((a, b) => Math.abs(a[0] + a[1]) - Math.abs(b[0] + b[1]));
        p.x += opts[0][0]; p.z += opts[0][1];
      }
    }
  }

  private apply(_dt: number) {
    const bob = Math.sin(this.walkT) * 0.018;
    this.camera.position.set(this.pos.x, EYE + bob, this.pos.z);
    this.camera.rotation.set(this.pitch, this.yaw, Math.sin(this.walkT * 0.5) * 0.004, 'YXZ');
    this.camera.updateMatrixWorld();
    const by = -this.pos.z;
    const r = this.rooms.find((q) => this.pos.x >= q.rect[0] && this.pos.x <= q.rect[1] && by >= q.rect[2] && by <= q.rect[3]);
    if (r?.id !== this.room?.id) { this.room = r; this.onRoom?.(r); }
  }
}
