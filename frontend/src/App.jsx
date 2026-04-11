import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Stage, Layer, Text, Group, Transformer } from 'react-konva'
import './App.css'

const API = import.meta.env.VITE_API_URL || ''
const STUDIO_API = `${API}/api/v1/studio`

const CANVAS_W = 360
const CANVAS_H = 640
const CANON_W = 1080
const CANON_H = 1920
const S = CANVAS_W / CANON_W

const JOB_STEPS = [
  'Shaping script & scene beats',
  'Synthesizing voiceover',
  'Pulling stock footage',
  'Stitching project & overlays',
]

/** Matches ``KittenML/kitten-tts-mini-0.8`` built-ins; health API may override order. */
const KITTEN_VOICES_DEFAULT = [
  'Bella',
  'Bruno',
  'Hugo',
  'Jasper',
  'Kiki',
  'Leo',
  'Luna',
  'Rosie',
]

/** Aligned with backend ``KITTEN_MODEL_OPTIONS``; ``/studio/health`` may override. */
const KITTEN_MODELS_DEFAULT = [
  { id: 'KittenML/kitten-tts-mini-0.8', label: 'Mini (~80M) — best quality' },
  { id: 'KittenML/kitten-tts-micro-0.8', label: 'Micro (~40M)' },
  { id: 'KittenML/kitten-tts-nano-0.8-fp32', label: 'Nano FP32 (~15M)' },
  { id: 'KittenML/kitten-tts-nano-0.8-int8', label: 'Nano int8 (~25 MB) — may be unstable' },
]

function fileUrl(projectId, filename) {
  if (!projectId || !filename) return ''
  return `${STUDIO_API}/file/${projectId}/${encodeURIComponent(filename)}`
}

/** Scene stock + TTS + optional music paths we mirror into browser blob URLs for smooth editing. */
function collectStudioMediaFiles(p) {
  if (!p?.id) return []
  const names = new Set()
  for (const s of p.scenes || []) {
    if (s.video_file) names.add(s.video_file)
    if (s.audio_file) names.add(s.audio_file)
  }
  if (p.audio?.music_file) names.add(p.audio.music_file)
  return [...names]
}

function studioMediaCacheKey(p) {
  if (!p?.id) return ''
  const files = collectStudioMediaFiles(p).sort().join('|')
  return `${p.id}|${files}`
}

/** HTMLMediaElement.volume must stay in [0, 1] or browsers throw IndexSizeError. */
function clampUnitVolume(v) {
  const n = Number(v)
  if (!Number.isFinite(n)) return 1
  return Math.min(1, Math.max(0, n))
}

function safeMediaDuration(el) {
  const d = el?.duration
  if (!Number.isFinite(d) || d <= 0) return null
  return d
}

function safeSetCurrentTime(el, t) {
  if (!el) return
  const d = safeMediaDuration(el)
  let x = Number(t)
  if (!Number.isFinite(x)) return
  if (d != null) x = Math.min(Math.max(0, x), Math.max(0, d - 0.04))
  else x = Math.max(0, x)
  try {
    el.currentTime = x
  } catch {
    /* seek may fail before metadata */
  }
}

function totalDuration(project) {
  if (!project?.scenes?.length) return 0
  return project.scenes.reduce((a, s) => a + (Number(s.duration_sec) || 0), 0)
}

function sceneIndexAtTime(project, t) {
  let acc = 0
  for (let i = 0; i < project.scenes.length; i++) {
    const d = Number(project.scenes[i].duration_sec) || 0
    if (t < acc + d) return { index: i, start: acc, localT: t - acc }
    acc += d
  }
  const last = project.scenes.length - 1
  return {
    index: Math.max(0, last),
    start: acc - (Number(project.scenes[last]?.duration_sec) || 0),
    localT: Number(project.scenes[last]?.duration_sec) || 0,
  }
}

function syncTimelineFromScenes(project) {
  let t = 0
  const scenes = project.scenes.map((s) => {
    const d = Math.max(0.45, Number(s.duration_sec) || 4)
    const next = { ...s, start_sec: t, duration_sec: d }
    t += d
    return next
  })
  const textLayers = project.textLayers.map((L) => {
    const sceneId = L.id.startsWith('overlay_') ? L.id.slice('overlay_'.length) : null
    const scene = sceneId ? scenes.find((x) => x.id === sceneId) : null
    if (!scene) return L
    return {
      ...L,
      start: scene.start_sec,
      end: scene.start_sec + scene.duration_sec,
    }
  })
  return { ...project, scenes, textLayers }
}

function previewTextMotion(L, playhead) {
  const start = L.start || 0
  const end = L.end || start + 1
  const local = playhead - start
  const left = end - playhead
  const anim = L.animation || 'fade'
  let opacity = 1
  let scale = 1
  let yOff = 0
  const fadeIn = 0.38
  const fadeOut = 0.42
  if (anim === 'fade') {
    opacity = Math.max(0, Math.min(1, local / fadeIn, left / fadeOut))
  } else if (anim === 'slide') {
    const p = Math.min(1, local / 0.55)
    const ease = 1 - (1 - p) ** 3
    yOff = (1 - ease) * 56
    opacity = Math.max(0, Math.min(1, local / 0.18, left / fadeOut))
  } else if (anim === 'pop') {
    const p = Math.min(1, local / 0.32)
    scale = 0.78 + 0.22 * Math.sin((p * Math.PI) / 2)
    opacity = Math.max(0, Math.min(1, local / 0.14, left / fadeOut))
  }
  return { opacity, scale, yOff }
}

export default function App() {
  const [prompt, setPrompt] = useState(
    'A 20-second reel about building a morning routine that actually sticks.',
  )
  const [tone, setTone] = useState('motivational')
  const [voiceStyle, setVoiceStyle] = useState('calm')
  /** kitten: local Kitten first, Edge on failure; edge: Edge only */
  const [ttsProvider, setTtsProvider] = useState('kitten')
  const [kittenAvailable, setKittenAvailable] = useState(null)
  const [kittenVoices, setKittenVoices] = useState(KITTEN_VOICES_DEFAULT)
  const [kittenVoice, setKittenVoice] = useState('Jasper')
  const [kittenModels, setKittenModels] = useState(KITTEN_MODELS_DEFAULT)
  const [kittenModel, setKittenModel] = useState(KITTEN_MODELS_DEFAULT[0].id)
  const [stock, setStock] = useState('pexels')
  const [targetDurationSec, setTargetDurationSec] = useState(28)
  const [loading, setLoading] = useState(false)
  const [loadingMode, setLoadingMode] = useState('idle')
  const [jobPhase, setJobPhase] = useState(0)
  const [jobProgress, setJobProgress] = useState(0)
  const [err, setErr] = useState('')
  const [project, setProject] = useState(null)
  const [selectedId, setSelectedId] = useState(null)
  const [playhead, setPlayhead] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [exportLink, setExportLink] = useState('')
  const [audioMuted, setAudioMuted] = useState(false)
  const [musicMetaLoaded, setMusicMetaLoaded] = useState(false)
  /** filename → blob: URL (revoked when project/media set changes) */
  const [localMediaUrls, setLocalMediaUrls] = useState({})

  const videoRef = useRef(null)
  const voiceRef = useRef(null)
  const musicRef = useRef(null)
  const localTRef = useRef(0)
  const playheadRef = useRef(0)
  const totalRef = useRef(0)
  const playingRef = useRef(false)
  const prevSceneIdxRef = useRef(0)
  const lastPlayheadUiMs = useRef(0)
  const stageRef = useRef(null)
  const layerRef = useRef(null)
  const trRef = useRef(null)

  const total = useMemo(() => totalDuration(project), [project])
  const { index: sceneIndex, localT } = useMemo(
    () => (project ? sceneIndexAtTime(project, playhead) : { index: 0, localT: 0 }),
    [project, playhead],
  )

  const scene = project?.scenes?.[sceneIndex]

  useEffect(() => {
    localTRef.current = localT
  }, [localT])

  useEffect(() => {
    playheadRef.current = playhead
  }, [playhead])

  useEffect(() => {
    totalRef.current = total
  }, [total])

  useEffect(() => {
    playingRef.current = playing
  }, [playing])

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const res = await fetch(`${STUDIO_API}/health`)
        const data = await res.json().catch(() => ({}))
        if (!cancelled) {
          setKittenAvailable(Boolean(data.kitten_available))
          if (Array.isArray(data.kitten_voices) && data.kitten_voices.length) {
            setKittenVoices(data.kitten_voices)
          }
          if (Array.isArray(data.kitten_models) && data.kitten_models.length) {
            const normalized = data.kitten_models
              .filter((c) => c && typeof c.id === 'string')
              .map((c) => ({
                id: c.id,
                label: typeof c.label === 'string' && c.label.trim() ? c.label : c.id,
              }))
            if (normalized.length) setKittenModels(normalized)
          }
        }
      } catch {
        if (!cancelled) setKittenAvailable(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!kittenVoices.includes(kittenVoice)) {
      setKittenVoice(kittenVoices[0] || 'Jasper')
    }
  }, [kittenVoices, kittenVoice])

  useEffect(() => {
    const ids = kittenModels.map((m) => m.id)
    if (!ids.includes(kittenModel)) {
      setKittenModel(ids[0] || KITTEN_MODELS_DEFAULT[0].id)
    }
  }, [kittenModels, kittenModel])

  const studioMediaKey = useMemo(() => studioMediaCacheKey(project), [project])

  const projectKittenModelLabel = useMemo(() => {
    const id = project?.kitten_model
    if (!id) return null
    return kittenModels.find((m) => m.id === id)?.label ?? id
  }, [project?.kitten_model, kittenModels])

  useEffect(() => {
    if (!studioMediaKey) {
      setLocalMediaUrls((prev) => {
        Object.values(prev).forEach((u) => URL.revokeObjectURL(u))
        return {}
      })
      return undefined
    }
    const bar = studioMediaKey.indexOf('|')
    const pid = bar === -1 ? studioMediaKey : studioMediaKey.slice(0, bar)
    const files =
      bar === -1 ? [] : studioMediaKey.slice(bar + 1).split('|').filter(Boolean)
    let cancelled = false

    ;(async () => {
      const next = {}
      await Promise.all(
        files.map(async (name) => {
          try {
            const res = await fetch(fileUrl(pid, name))
            if (!res.ok) return
            const blob = await res.blob()
            if (cancelled) return
            next[name] = URL.createObjectURL(blob)
          } catch {
            /* ignore */
          }
        }),
      )
      if (cancelled) {
        Object.values(next).forEach((u) => URL.revokeObjectURL(u))
        return
      }
      setLocalMediaUrls((prev) => {
        Object.values(prev).forEach((u) => URL.revokeObjectURL(u))
        return next
      })
    })()

    return () => {
      cancelled = true
    }
  }, [studioMediaKey])

  const videoSrc = useMemo(() => {
    if (!project?.id || !scene?.video_file) return ''
    return localMediaUrls[scene.video_file] || fileUrl(project.id, scene.video_file)
  }, [project?.id, scene?.video_file, localMediaUrls])

  const voiceSrc = useMemo(() => {
    if (!project?.id || !scene?.audio_file) return ''
    return localMediaUrls[scene.audio_file] || fileUrl(project.id, scene.audio_file)
  }, [project?.id, scene?.audio_file, localMediaUrls])

  const musicSrc = useMemo(() => {
    if (!project?.id || !project.audio?.music_file) return ''
    const n = project.audio.music_file
    return localMediaUrls[n] || fileUrl(project.id, n)
  }, [project?.id, project?.audio?.music_file, localMediaUrls])

  const mediaPrefetchPending = useMemo(() => {
    if (!project) return false
    const files = collectStudioMediaFiles(project)
    return files.length > 0 && files.some((n) => !localMediaUrls[n])
  }, [project, localMediaUrls])

  const visibleLayers = useMemo(() => {
    if (!project?.textLayers) return []
    return project.textLayers.filter(
      (L) => playhead >= (L.start || 0) && playhead < (L.end || 0),
    )
  }, [project, playhead])

  useEffect(() => {
    if (!loading) {
      setJobProgress(100)
      return undefined
    }
    if (loadingMode === 'upload') {
      setJobProgress(55)
      setJobPhase(0)
      return undefined
    }
    if (loadingMode === 'export') {
      setJobPhase(3)
      setJobProgress(8)
      const id = window.setInterval(() => {
        setJobProgress((x) => {
          if (x >= 98) return x
          return Math.min(98, x + 1.1 + Math.random() * 0.6)
        })
      }, 2200)
      return () => window.clearInterval(id)
    }
    setJobProgress(6)
    setJobPhase(0)
    const id = window.setInterval(() => {
      setJobPhase((p) => Math.min(JOB_STEPS.length - 1, p + 1))
      setJobProgress((x) => Math.min(90, x + 5 + Math.random() * 4))
    }, 1700)
    return () => window.clearInterval(id)
  }, [loading, loadingMode])

  useEffect(() => {
    const v = videoRef.current
    if (!v || !videoSrc) return
    v.src = videoSrc
    v.load()
  }, [videoSrc])

  useEffect(() => {
    const v = videoRef.current
    if (!v) return
    if (playingRef.current) return
    safeSetCurrentTime(v, localT)
  }, [localT, sceneIndex, playing])

  useEffect(() => {
    const vo = voiceRef.current
    if (!vo || !voiceSrc) return
    if (vo.getAttribute('data-src') !== voiceSrc) {
      vo.setAttribute('data-src', voiceSrc)
      vo.src = voiceSrc
      vo.load()
    }
  }, [voiceSrc])

  useEffect(() => {
    const m = musicRef.current
    if (!m || !musicSrc) {
      setMusicMetaLoaded(false)
      return
    }
    if (m.getAttribute('data-src') !== musicSrc) {
      m.setAttribute('data-src', musicSrc)
      m.src = musicSrc
      m.load()
      setMusicMetaLoaded(false)
    }
  }, [musicSrc])

  useEffect(() => {
    const vo = voiceRef.current
    if (!vo || !voiceSrc) return
    if (playingRef.current) return
    safeSetCurrentTime(vo, localT)
  }, [localT, voiceSrc, sceneIndex, playing])

  useEffect(() => {
    const m = musicRef.current
    if (!m || !musicSrc || !musicMetaLoaded) return
    if (playingRef.current) return
    const dur = safeMediaDuration(m)
    if (!dur || dur <= 0.1) return
    const t =
      total > 0.1 && dur + 0.05 < total
        ? playhead % dur
        : Math.min(playhead, dur - 0.04)
    if (!Number.isFinite(t)) return
    try {
      if (Math.abs(m.currentTime - t) > 0.14) safeSetCurrentTime(m, t)
    } catch {
      /* ignore */
    }
  }, [playhead, musicSrc, musicMetaLoaded, total, playing])

  useEffect(() => {
    const v = videoRef.current
    const vo = voiceRef.current
    const mu = musicRef.current
    if (!v) return
    const vv = clampUnitVolume(project?.audio?.voiceVolume ?? 1)
    const mv = clampUnitVolume(project?.audio?.musicVolume ?? 0.18)
    v.muted = true
    if (vo) {
      vo.muted = audioMuted
      vo.volume = vv
    }
    if (mu) {
      mu.muted = audioMuted
      mu.volume = mv
    }
  }, [audioMuted, project?.audio?.voiceVolume, project?.audio?.musicVolume])

  useEffect(() => {
    const v = videoRef.current
    const vo = voiceRef.current
    const mu = musicRef.current
    if (!v) return
    let cancelled = false
    const tick = async () => {
      if (!playing) {
        v.pause()
        vo?.pause()
        mu?.pause()
        return
      }
      // Stock preview video: stay paused and drive currentTime from the timeline RAF loop only.
      // Calling play() here fights manual seeks and causes visible stutter.
      v.pause()
      if (cancelled) return
      if (vo && voiceSrc) {
        try {
          await vo.play()
        } catch {
          /* ignore */
        }
      }
      if (cancelled) return
      if (mu && musicSrc) {
        try {
          await mu.play()
        } catch {
          /* ignore */
        }
      }
    }
    tick()
    return () => {
      cancelled = true
    }
  }, [playing, videoSrc, voiceSrc, musicSrc, audioMuted])

  useEffect(() => {
    if (!playing || !project) return
    let raf
    let last = performance.now()
    lastPlayheadUiMs.current = last
    prevSceneIdxRef.current = sceneIndexAtTime(project, playheadRef.current).index
    const tick = (now) => {
      const dt = (now - last) / 1000
      last = now
      let t = playheadRef.current + dt
      const totalT = totalRef.current
      if (totalT <= 0.01) {
        raf = requestAnimationFrame(tick)
        return
      }
      if (t >= totalT) {
        playheadRef.current = 0
        setPlaying(false)
        setPlayhead(0)
        return
      }
      playheadRef.current = t
      const { index: si, localT: lt } = sceneIndexAtTime(project, t)
      const sceneChanged = si !== prevSceneIdxRef.current
      const v = videoRef.current
      if (v) {
        const d = safeMediaDuration(v)
        if (d != null && Math.abs(v.currentTime - lt) > 0.045) safeSetCurrentTime(v, lt)
      }
      const vo = voiceRef.current
      if (vo && vo.src) {
        const vd = safeMediaDuration(vo)
        // Loose sync: constant micro-seeks on <audio> cause crackle in many browsers.
        if (sceneChanged) safeSetCurrentTime(vo, lt)
        else if (vd != null && Math.abs(vo.currentTime - lt) > 0.42) safeSetCurrentTime(vo, lt)
      }
      const mu = musicRef.current
      if (mu && musicSrc && musicMetaLoaded) {
        const md = safeMediaDuration(mu)
        if (md != null && md > 0.1) {
          const target =
            totalT > 0.1 && md + 0.05 < totalT
              ? t % md
              : Math.min(t, md - 0.04)
          if (Number.isFinite(target) && Math.abs(mu.currentTime - target) > 0.5) {
            safeSetCurrentTime(mu, target)
          }
        }
      }
      if (sceneChanged) prevSceneIdxRef.current = si
      const uiGap = now - lastPlayheadUiMs.current
      if (sceneChanged || uiGap >= 140) {
        lastPlayheadUiMs.current = now
        setPlayhead(t)
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [playing, total, project, musicSrc, musicMetaLoaded])

  useEffect(() => {
    const layer = layerRef.current
    const tr = trRef.current
    if (!layer || !tr) return
    const node = selectedId ? layer.findOne((n) => n.name() === selectedId) : null
    tr.nodes(node ? [node] : [])
    layer.batchDraw()
  }, [selectedId, project, playhead, visibleLayers])

  useEffect(() => {
    if (!project?.id) return
    setPlaying(false)
    setPlayhead(0)
    setExportLink('')
  }, [project?.id])

  const generate = async () => {
    setErr('')
    setLoading(true)
    setLoadingMode('generate')
    setExportLink('')
    try {
      const res = await fetch(`${STUDIO_API}/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt,
          tone,
          voice_style: voiceStyle,
          tts_provider: ttsProvider,
          kitten_voice: kittenVoice,
          kitten_model: kittenModel,
          stock_provider: stock,
          target_duration_sec: Number(targetDurationSec) || undefined,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || res.statusText)
      setProject(data.project)
      setSelectedId(data.project?.textLayers?.[0]?.id || null)
      setPlayhead(0)
    } catch (e) {
      setErr(String(e.message || e))
    } finally {
      setLoading(false)
      setLoadingMode('idle')
    }
  }

  const persist = async () => {
    if (!project) return
    setErr('')
    try {
      const res = await fetch(`${STUDIO_API}/project/${project.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(project),
      })
      if (!res.ok) {
        const data = await res.json()
        throw new Error(data.detail || 'Save failed')
      }
    } catch (e) {
      setErr(String(e.message || e))
    }
  }

  const exportVideo = async () => {
    if (!project) return
    setErr('')
    setLoading(true)
    setLoadingMode('export')
    setExportLink('')
    try {
      await persist()
      const res = await fetch(`${STUDIO_API}/export`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Export failed')
      setJobProgress(100)
      setExportLink(`${API}${data.download_url}`)
    } catch (e) {
      setErr(String(e.message || e))
    } finally {
      setLoading(false)
      setLoadingMode('idle')
    }
  }

  const updateLayer = useCallback((id, patch) => {
    setProject((p) => {
      if (!p) return p
      const textLayers = p.textLayers.map((L) => (L.id === id ? { ...L, ...patch } : L))
      return { ...p, textLayers }
    })
  }, [])

  const updateAudio = useCallback((patch) => {
    setProject((p) => {
      if (!p) return p
      const { voiceVolume, musicVolume, ...rest } = patch
      const next = { ...(p.audio || {}), ...rest }
      if (voiceVolume !== undefined) next.voiceVolume = clampUnitVolume(voiceVolume)
      if (musicVolume !== undefined) next.musicVolume = clampUnitVolume(musicVolume)
      return { ...p, audio: next }
    })
  }, [])

  const sceneVoiceFloorSec = useCallback((sc) => {
    const tts = Number(sc?.tts_duration_sec)
    if (Number.isFinite(tts) && tts > 0.05) return Math.max(0.45, tts + 0.12)
    return 0.45
  }, [])

  const setSceneDuration = (idx, val) => {
    setProject((p) => {
      if (!p) return p
      const scenes = [...p.scenes]
      const floor = sceneVoiceFloorSec(scenes[idx])
      const next = Math.max(floor, Number(val) || floor)
      scenes[idx] = { ...scenes[idx], duration_sec: next }
      return syncTimelineFromScenes({ ...p, scenes })
    })
  }

  const onMusicFile = async (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f || !project) return
    setErr('')
    setLoading(true)
    setLoadingMode('upload')
    try {
      const fd = new FormData()
      fd.append('file', f)
      const res = await fetch(`${STUDIO_API}/project/${project.id}/music`, {
        method: 'POST',
        body: fd,
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Upload failed')
      setProject(data.project)
    } catch (errUpload) {
      setErr(String(errUpload.message || errUpload))
    } finally {
      setLoading(false)
      setLoadingMode('idle')
    }
  }

  const onDragEnd = (id, e) => {
    const n = e.target
    updateLayer(id, {
      x: n.x() / S,
      y: n.y() / S,
    })
  }

  const onTransformEnd = (id, e) => {
    const n = e.target
    setProject((p) => {
      if (!p) return p
      const prev = p.textLayers.find((l) => l.id === id)
      const baseFs = prev?.fontSize || 40
      const nextFs = Math.max(18, Math.round(baseFs * n.scaleY()))
      const nextW = Math.max(120, ((prev?.width || 800) * n.scaleX()) / S)
      const textLayers = p.textLayers.map((L) =>
        L.id === id
          ? {
              ...L,
              x: n.x() / S,
              y: n.y() / S,
              rotation: n.rotation(),
              width: nextW,
              fontSize: nextFs,
            }
          : L,
      )
      n.scaleX(1)
      n.scaleY(1)
      return { ...p, textLayers }
    })
  }

  const selected = project?.textLayers?.find((x) => x.id === selectedId)
  const busyLabel =
    loadingMode === 'generate'
      ? 'Generating your reel…'
      : loadingMode === 'export'
        ? 'Rendering MP4…'
        : loadingMode === 'upload'
          ? 'Uploading custom music…'
          : 'Working…'

  const busyDetail =
    loadingMode === 'export'
      ? 'Encoding 1080×1920 on the server (often 1–5 min). The bar below keeps moving — keep this tab open.'
      : JOB_STEPS[jobPhase]

  const voiceVolUi = project ? clampUnitVolume(project.audio?.voiceVolume ?? 1) : 1
  const musicVolUi = project ? clampUnitVolume(project.audio?.musicVolume ?? 0.18) : 0.18
  const playheadPct = total > 0.001 ? Math.min(100, Math.max(0, (playhead / total) * 100)) : 0

  return (
    <div className="studio-root">
      <header className="studio-header">
        <div className="brand-block">
          <img className="brand-mark" src="/favicon.svg" width={40} height={40} alt="" />
          <div>
            <h1>QuoteReels Studio</h1>
            <span>AI script → stock footage → voice → 9:16 timeline → MP4</span>
          </div>
        </div>
        <a className="secondary" href={`${API}/docs`} style={{ textDecoration: 'none' }}>
          API docs
        </a>
      </header>

      <div className="studio-main">
      <div className="grid">
        <aside className="panel">
          <h2>1 · Generate</h2>
          <label htmlFor="p">Prompt</label>
          <textarea id="p" value={prompt} onChange={(e) => setPrompt(e.target.value)} />
          <div className="row2">
            <div>
              <label>Tone</label>
              <select value={tone} onChange={(e) => setTone(e.target.value)}>
                <option value="motivational">Motivational</option>
                <option value="storytelling">Storytelling</option>
                <option value="educational">Educational</option>
                <option value="viral">Viral</option>
              </select>
            </div>
            <div>
              <label>Delivery style</label>
              <select value={voiceStyle} onChange={(e) => setVoiceStyle(e.target.value)}>
                <option value="calm">Calm</option>
                <option value="energetic">Energetic</option>
                <option value="dramatic">Dramatic</option>
              </select>
            </div>
          </div>
          <label htmlFor="tts">Speech provider</label>
          <select
            id="tts"
            value={ttsProvider}
            onChange={(e) => setTtsProvider(e.target.value)}
            aria-describedby="tts-hint"
          >
            <option value="kitten">Local (Kitten) — primary, Edge if it fails</option>
            <option value="edge">Microsoft Edge (online only)</option>
          </select>
          <p id="tts-hint" className="hint">
            {kittenAvailable === false
              ? 'This server does not have KittenTTS installed; choosing Local still falls back to Edge.'
              : kittenAvailable === true
                ? 'Local KittenTTS runs on CPU via ONNX at 24 kHz. Pick the checkpoint below; first run may download weights from Hugging Face.'
                : 'Checking server for KittenTTS…'}
          </p>

          {ttsProvider === 'kitten' ? (
            <>
              <label htmlFor="km">Kitten model (CPU)</label>
              <select
                id="km"
                value={kittenModel}
                onChange={(e) => setKittenModel(e.target.value)}
                aria-describedby="km-hint"
              >
                {kittenModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
              <p id="km-hint" className="hint">
                Smaller checkpoints are faster to download and run; int8 is smallest but may be less
                stable per upstream notes.
              </p>
              <label htmlFor="kv">Kitten speaker</label>
              <select
                id="kv"
                value={kittenVoice}
                onChange={(e) => setKittenVoice(e.target.value)}
                aria-describedby="kv-hint"
              >
                {kittenVoices.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>
              <p id="kv-hint" className="hint">
                Built-in voices for Kitten v0.8 (ignored if you switch to Microsoft Edge). Delivery
                style still tweaks pacing when using Kitten.
              </p>
            </>
          ) : null}

          <label>Stock provider</label>
          <select value={stock} onChange={(e) => setStock(e.target.value)}>
            <option value="pexels">Pexels</option>
            <option value="pixabay">Pixabay</option>
            <option value="coverr">Coverr</option>
          </select>
          <label htmlFor="dur">Target duration (seconds)</label>
          <input
            id="dur"
            type="number"
            min={8}
            max={120}
            step={1}
            value={targetDurationSec}
            onChange={(e) => setTargetDurationSec(Number(e.target.value))}
          />
          <p className="hint">
            The model plans scenes to this length; the editor can fine-tune each scene below. Stock
            clips are trimmed to each scene duration on export.
          </p>

          {loading ? (
            <div className="job-card" aria-live="polite">
              <div className="job-card-title">{busyLabel}</div>
              {loadingMode === 'upload' ? (
                <div className="job-step">Uploading bytes to your project folder…</div>
              ) : loadingMode === 'export' ? (
                <div className="job-step">{busyDetail}</div>
              ) : (
                <div className="job-step">{JOB_STEPS[jobPhase]}</div>
              )}
              <div
                className="progress-track"
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(jobProgress)}
              >
                <div className="progress-fill" style={{ width: `${Math.round(jobProgress)}%` }} />
              </div>
              <div className="job-meta">
                {loadingMode === 'upload'
                  ? 'Almost there…'
                  : loadingMode === 'export'
                    ? `${Math.round(jobProgress)}% · server encode (1–6+ min for long reels)`
                    : `${Math.round(jobProgress)}% · this can take a minute`}
              </div>
            </div>
          ) : null}

          <button type="button" className="primary" disabled={loading} onClick={generate}>
            Generate reel project
          </button>
          {err ? <div className="error">{err}</div> : null}

          {project ? (
            <>
              <h2 style={{ marginTop: '1rem' }}>Text layers</h2>
              <ul className="layers-list">
                {project.textLayers.map((L) => (
                  <li
                    key={L.id}
                    className={L.id === selectedId ? 'selected' : ''}
                    onClick={() => setSelectedId(L.id)}
                  >
                    {L.text?.slice(0, 42) || L.id}
                  </li>
                ))}
              </ul>
              {selectedId && selected ? (
                <div className="style-panel">
                  <label>Edit text</label>
                  <textarea
                    value={selected.text || ''}
                    onChange={(e) => updateLayer(selectedId, { text: e.target.value })}
                    rows={3}
                  />
                  <div className="row2">
                    <div>
                      <label>Font size</label>
                      <input
                        type="number"
                        min={18}
                        max={120}
                        value={selected.fontSize || 40}
                        onChange={(e) =>
                          updateLayer(selectedId, { fontSize: Number(e.target.value) })
                        }
                      />
                    </div>
                    <div>
                      <label>Font</label>
                      <select
                        value={selected.fontFamily || 'system-ui'}
                        onChange={(e) => updateLayer(selectedId, { fontFamily: e.target.value })}
                      >
                        <option value="system-ui">System UI</option>
                        <option value="Inter">Inter</option>
                        <option value="Georgia">Georgia</option>
                        <option value="Courier New">Courier</option>
                      </select>
                    </div>
                  </div>
                  <div className="row2">
                    <div>
                      <label>Fill</label>
                      <input
                        type="color"
                        value={selected.fill?.startsWith('#') ? selected.fill : '#ffffff'}
                        onChange={(e) => updateLayer(selectedId, { fill: e.target.value })}
                      />
                    </div>
                    <div>
                      <label>Stroke</label>
                      <input
                        type="color"
                        value={selected.stroke?.startsWith('#') ? selected.stroke : '#000000'}
                        onChange={(e) => updateLayer(selectedId, { stroke: e.target.value })}
                      />
                    </div>
                  </div>
                  <label>Stroke width (0 = off)</label>
                  <input
                    type="range"
                    min={0}
                    max={12}
                    value={selected.strokeWidth ?? 2}
                    onChange={(e) => updateLayer(selectedId, { strokeWidth: Number(e.target.value) })}
                  />
                  <label>Shadow blur</label>
                  <input
                    type="range"
                    min={0}
                    max={40}
                    value={selected.shadowBlur ?? 8}
                    onChange={(e) => updateLayer(selectedId, { shadowBlur: Number(e.target.value) })}
                  />
                  <label>Text animation (preview + export)</label>
                  <select
                    value={selected.animation || 'fade'}
                    onChange={(e) => updateLayer(selectedId, { animation: e.target.value })}
                  >
                    <option value="none">None</option>
                    <option value="fade">Fade</option>
                    <option value="slide">Slide up</option>
                    <option value="pop">Pop</option>
                  </select>
                  <div className="row2">
                    <div>
                      <label>On-screen start (s)</label>
                      <input
                        type="number"
                        min={0}
                        step={0.1}
                        value={(selected.start ?? 0).toFixed(2)}
                        onChange={(e) => updateLayer(selectedId, { start: Number(e.target.value) })}
                      />
                    </div>
                    <div>
                      <label>On-screen end (s)</label>
                      <input
                        type="number"
                        min={0.1}
                        step={0.1}
                        value={(selected.end ?? 1).toFixed(2)}
                        onChange={(e) => updateLayer(selectedId, { end: Number(e.target.value) })}
                      />
                    </div>
                  </div>
                </div>
              ) : null}

              <h2 style={{ marginTop: '1rem' }}>Audio mix</h2>
              <label>Voice volume (preview)</label>
              <input
                type="range"
                min={0}
                max={1}
                step={0.02}
                value={clampUnitVolume(project.audio?.voiceVolume ?? 1)}
                onChange={(e) => updateAudio({ voiceVolume: Number(e.target.value) })}
              />
              <label>Music volume (preview)</label>
              <input
                type="range"
                min={0}
                max={1}
                step={0.02}
                value={clampUnitVolume(project.audio?.musicVolume ?? 0.18)}
                onChange={(e) => updateAudio({ musicVolume: Number(e.target.value) })}
              />
              <label>Custom music (MP3 / WAV / M4A)</label>
              <input type="file" accept="audio/*,.m4a,.aac" onChange={onMusicFile} />
              {project.audio?.music_file ? (
                <p className="hint">Using file: {project.audio.music_file}</p>
              ) : (
                <p className="hint">Optional bed under the voiceover in the exported MP4.</p>
              )}
            </>
          ) : null}
        </aside>

        <section className="panel editor-wrap">
          <h2>2 · Editor</h2>
          {!project ? (
            <p className="muted-p">
              Generate a project to preview 9:16 with stock video, synced voiceover, and subtitles
              (same text as the narration). Stock stays muted in the preview; voice and music use the
              sliders. If autoplay is blocked, press Play once.
            </p>
          ) : (
            <>
              <p className="hint" style={{ marginTop: 0 }}>
                Speech for this project:{' '}
                {(project.tts_provider ?? 'kitten') === 'edge'
                  ? 'Microsoft Edge (online only).'
                  : `Local (Kitten) first; Edge only if Kitten failed. Model: ${projectKittenModelLabel ?? '—'}. Speaker: ${project.kitten_voice ?? 'Jasper'}.`}
              </p>
              <div className="editor-stack">
              <div className={`canvas-shell ${loading && loadingMode !== 'upload' ? 'busy' : ''}`}>
                <video ref={videoRef} playsInline muted loop={false} preload="auto" />
                <div className="canvas-vignette" aria-hidden />
                <Stage
                  ref={stageRef}
                  width={CANVAS_W}
                  height={CANVAS_H}
                  onMouseDown={(e) => {
                    if (e.target === e.target.getStage()) setSelectedId(null)
                  }}
                >
                  <Layer ref={layerRef}>
                    {visibleLayers.map((L) => {
                      const motion = previewTextMotion(L, playhead)
                      const fs = (L.fontSize || 40) * S * (motion.scale || 1)
                      return (
                        <Group
                          key={L.id}
                          name={L.id}
                          x={(L.x || 0) * S}
                          y={(L.y || 0) * S + (motion.yOff || 0)}
                          rotation={L.rotation || 0}
                          opacity={motion.opacity}
                          draggable
                          onDragEnd={(e) => onDragEnd(L.id, e)}
                          onTransformEnd={(e) => onTransformEnd(L.id, e)}
                          onClick={() => setSelectedId(L.id)}
                          onTap={() => setSelectedId(L.id)}
                        >
                          <Text
                            text={L.text || ''}
                            width={(L.width || 800) * S}
                            wrap="word"
                            fontSize={fs}
                            fontFamily={L.fontFamily || 'Inter, system-ui, sans-serif'}
                            fill={L.fill || '#ffffff'}
                            stroke={L.strokeWidth ? L.stroke || '#000000' : undefined}
                            strokeWidth={L.strokeWidth ? Math.max(1, L.strokeWidth * S) : 0}
                            shadowBlur={L.shadowBlur ? L.shadowBlur * S * 0.45 : 0}
                            shadowColor={L.shadowColor || 'rgba(0,0,0,0.55)'}
                            fontStyle="700"
                          />
                        </Group>
                      )
                    })}
                    <Transformer
                      ref={trRef}
                      rotateEnabled
                      enabledAnchors={[
                        'top-left',
                        'top-right',
                        'bottom-left',
                        'bottom-right',
                        'middle-left',
                        'middle-right',
                      ]}
                      boundBoxFunc={(oldBox, newBox) =>
                        newBox.width < 40 || newBox.height < 20 ? oldBox : newBox
                      }
                    />
                  </Layer>
                </Stage>
                {loading && loadingMode !== 'upload' ? (
                  <div className="canvas-overlay">
                    <div className="spinner" />
                    <div>{busyLabel}</div>
                    <div className="overlay-sub">{busyDetail}</div>
                    <div className="progress-track slim">
                      <div className="progress-fill" style={{ width: `${Math.round(jobProgress)}%` }} />
                    </div>
                  </div>
                ) : null}
              </div>

              <audio
                ref={voiceRef}
                preload="auto"
                playsInline
                onLoadedData={() => {
                  const vo = voiceRef.current
                  if (vo) safeSetCurrentTime(vo, localTRef.current)
                }}
              />
              <audio
                ref={musicRef}
                preload="auto"
                playsInline
                loop={!!musicSrc}
                onLoadedMetadata={() => setMusicMetaLoaded(true)}
              />

              <div className="timeline-panel canva-timeline" aria-label="Timeline">
                <div className="timeline-transport">
                  <button type="button" className="secondary" onClick={() => setPlaying((p) => !p)}>
                    {playing ? 'Pause' : 'Play'}
                  </button>
                  <button type="button" className="secondary" onClick={() => setPlayhead(0)}>
                    Rewind
                  </button>
                  <button
                    type="button"
                    className={`secondary ${audioMuted ? 'warn' : ''}`}
                    onClick={() => setAudioMuted((m) => !m)}
                  >
                    {audioMuted ? 'Unmute' : 'Mute'}
                  </button>
                  <div className="timeline-time">
                    <span className="mono">{playhead.toFixed(2)}s</span>
                    <span className="sep">/</span>
                    <span className="mono dim">{total.toFixed(2)}s</span>
                    <span className="scene-badge">Scene {sceneIndex + 1}</span>
                  </div>
                  <div className="timeline-vol-inline" title="Preview volumes (0–1)">
                    <label className="inline-vol">
                      <span>Voice</span>
                      <input
                        type="range"
                        min={0}
                        max={1}
                        step={0.02}
                        value={voiceVolUi}
                        onChange={(e) => updateAudio({ voiceVolume: Number(e.target.value) })}
                      />
                    </label>
                    <label className="inline-vol">
                      <span>Music</span>
                      <input
                        type="range"
                        min={0}
                        max={1}
                        step={0.02}
                        value={musicVolUi}
                        onChange={(e) => updateAudio({ musicVolume: Number(e.target.value) })}
                      />
                    </label>
                  </div>
                </div>

                <div className="timeline-scrub-wrap">
                  <input
                    className="timeline-scrub"
                    type="range"
                    min={0}
                    max={Math.max(0.01, total)}
                    step={0.02}
                    value={Math.min(Math.max(0, playhead), Math.max(0.01, total))}
                    onChange={(e) => {
                      setPlaying(false)
                      const v = Number(e.target.value)
                      setPlayhead(Number.isFinite(v) ? v : 0)
                    }}
                  />
                </div>

                <div className="timeline-ruler">
                  <div className="ruler-track-bg" />
                  <div className="ruler-ticks">
                    {[0, 0.25, 0.5, 0.75, 1].map((f) => (
                      <span key={f} className="ruler-tick" style={{ left: `${f * 100}%` }} />
                    ))}
                  </div>
                  <div className="ruler-labels">
                    {[0, 0.25, 0.5, 0.75, 1].map((f) => (
                      <span key={f} className="ruler-label" style={{ left: `${f * 100}%` }}>
                        {((total || 0) * f).toFixed(1)}s
                      </span>
                    ))}
                  </div>
                  <div className="playhead-pin" style={{ left: `${playheadPct}%` }} title="Playhead" />
                </div>

                <div className="timeline-head dock-head">
                  <span>Pages</span>
                  <span className="muted-inline">Click a clip to jump · drag scrubber</span>
                </div>
                <div className="timeline-track dock-track canva-clips">
                  {project.scenes.map((s, i) => {
                    const w = ((Number(s.duration_sec) || 1) / (total || 1)) * 100
                    return (
                      <button
                        key={s.id}
                        type="button"
                        className={i === sceneIndex ? 'timeline-seg active' : 'timeline-seg'}
                        style={{ width: `${w}%` }}
                        title={
                          (s.voiceover || '').slice(0, 120) ||
                          s.visual_keywords ||
                          s.id
                        }
                        onClick={() => {
                          let t = 0
                          for (let j = 0; j < i; j++) t += Number(project.scenes[j].duration_sec) || 0
                          setPlayhead(t)
                        }}
                      >
                        <span className="seg-label">{s.phase || `Scene ${i + 1}`}</span>
                      </button>
                    )
                  })}
                </div>
                <div className="scene-durations dock-durations">
                  {project.scenes.map((s, i) => {
                    const vMin = sceneVoiceFloorSec(s)
                    return (
                      <label key={s.id} className="scene-dur">
                        <span>{s.phase || `Scene ${i + 1}`}</span>
                        <input
                          type="number"
                          min={vMin}
                          max={90}
                          step={0.1}
                          value={Number(s.duration_sec).toFixed(2)}
                          onChange={(e) => setSceneDuration(i, e.target.value)}
                        />
                        <span className="muted-inline">sec</span>
                        {vMin > 0.46 ? (
                          <span className="muted-inline" title="Cannot go below recorded TTS length">
                            {' '}
                            (min {vMin.toFixed(2)})
                          </span>
                        ) : null}
                      </label>
                    )
                  })}
                </div>
                <p className="hint timeline-dur-hint">
                  Stock video loops or trims to each scene; voice uses the full narration clip. Do
                  not shorten a scene below the minimum or the voice would be cut in export.
                </p>
              </div>
              </div>

              <div className="toolbar editor-toolbar">
                {mediaPrefetchPending ? (
                  <span
                    className="cache-hint"
                    title="Downloading clips into this tab so scrubbing and replays stay fast"
                  >
                    Caching media…
                  </span>
                ) : collectStudioMediaFiles(project).length > 0 ? (
                  <span
                    className="cache-hint ok"
                    title="Stock, voice, and music play from in-memory blob URLs in this browser"
                  >
                    Local cache ready
                  </span>
                ) : null}
                <button type="button" className="secondary" onClick={persist}>
                  Save project
                </button>
                <button type="button" className="secondary" onClick={exportVideo}>
                  Export MP4
                </button>
                {exportLink ? (
                  <a href={exportLink} className="secondary" download style={{ marginLeft: 'auto' }}>
                    Download render
                  </a>
                ) : null}
              </div>
            </>
          )}
        </section>
      </div>
      </div>

      <footer className="site-footer">
        <span>QuoteReels</span>
        <span className="dot">·</span>
        <a href="https://twitter.com/sudipnext" target="_blank" rel="noreferrer">
          Created by @sudipnext
        </a>
      </footer>
    </div>
  )
}
