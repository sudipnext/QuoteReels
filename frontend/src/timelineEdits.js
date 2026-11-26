import { clamp, DEFAULT_FRAME, updateTimeline } from './studio.js'

export const MIN_CLIP = 0.25

export function frameTime(time, fps) {
  return Math.round(time * fps) / fps
}

function ownsCaption(layer, id) {
  return layer.scene_id === id || (!layer.scene_id && layer.id === `overlay_${id}`)
}

function subclip(scene, from, to, id) {
  const delay = scene.audio_delay_sec || 0
  const speech = scene.tts_duration_sec || Math.max(0, scene.duration_sec - delay)
  const audioFrom = Math.max(0, from - delay)
  const audioTo = Math.min(speech, Math.max(0, to - delay))
  const includesSpeech = scene.audio_file && audioTo > audioFrom + 0.001
  const videoFrom = (scene.trim_start_sec || 0) + from
  return {
    ...scene,
    id,
    start_sec: scene.start_sec,
    duration_sec: to - from,
    trim_start_sec: scene.video_file ? videoFrom % (scene.video_duration_sec || Infinity) : 0,
    audio_file: includesSpeech ? scene.audio_file : null,
    audio_offset_sec: includesSpeech ? (scene.audio_offset_sec || 0) + audioFrom : null,
    audio_delay_sec: includesSpeech ? clamp(delay - from, 0, to - from) : 0,
    tts_duration_sec: includesSpeech ? audioTo - audioFrom : 0,
    voiceover: scene.audio_file && !includesSpeech ? '' : scene.voiceover,
  }
}

function editClip(project, id, ranges) {
  const original = project.scenes.find((scene) => scene.id === id)
  if (!original) return project
  const parts = ranges.map(({ from, to, id: partId }) => subclip(original, from, to, partId))
  const originalIndex = project.scenes.indexOf(original)
  const otherScenes = project.scenes.filter((scene) => scene.id !== id)
  const sceneOrder = [...otherScenes.slice(0, originalIndex), ...parts, ...otherScenes.slice(originalIndex)]
  const captions = project.textLayers.flatMap((layer) => {
    if (!ownsCaption(layer, id)) return [layer]
    const localStart = layer.start - original.start_sec
    const localEnd = layer.end - original.start_sec
    return ranges.flatMap(({ from, to, id: partId }) => {
      const start = Math.max(from, localStart)
      const end = Math.min(to, localEnd)
      if (end <= start + 0.01) return []
      return [{
        ...layer, id: partId === id ? layer.id : `${layer.id}_${partId}`, scene_id: partId,
        start: original.start_sec + start - from, end: original.start_sec + end - from,
      }]
    })
  })
  return updateTimeline({ ...project, scenes: [...otherScenes, ...parts], textLayers: captions }, sceneOrder)
}

export function splitScene(project, scene, at, newId) {
  return editClip(project, scene.id, [
    { from: 0, to: at, id: scene.id },
    { from: at, to: scene.duration_sec, id: newId },
  ])
}

export function trimScene(project, scene, from, to) {
  return editClip(project, scene.id, [{ from, to, id: scene.id }])
}

export function duplicateScene(project, scene, newId) {
  const next = { ...scene, id: newId }
  const captions = project.textLayers
    .filter((layer) => ownsCaption(layer, scene.id))
    .map((layer) => ({ ...layer, id: `${layer.id}_${newId}`, scene_id: newId }))
  const index = project.scenes.indexOf(scene) + 1
  const scenes = [...project.scenes.slice(0, index), next, ...project.scenes.slice(index)]
  return updateTimeline({
    ...project, scenes: [...project.scenes, next], textLayers: [...project.textLayers, ...captions],
  }, scenes)
}

export function insertClip(project, footage, name, id, afterId) {
  const after = project.scenes.findIndex((scene) => scene.id === afterId)
  const index = after >= 0 ? after + 1 : project.scenes.length
  const scene = {
    id, visual_keywords: name, transition: 'cut', framing: DEFAULT_FRAME,
    duration_sec: clamp(footage.video_duration_sec, MIN_CLIP, 240), ...footage,
  }
  return updateTimeline(project, [...project.scenes.slice(0, index), scene, ...project.scenes.slice(index)])
}
