import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { Bootstrap, Frame, Point, VehicleRoute } from './types';

const PALETTE = ['#e8eadb','#a9bc97','#c9aa8e','#8eb6b7'];
const VEHICLE_SCALE = 1.5;
// Clear cells around the official depot, in fleet order (row, column offsets).
const DEPOT_PARKING: readonly Point[] = [[0, -3], [1, -1], [-2, 1], [2, 2]];

export class CityScene {
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(37, 1, .1, 220);
  private controls: OrbitControls;
  private terrain: THREE.InstancedMesh | null = null;
  private routeGroup = new THREE.Group();
  private vehicles = new Map<string, { object: THREE.Group; parking: Point; cell: Point }>();
  private depot: Point = [0, 0];
  private rival: THREE.Group;
  private width = 38;
  private grid: number[][] = [];
  private risk: number[][] = [];
  private riskMode = false;
  private animation = 0;
  private resizeObserver: ResizeObserver;
  private pointerStart = { x: 0, y: 0 };
  private raycaster = new THREE.Raycaster();
  private mouse = new THREE.Vector2();
  onCell: ((point: Point, terrain: number, risk: number) => void) | null = null;

  constructor(private host: HTMLElement) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.0;
    this.renderer.setClearColor('#edf0e6', 1);
    this.renderer.domElement.setAttribute('aria-label', 'Interactive 3D official delivery city. Drag to orbit and scroll to zoom.');
    this.host.append(this.renderer.domElement);
    this.scene.fog = new THREE.Fog('#edf0e6', 95, 160);
    this.scene.add(new THREE.HemisphereLight('#ffffff', '#a1b190', 1.8));
    const sun = new THREE.DirectionalLight('#fff5df', 2.0);
    sun.position.set(-22, 38, 18);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    Object.assign(sun.shadow.camera, { left: -30, right: 30, top: 30, bottom: -30, near: .1, far: 100 });
    sun.shadow.bias = -.001;
    this.scene.add(sun);
    const fill = new THREE.DirectionalLight('#d3e4e4', .7);
    fill.position.set(15, 12, -25);
    this.scene.add(fill);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = .07;
    this.controls.maxPolarAngle = Math.PI * .47;
    this.controls.minDistance = 10;
    this.controls.maxDistance = 95;
    this.controls.target.set(0, 0, 0);
    this.scene.add(this.routeGroup);
    this.rival = this.van('#bc604d', true);
    this.scene.add(this.rival);
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.host);
    this.renderer.domElement.addEventListener('pointerdown', e => { this.pointerStart = { x: e.clientX, y: e.clientY }; });
    this.renderer.domElement.addEventListener('pointerup', e => this.pick(e));
    this.resetCamera();
    this.render();
  }

  private material(color: string): THREE.MeshStandardMaterial {
    return new THREE.MeshStandardMaterial({ color, roughness: .84, metalness: .03 });
  }

  private van(color: string, rival = false): THREE.Group {
    const group = new THREE.Group();
    const model = new THREE.Group();
    model.scale.setScalar(VEHICLE_SCALE);
    group.add(model);
    const body = new THREE.Mesh(new THREE.BoxGeometry(.48, .30, .75), this.material(color));
    body.position.y = .29; body.castShadow = true; model.add(body);
    const cab = new THREE.Mesh(new THREE.BoxGeometry(.44, .28, .27), this.material('#f4f2df'));
    cab.position.set(0, .47, -.18); cab.castShadow = true; model.add(cab);
    const glass = new THREE.Mesh(new THREE.BoxGeometry(.37, .12, .015), this.material('#26463e'));
    glass.position.set(0, .49, -.325); model.add(glass);
    const light = new THREE.Mesh(new THREE.BoxGeometry(.31, .03, .02), new THREE.MeshBasicMaterial({ color: '#ffe3a2' }));
    light.position.set(0, .29, -.39); model.add(light);
    for (const x of [-.25, .25]) for (const z of [-.22, .24]) {
      const wheel = new THREE.Mesh(new THREE.CylinderGeometry(.10, .10, .07, 10), this.material('#263a32'));
      wheel.rotation.z = Math.PI / 2; wheel.position.set(x, .14, z); model.add(wheel);
    }
    if (rival) group.add(this.label('RIVAL', '#b85643', 1.05 * VEHICLE_SCALE));
    return group;
  }

  private label(text: string, color: string, y = 1.2): THREE.Sprite {
    const canvas = document.createElement('canvas'); canvas.width = 256; canvas.height = 96;
    const ctx = canvas.getContext('2d')!;
    ctx.fillStyle = 'rgba(255,255,248,.94)';
    ctx.beginPath(); ctx.roundRect(10, 12, 236, 67, 17); ctx.fill();
    ctx.font = '600 30px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = color; ctx.fillText(text, 128, 46);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, depthTest: false }));
    sprite.scale.set(3.6, 1.35, 1); sprite.position.y = y; return sprite;
  }

  private position(point: Point, y = 0): THREE.Vector3 {
    return new THREE.Vector3(point[1] - (this.width - 1) / 2, y, point[0] - (this.grid.length - 1) / 2);
  }

  load(data: Bootstrap): void {
    this.width = data.instance.size; this.grid = data.instance.grid; this.risk = data.risk_grid;
    this.depot = data.instance.start;
    const count = this.grid.length * this.width;
    const slab = new THREE.Mesh(new THREE.BoxGeometry(this.width + 1.4, .55, this.grid.length + 1.4), this.material('#c5cdbb'));
    slab.position.y = -.36; slab.receiveShadow = true; this.scene.add(slab);
    this.terrain = new THREE.InstancedMesh(new THREE.BoxGeometry(.96, .09, .96), this.material('#ffffff'), count);
    this.terrain.receiveShadow = true;
    const wallCount = this.grid.flat().filter(n => n < 0).length;
    const blocks = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), this.material('#ffffff'), wallCount);
    blocks.castShadow = true; blocks.receiveShadow = true;
    const matrix = new THREE.Matrix4(); const rotation = new THREE.Quaternion(); let wall = 0;
    for (let r = 0; r < this.grid.length; r++) for (let c = 0; c < this.width; c++) {
      const value = this.grid[r][c]; const index = r * this.width + c;
      matrix.compose(this.position([r, c]), rotation, new THREE.Vector3(1, 1, 1));
      this.terrain.setMatrixAt(index, matrix);
      this.terrain.setColorAt(index, new THREE.Color(value < 0 ? '#778370' : PALETTE[value]));
      if (value < 0) {
        const height = .5 + ((r * 13 + c * 7) % 9) * .19;
        matrix.compose(this.position([r, c], height / 2 + .06), rotation, new THREE.Vector3(.84, height, .84));
        blocks.setMatrixAt(wall, matrix);
        blocks.setColorAt(wall, new THREE.Color((r+c) % 3 ? '#d7dfce' : '#c0cdb7'));
        wall++;
      }
    }
    this.terrain.instanceMatrix.needsUpdate = true;
    this.terrain.instanceColor!.needsUpdate = true;
    blocks.instanceMatrix.needsUpdate = true; blocks.instanceColor!.needsUpdate = true;
    this.scene.add(this.terrain, blocks);
    const depot = new THREE.Group();
    const hub = new THREE.Mesh(new THREE.BoxGeometry(1.25, .65, 1.25), this.material('#2f6f59'));
    hub.position.y = .38; hub.castShadow = true; depot.add(hub);
    const roof = new THREE.Mesh(new THREE.BoxGeometry(1.45, .10, 1.45), this.material('#edc17b'));
    roof.position.y = .75; depot.add(roof); depot.add(this.label('DEPOT', '#286249', 1.5));
    depot.position.copy(this.position(data.instance.start)); this.scene.add(depot);
    data.instance.stops.forEach((point, index) => {
      const marker = new THREE.Group();
      const cylinder = new THREE.Mesh(new THREE.CylinderGeometry(.23, .29, .22, 24), this.material('#d49b53'));
      cylinder.position.y = .17; marker.add(cylinder);
      const pin = new THREE.Mesh(new THREE.SphereGeometry(.16, 16, 12), new THREE.MeshStandardMaterial({ color: '#f0c97c', emissive: '#b7843d', emissiveIntensity: .3 }));
      pin.position.y = .53; marker.add(pin); marker.add(this.label(`STOP 0${index+1}`, '#8a603a', 1.25));
      marker.position.copy(this.position(point)); this.scene.add(marker);
    });
    data.vehicles.forEach((vehicle, index) => {
      const object = this.van(vehicle.color);
      const [rowOffset, colOffset] = DEPOT_PARKING[index] ?? [0, 0];
      const parking: Point = [this.depot[0] + rowOffset, this.depot[1] + colOffset];
      const label = this.label(vehicle.id, vehicle.color, VEHICLE_SCALE);
      label.scale.multiplyScalar(.5);
      object.position.copy(this.position(parking));
      object.add(label);
      this.vehicles.set(vehicle.id, { object, parking, cell: this.depot });
      this.scene.add(object);
    });
    this.rival.position.copy(this.position(data.instance.rival));
    this.setRoutes(data.routes); this.resize();
  }

  setRoutes(routes: VehicleRoute[]): void {
    this.routeGroup.traverse(object => {
      if (object instanceof THREE.Mesh) { object.geometry.dispose(); (object.material as THREE.Material).dispose(); }
    });
    this.routeGroup.clear();
    routes.forEach((route, index) => {
      if (route.path.length < 2) return;
      const curve = new THREE.CurvePath<THREE.Vector3>();
      for (let i = 1; i < route.path.length; i++) {
        const a = this.position(route.path[i-1], .15 + index * .018);
        const b = this.position(route.path[i], .15 + index * .018);
        if (!a.equals(b)) curve.add(new THREE.LineCurve3(a, b));
      }
      if (!curve.curves.length) return;
      const geometry = new THREE.TubeGeometry(curve, Math.max(30, route.path.length * 3), .08, 5, false);
      const material = new THREE.MeshStandardMaterial({ color: route.color, emissive: route.color, emissiveIntensity: .18, roughness: .5 });
      this.routeGroup.add(new THREE.Mesh(geometry, material));
    });
  }

  setRisk(grid: number[][]): void { this.risk = grid; this.colorTerrain(); }
  toggleRisk(enabled: boolean): void { this.riskMode = enabled; this.colorTerrain(); }
  toggleRoutes(enabled: boolean): void { this.routeGroup.visible = enabled; }
  private colorTerrain(): void {
    if (!this.terrain) return;
    for (let r = 0; r < this.grid.length; r++) for (let c = 0; c < this.width; c++) {
      const terrain = this.grid[r][c];
      const color = terrain < 0 ? new THREE.Color('#778370') : this.riskMode
        ? new THREE.Color('#dce5bd').lerp(new THREE.Color('#c46e4d'), Math.min(1, this.risk[r][c]))
        : new THREE.Color(PALETTE[terrain]);
      this.terrain.setColorAt(r * this.width + c, color);
    }
    this.terrain.instanceColor!.needsUpdate = true;
  }

  frame(frame: Frame): void {
    frame.vehicles.forEach(vehicle => {
      const van = this.vehicles.get(vehicle.id);
      if (!van) return;
      const [row, col] = vehicle.position;
      const parked = row === this.depot[0] && col === this.depot[1];
      const [previousRow, previousCol] = van.cell;
      if (parked) {
        van.object.rotation.y = 0;
      } else if (row !== previousRow || col !== previousCol) {
        van.object.rotation.y = Math.atan2(col - previousCol, row - previousRow);
      }
      van.object.position.copy(this.position(parked ? van.parking : vehicle.position));
      van.cell = vehicle.position;
    });
    this.rival.position.copy(this.position(frame.rival));
  }

  focusVehicle(id: string): void {
    const target = this.vehicles.get(id)?.object.position;
    if (target) {
      const offset = this.camera.position.clone().sub(this.controls.target);
      this.controls.target.copy(target); this.camera.position.copy(target).add(offset); this.controls.update();
    }
  }
  resetCamera(): void { this.camera.position.set(37, 36, 43); this.controls.target.set(0, 0, 0); this.controls.update(); }
  topDown(): void { this.camera.position.set(0, 65, .05); this.controls.target.set(0, 0, 0); this.controls.update(); }
  private resize(): void {
    const rect = this.host.getBoundingClientRect();
    this.camera.aspect = Math.max(1, rect.width) / Math.max(1, rect.height); this.camera.updateProjectionMatrix();
    this.renderer.setSize(Math.max(1, rect.width), Math.max(1, rect.height), false);
  }
  private pick(event: PointerEvent): void {
    if (!this.terrain || Math.hypot(event.clientX-this.pointerStart.x,event.clientY-this.pointerStart.y)>6) return;
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.mouse.set((event.clientX-rect.left)/rect.width*2-1,-(event.clientY-rect.top)/rect.height*2+1);
    this.raycaster.setFromCamera(this.mouse,this.camera);
    const hit=this.raycaster.intersectObject(this.terrain)[0];
    if (hit?.instanceId !== undefined) {
      const row=Math.floor(hit.instanceId/this.width), col=hit.instanceId%this.width;
      this.onCell?.([row,col],this.grid[row][col],this.risk[row]?.[col] ?? 0);
    }
  }
  private render = (): void => {
    this.animation=requestAnimationFrame(this.render); this.controls.update(); this.renderer.render(this.scene,this.camera);
  };
  dispose(): void { cancelAnimationFrame(this.animation); this.resizeObserver.disconnect(); this.controls.dispose(); this.renderer.dispose(); }
}
