import { zipSync, strToU8 } from 'three/examples/jsm/libs/fflate.module.js'

export function promptFor(camera) {
  const { width, height, fov, day, lamps } = camera
  const lighting =
    day > 0 && lamps > 0
      ? 'Preserve the existing balance between daylight and fixture light.'
      : day > 0
        ? 'Maintain the existing daylight without switching on fixtures.'
        : lamps > 0
          ? 'Keep the existing artificial lighting without adding daylight.'
          : 'Preserve the existing low light.'
  return [
    'Edit the attached render.png as a faithful on-location architectural photograph of this exact space. Treat it as the sole reference. Return one image only.',
    'Match the full ' +
      width +
      ' × ' +
      height +
      ' px frame, vertical field of view ' +
      Number(fov.toFixed(2)) +
      '°, camera position, lens perspective, vanishing points and crop exactly. No reframing, rotation, perspective correction, expansion or depth blur.',
    'Do not change geometry, ceiling steps, openings, fixture layout, object counts, placement, outlines or visible background. Never add or remove people, furniture, plants, books, decorations or signs.',
    'Leave all book covers, spines, paper edges, logos, artwork and lettering untouched, pixel for pixel, including Korean characters. Never redraw, translate, sharpen or hallucinate text. When in doubt preserve the original region.',
    lighting +
      ' Refine only the existing surfaces and light transport. Preserve the exposure, white balance and light direction. Use soft diffuse bounce, grounded contact shadows, restrained material-specific reflections and smooth highlight roll-off.',
    'Avoid glossy plastic, repetitive procedural patterns, artificial bloom, oversaturation, HDR halos and excessive smoothing. If realism conflicts with fidelity, keep the source unchanged.',
    'Respect each existing finish, scale and grain direction. Refine microtexture only within existing material boundaries.',
  ].join('\n\n')
}
export function pack(png, camera, prompt='', report=null) {
  const bytes = zipSync(
    {
      'render.png': new Uint8Array(png),
      ...(report ? { 'report.json': strToU8(JSON.stringify(report,null,2)) } : {}),
      'camera.json': strToU8(JSON.stringify(camera,null,2)),
      'prompt.txt': strToU8((prompt+'\n'+promptFor(camera)).trim()),
    },
    { level: 0 },
  )
  return new Blob([bytes], { type: 'application/zip' })
}
