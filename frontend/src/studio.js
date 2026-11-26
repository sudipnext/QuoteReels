export const API = import.meta.env?.VITE_API_URL || ''
const STUDIO = `${API}/api/v1/studio`

export const RATIOS = {
  vertical: { label: '9:16', name: 'Vertical', width: 1080, height: 1920 },
  square: { label: '1:1', name: 'Square', width: 1080, height: 1080 },
  landscape: { label: '16:9', name: 'Landscape', width: 1920, height: 1080 },
}

export const DEFAULT_FRAME = { mode: 'fill', x: 0.5, y: 0.5, zoom: 1 }
export const SOURCE_NAMES = { pexels: 'Pexels', pixabay: 'Pixabay', coverr: 'Coverr' }
export const clamp = (value, min, max) => Math.min(max, Math.max(min, value))

export async function request(path, options = {}) {
  let response
  try {
    response = await fetch(`${STUDIO}${path}`, options)
  } catch {
    throw new Error('The studio server is unreachable. Check that the backend is running.')
  }
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) {
    const message = typeof payload.detail === 'string' ? payload.detail : payload.detail?.[0]?.msg
    throw new Error(message || 'The request failed. Please try again.')
  }
  return payload
}

export const json = (data, method = 'POST') => ({
  method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
})

export const mediaUrl = (project, file) =>
  project && file ? `${STUDIO}/file/${project.id}/${encodeURIComponent(file)}` : ''

export const posterUrl = (project, scene) =>
  mediaUrl(project, scene?.video_file?.replace(/\.[^.]+$/, '.jpg'))

export function clock(value) {
  const seconds = Math.max(0, Math.floor(value || 0))
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`
}

export function resolveFormat(project) {
  if (project.width === project.height) return 'square'
  return project.width < project.height ? 'vertical' : 'landscape'
}

export function updateFormat(project, format) {
  const { width, height } = RATIOS[format]
  const scale = Math.min(width / project.width, height / project.height)
  return {
    ...project, width, height,
    textLayers: project.textLayers.map((layer) => ({
      ...layer,
      x: layer.x * width / project.width,
      y: layer.y * height / project.height,
      width: layer.width * width / project.width,
      fontSize: Math.max(10, Math.round(layer.fontSize * scale)),
      strokeWidth: Math.max(1, Math.round(layer.strokeWidth * scale)),
    })),
  }
}

export function updateTimeline(project, scenes) {
  const previous = new Map(project.scenes.map((scene) => [scene.id, scene]))
  let cursor = 0
  const updated = scenes.map((scene) => {
    const next = { ...scene, start_sec: cursor }
    cursor += scene.duration_sec
    return next
  })
  const current = new Map(updated.map((scene) => [scene.id, scene]))
  const textLayers = project.textLayers.flatMap((layer) => {
    const sceneId = layer.scene_id || (layer.id.startsWith('overlay_') ? layer.id.slice(8) : null)
    if (!sceneId || !previous.has(sceneId)) return [layer]
    const next = current.get(sceneId)
    if (!next) return []
    const old = previous.get(sceneId)
    const localStart = Math.max(0, layer.start - old.start_sec)
    const localEnd = !layer.scene_id && layer.start <= old.start_sec + 0.01 && layer.end >= old.start_sec + old.duration_sec - 0.01
      ? next.duration_sec
      : layer.end - old.start_sec
    return [{ ...layer, scene_id: sceneId, start: next.start_sec + localStart, end: next.start_sec + localEnd }]
  })
  return { ...project, scenes: updated, textLayers }
}
