import * as T from 'three'
export function turn(c, x, y) {
  c.rotation.y -= x * 0.004
  c.rotation.x = T.MathUtils.clamp(c.rotation.x - y * 0.004, -1.54, 1.54)
}
export function walk(c, keys, step) {
  const k = (a) => Number(keys.has('Key' + a))
  const d = step * (keys.has('ShiftLeft') ? 4 : 1)
  c.position.add(
    new T.Vector3(k('D') - k('A'), k('E') - k('Q'), k('S') - k('W'))
      .multiplyScalar(d)
      .applyAxisAngle(new T.Vector3(0, 1, 0), c.rotation.y),
  )
}
export function level(c) {
  c.rotation.x = 0
  c.rotation.z = 0
}
export function remember(c) {
  return { p: c.position.toArray(), q: c.quaternion.toArray(), f: c.fov }
}
export function recall(c, p) {
  c.position.fromArray(p.p)
  c.quaternion.fromArray(p.q)
  c.fov = p.f
}
export function projectCamera(c, long, samples, day, lamps, exterior) {
  const a = Math.min(3, Math.max(1 / 3, c.aspect))
  return {
    width: 16 * Math.round((long * Math.min(1, a)) / 16),
    height: 16 * Math.round((long * Math.min(1, 1 / a)) / 16),
    samples,
    eye: c.position.toArray(),
    forward: c.getWorldDirection(new T.Vector3()).toArray(),
    right: new T.Vector3(1, 0, 0).applyQuaternion(c.quaternion).toArray(),
    fov: c.fov,
    day,
    lamps,
    exterior,
  }
}
