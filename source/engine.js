import { pack } from './handoff.js'
let sceneId = ''
import { turn, walk, level, remember, recall, projectCamera } from './camera.js'
import * as T from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
const $ = (id) => document.getElementById(id),
  host = $('host'),
  say = (t) => ($('status').textContent = t)
let r,
  world,
  box,
  focusBox,
  busy = false,
  views = [],
  name = '',
  speed = 1.8
const cam = new T.PerspectiveCamera(56, 1, 0.025, 1500),
  keys = new Set(),
  v = new T.Vector3(),
  ray = new T.Raycaster()
cam.rotation.order = 'YXZ'
let lockedCamera = null
function lockPose(on) {
  keys.clear()
  lockedCamera = on ? cam.clone() : null
  for (const id of ['home', 'all', 'level', 'views', 'fov']) $(id).disabled = on
  $('lockPose').setAttribute('aria-pressed', String(on))
  $('lockPose').textContent = on ? '고정 해제' : '시점 고정'
}
$('lockPose').onclick = () => {
  lockPose(!lockedCamera)
  say(
    lockedCamera
      ? '시점 고정됨 · 이 구도로 렌더링합니다'
      : '고정 해제 · 다시 이동할 수 있습니다',
  )
}
function draw() {
  if (!world) return
  cam.updateProjectionMatrix()
  r.render(world, cam)
}
function resize() {
  if (r) {
    cam.aspect = 1.5
    let n = Math.max(
      1,
      Math.floor(Math.min(host.clientWidth / 3, host.clientHeight / 2)),
    )
    r.setSize(n * 3, n * 2, true)
    draw()
  }
}
new ResizeObserver(resize).observe(host)
function pose(p) {
  recall(cam, p)
  sync()
}
function sync() {
  $('fov').value = cam.fov
  $('deg').textContent = cam.fov + '°'
  draw()
}
function home(full = false) {
  cam.fov = 56
  {
    let target = full ? box : focusBox,
      c = target.getCenter(new T.Vector3()),
      d = target.getSize(new T.Vector3()).length()
    cam.position
      .copy(c)
      .addScaledVector(
        new T.Vector3(0.6, 0.6, 1),
        Math.max(0.1, d * (full ? 1.15 : 0.86)) / Math.min(1, cam.aspect),
      )
    cam.lookAt(c)
  }
  sync()
}

let prev = 0
function tick(t) {
  let dt = Math.min(0.05, (t - prev) / 1000)
  prev = t
  if (!lockedCamera && world && keys.size) {
    walk(cam, keys, dt * speed)
    draw()
  }
  requestAnimationFrame(tick)
}
requestAnimationFrame(tick)
onkeydown = (e) => {
  if (e.target === $('styleText')) return
  if (
    !lockedCamera &&
    !busy &&
    !e.repeat &&
    !e.metaKey &&
    !e.ctrlKey &&
    !e.altKey &&
    /^(Key[WASDEQ]|ShiftLeft)$/.test(e.code)
  )
    keys.add(e.code)
}
onkeyup = (e) => keys.delete(e.code)
onblur = () => keys.clear()
function init() {
  r = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true })
  r.setPixelRatio(Math.min(2, devicePixelRatio))
  let c = r.domElement
  host.prepend(c)
  resize()
  let x, y
  c.onpointerdown = (e) => {
    c.setPointerCapture(e.pointerId)
    x = e.clientX
    y = e.clientY
  }
  c.onpointermove = (e) => {
    if (lockedCamera || !world || !c.hasPointerCapture(e.pointerId)) return
    turn(cam, e.clientX - x, e.clientY - y)
    x = e.clientX
    y = e.clientY
    draw()
  }
  c.onwheel = (e) => {
    if (lockedCamera || !world) return
    e.preventDefault()
    cam.translateZ(T.MathUtils.clamp(e.deltaY, -120, 120) * 0.004 * speed)
    draw()
  }
  c.ondblclick = (e) => {
    if (lockedCamera || !world) return
    ray.setFromCamera(
      {
        x: (2 * e.offsetX) / c.clientWidth - 1,
        y: 1 - (2 * e.offsetY) / c.clientHeight,
      },
      cam,
    )
    let hit = ray.intersectObjects(world.children, true).find((h) => h.face)
    if (!hit) return say('모델 표면을 선택하세요')
    if (e.shiftKey) {
      const down = new T.Raycaster(hit.point, new T.Vector3(0, -1, 0), 2, 6)
      const below = down
        .intersectObjects(world.children, true)
        .find((h) => h.face)
      if (!below)
        return say('바닥을 찾지 못했습니다. 지붕의 다른 곳을 선택하세요.')
      hit = below
    }
    cam.position.copy(hit.point)
    cam.position.y += 1.5
    cam.rotation.x = 0
    draw()
    say('선택한 표면에서 1.5m 위 · Q/E로 높이 조정')
  }
}

function duration(seconds) {
  const n = Math.max(0, Math.round(seconds))
  return n < 60 ? n + '초' : Math.floor(n / 60) + '분 ' + (n % 60) + '초'
}

function track(initial, remote = true) {
  const id = crypto.getRandomValues(new Uint32Array(4)).join('-')
  const started = performance.now()
  let active = true, timer, local = false
  const elapsed = () => duration((performance.now() - started) / 1000)
  function update(label, percent, eta) {
    $('phase').textContent = label
    $('meter').value = percent
    $('percent').textContent = '예상 ' + percent + '%'
    $('estimate').textContent = eta == null ? '남은 시간 계산 중' : '약 ' + duration(eta) + ' 남음'
    $('elapsed').textContent = elapsed() + ' 경과'
  }
  async function poll() {
    if (!active || local) return
    try {
      const res = await fetch(location.href, {
        headers: { 'X-Local': '1', 'X-Progress': id },
        cache: 'no-store', signal: AbortSignal.timeout(3000),
      })
      if (res.ok) {
        const state = await res.json()
        if (active && !local) update(state.label, state.percent, state.eta)
      }
    } catch {
      // A slow status request should never interrupt the actual render.
      if (active && !local) $('estimate').textContent = '진행 상태 확인 중'
    }
    if (active && !local) {
      $('elapsed').textContent = elapsed() + ' 경과'
      timer = setTimeout(poll, 900)
    }
  }
  $('task').hidden = false
  update(initial, 0, null)
  if (remote) timer = setTimeout(poll, 450)
  return {
    id, elapsed,
    finish(label) {
      local = true
      clearTimeout(timer)
      update(label, 99, 1)
    },
    stop() {
      active = false
      clearTimeout(timer)
      $('task').hidden = true
    },
  }
}

async function load(f) {
  if (!f || busy) return
  if (f.size > 512 * 1024 ** 2) return say('512MB 이하 파일을 선택하세요')
  sceneId = ''
  busy = true
  keys.clear()
  $('open').disabled = $('pick').disabled = $('render').disabled = true
  clearDownload()
  const task = track('모델 열기', /\.skp$/i.test(f.name))
  try {
    $('save').disabled = true
    $('bar').hidden = true
    $('welcome').hidden = false
    if (world) {
      world.traverse((o) => {
        if (o.isMesh) {
          o.dispose()
          o.geometry.dispose()
          o.material.map?.dispose()
          o.material.dispose()
        }
      })
      world = null
      r.clear()
    }
    if (!r && !document.createElement('canvas').getContext('webgl2'))
      throw Error(
        'WebGL2를 사용할 수 없습니다. 지원 브라우저와 그래픽 환경을 확인하세요.',
      )
    let data
    if (/\.skp$/i.test(f.name)) {
      if (location.protocol === 'file:')
        throw Error('SKP는 압축을 풀고 FORM 실행로 열어 주세요')

      say('내 컴퓨터에서 3D 변환 중 · ' + f.name)
      const headers = { 'X-Local': '1', 'X-Job': task.id }
      let res = await fetch(location.href, {
        method: 'POST',
        headers,
        body: f,
        signal: AbortSignal.timeout(720000),
      })
      if (!res.ok)
        throw Error(
          res.status === 423 ? '다른 FORM 작업이 진행 중입니다' : res.status === 413
            ? '512MB 이하 파일을 선택하세요'
            : '변환 실패 · SketchUp 버전과 실행 창을 확인하세요',
        )
      sceneId = res.headers.get('X-Scene')
      data = await res.arrayBuffer()
    } else if (/\.glb$/i.test(f.name)) data = await f.arrayBuffer()
    else throw Error('SKP 또는 GLB 파일을 선택하세요')
    task.finish('화면 구성 중')
    say('3D 모델 준비 중…')
    if (!r) init()
    let loader = new GLTFLoader(
      new T.LoadingManager().setURLModifier((url) => {
        if (!/^(blob:|data:)/.test(url))
          throw Error('외부 파일 참조는 지원하지 않아요')
        return url
      }),
    )
    let missing = false
    loader.manager.onError = () => (missing = true)
    let model = (await loader.parseAsync(data, '')).scene
    if (missing) throw Error('텍스처 읽기 실패 · 모델을 확인하세요')
    model.updateMatrixWorld(true)

    let groups = new Map(),
      scene = new T.Scene()
    model.traverse((o) => {
      if (!o.isMesh) return
      if (!o.geometry.boundingBox) o.geometry.computeBoundingBox()
      let key = o.geometry.uuid + o.material.uuid
      if (!groups.has(key)) groups.set(key, [])
      groups.get(key).push(o)
    })
    if (!groups.size) throw Error('표시할 면이 없습니다')
    for (let g of groups.values()) {
      let a = g[0],
        m = new T.InstancedMesh(a.geometry, a.material, g.length)
      g.forEach((o, i) => m.setMatrixAt(i, o.matrixWorld))
      scene.add(m)
    }
    let bounds = new T.Box3().setFromObject(scene)
    scene.background = new T.Color(0xe7e6e2)
    let sun = new T.DirectionalLight(0xfff3dc, 1.8)
    sun.position.set(3, 7, 4)
    scene.add(sun, new T.HemisphereLight(0xffffff, 0xf3eada, 2))
    world?.traverse((o) => {
      if (o.isMesh) {
        o.dispose()
        o.geometry.dispose()
        o.material.map?.dispose()
        o.material.dispose()
      }
    })
    world = scene
    box = bounds
    focusBox = focusBounds(groups, bounds)
    name = f.name
    views = []
    $('views').length = 1
    lockPose(false)
    cam.far = Math.max(1500, box.getSize(v).length() * 10)
    home()
    if (r.getContext().isContextLost() || !r.info.render.calls)
      throw Error('화면 출력 실패 · 전체 보기를 시도하세요')
    $('welcome').hidden = true
    $('bar').hidden = false
    $('render').disabled = !sceneId
    $('save').disabled = false
    say(
      name +
        ' · ' +
        r.info.render.triangles.toLocaleString() +
        '개 삼각형 · 열기 완료 (' + task.elapsed() + ')',
    )
  } catch (e) {
    say(e.message)
  } finally {
    task.stop()
    busy = false
    $('open').disabled = $('pick').disabled = false
  }
}
$('open').onclick = $('pick').onclick = () => $('file').click()
$('file').onchange = (e) => {
  load(e.target.files[0])
  e.target.value = ''
}
ondragover = (e) => e.preventDefault()
ondrop = (e) => {
  e.preventDefault()
  load(e.dataTransfer.files[0])
}
$('home').onclick = () => home()
$('all').onclick = () => home(true)
$('level').onclick = () => {
  level(cam)
  draw()
}
$('fov').oninput = (e) => {
  cam.fov = +e.target.value
  sync()
}
$('pin').onclick = () => {
  views.push(remember(cam))
  $('views').add(new Option('시점 ' + views.length, views.length))
  $('views').value = ''
  say('시점 ' + views.length + ' 저장 · 이 모델을 열어 둔 동안 유지')
}
$('views').onchange = (e) => {
  if (e.target.value) pose(views[+e.target.value - 1])
  e.target.value = ''
}
$('save').onclick = () => {
  try {
    let ratio = cam.aspect
    r.setPixelRatio(1)
    r.setSize(3000, Math.round(3000 / ratio), false)
    draw()
    r.domElement.toBlob((b) => {
      if (!b) return say('PNG 저장 실패')
      let a = document.createElement('a')
      a.download = name + '-view.png'
      a.href = URL.createObjectURL(b)
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 30000)
    })
  } finally {
    r.setPixelRatio(Math.min(2, devicePixelRatio))
    resize()
  }
}
say(
  location.protocol === 'file:'
    ? 'GLB 전용 · SKP는 Start 파일로 실행하세요'
    : 'SKP · GLB 열기 가능',
)
function clearDownload() {
  const a = $('again')
  if (a.hasAttribute('href')) URL.revokeObjectURL(a.href)
  a.removeAttribute('href')
  a.hidden = true
}
const photoMode = () => $('quality').value.endsWith(',photo')
function syncPhotoControls() {
  if (photoMode()) $('ai').checked = true
  $('ai').disabled = photoMode()
}
$('quality').onchange = syncPhotoControls
if (location.hash === '#studio-ai') {
  $('quality').value = '3840,32,photo'
}
syncPhotoControls()
$('render').onclick = async () => {
  if (busy || !sceneId || !world) return
  const [long, samples] = $('quality').value.split(',').map(Number)
  const camera = projectCamera(
    lockedCamera || cam,
    long,
    samples,
    0.8,
    1,
    false,
  )

  if ($('quality').value.endsWith(',cycles')) camera.engine='cycles'
  const [day, lamps, ev] = {day:[.85,.82,0],soft:[.52,.72,.2],evening:[.12,1.08,-.35]}[$('light').value]
  Object.assign(camera,{day,lamps,ev})
  const photoAI = photoMode()
  const ai = photoAI || $('ai').checked
  const prompt=$('styleText').value.trim()
  if (ai) camera.engine='cycles'
  const locked = !!lockedCamera
  lockPose(true)
  for (const id of ['lockPose', 'open', 'quality', 'render','light','ai','styleText'])
    $(id).disabled = true
  busy = true
  const task = track('렌더 준비')
  say('이 창을 열어 두세요. 완료되면 ZIP 파일이 저장됩니다.')
  try {
    const res = await fetch(location.href, {
      method: 'POST',
      headers: { 'X-Local': '1', 'X-Frame': sceneId, 'X-Job': task.id, 'X-With-Report': '1' },
      body: JSON.stringify({...camera,ai,photoAI,prompt}),
      signal: AbortSignal.timeout(photoAI ? 39000000 : 1900000),
    })
    if (!res.ok)
      throw Error(
        res.status === 423 ? '다른 FORM 작업이 진행 중입니다. 완료 후 다시 시도하세요.' : res.status === 409
          ? '모델을 다시 열어 주세요'
          : ai ? 'Blender 5.2와 로컬 AI 환경을 확인하거나 로컬 AI를 끄고 다시 시도하세요.' : '렌더 실패 · Blender 5.2 설치, 모델 크기와 재질을 확인하세요',
      )
    task.finish('ZIP 저장 준비')
    const payload = new Uint8Array(await res.arrayBuffer())
    const offset = Number(res.headers.get('X-Report-Length'))
    const report = offset ? JSON.parse(new TextDecoder().decode(payload.subarray(0,offset))) : null
    if (ai && (report?.verification?.projection !== 'PASS' ||
        report?.verification?.pixel_locks !== 'PASS' || report?.verification?.contour_limit !== 'PASS'))
      throw Error('원본 보존 검사를 확인할 수 없어 결과를 저장하지 않았습니다.')
    const zip = pack(payload.subarray(offset), camera, prompt, report)
    clearDownload()
    const a = $('again')
    a.href = URL.createObjectURL(zip)
    a.hidden = false
    a.click()
    const preserved = Number(res.headers.get('X-Original-Tiles'))
    const ceiling = res.headers.get('X-Interior-Ceiling') ? '실내 천장 적용 · ' : ''
    const summary = ceiling + (res.headers.get('X-Reused') ? '직전 결과 재사용' : '렌더 완료') + ' · ' + task.elapsed() + ' · '
    if (res.headers.get('X-AI-Changes') === '0')
      say(summary + 'AI 변경 없이 원본 물리 렌더를 ZIP으로 저장했습니다')
    else if (preserved)
      say(summary + 'AI 결과가 단색인 ' + preserved + '개 구역은 원본 렌더를 유지했습니다')
    else say(summary + 'ZIP에서 render.png와 prompt.txt를 확인하세요')
  } catch (err) {
    say(err.message)
  } finally {
    task.stop()
    busy = false
    for (const id of ['lockPose', 'open', 'quality', 'render','light','ai','styleText'])
      $(id).disabled = false
    syncPhotoControls()
    lockPose(locked)
  }
}
// Estimate the main occupied volume without deleting distant components.
// Sample world-space vertices with a fixed total budget.
function focusBounds(groups, bounds) {
  const samples = [[], [], []],
    point = new T.Vector3()
  let count = 0
  for (const g of groups.values())
    count += g.length * g[0].geometry.attributes.position.count
  const step = Math.max(1, Math.ceil(count / 60000))
  let offset = 0
  for (const g of groups.values())
    for (const object of g) {
      const a = object.geometry.attributes.position
      for (; offset < a.count; offset += step) {
        point.fromBufferAttribute(a, offset).applyMatrix4(object.matrixWorld)
        samples[0].push(point.x)
        samples[1].push(point.y)
        samples[2].push(point.z)
      }
      offset -= a.count
    }
  if (samples[0].length < 100) return bounds
  const focus = bounds.clone()
  samples.forEach((values, i) => {
    values.sort((a, b) => a - b)
    const lo = values[Math.floor(values.length * 0.06)],
      hi = values[Math.floor(values.length * 0.94)]
    focus.min.setComponent(i, lo)
    focus.max.setComponent(i, hi)
  })
  const d = focus.getSize(new T.Vector3()).length()
  if (d < 0.01 || d * 1.8 >= bounds.getSize(new T.Vector3()).length())
    return bounds
  return focus.expandByScalar(0.08 * d).intersect(bounds)
}
