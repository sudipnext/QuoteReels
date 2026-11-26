import { useEffect, useRef, useState } from 'react'
import {
  ArrowDownToLine, ArrowUpRight, Captions, ChevronDown, CircleAlert, Clapperboard, Film, LoaderCircle, PenLine,
  Plus, RectangleHorizontal, RectangleVertical, Save, SlidersHorizontal, Sparkles, Square, WandSparkles,
} from 'lucide-react'
import Inspector from './Inspector'
import Preview from './Preview'
import Timeline from './Timeline'
import { API, clamp, json, RATIOS, request, resolveFormat, SOURCE_NAMES, updateFormat, updateTimeline } from './studio'
import { duplicateScene, frameTime, insertClip, MIN_CLIP, splitScene, trimScene } from './timelineEdits'
import generatingGif from './assets/generating.gif'
import generatingWhiteboardGif from './assets/generating-whiteboard.gif'
import './App.css'

const PROJECT_KEY = 'quotereels.current-project'
const RATIO_ICONS = { vertical: RectangleVertical, square: Square, landscape: RectangleHorizontal }
const VIDEO_MODES = [
  { id: 'stock', name: 'Stock', icon: Film, description: 'Edit real stock footage into a reel' },
  { id: 'whiteboard', name: 'Whiteboard', icon: PenLine, description: 'Animate drawn scenes, labels, and arrows' },
]

function rememberProject(id) {
  const url = new URL(window.location.href)
  if (id) {
    localStorage.setItem(PROJECT_KEY, id)
    url.searchParams.set('project', id)
  } else {
    localStorage.removeItem(PROJECT_KEY)
    url.searchParams.delete('project')
  }
  window.history.replaceState(null, '', url)
}

function Composer({ settings, change, generate, task, health, quality, changeQuality }) {
  return (
    <section className="panel composer-panel" aria-label="Reel setup">
      <div className="panel-header"><h2><Sparkles size={17} /> Reel setup</h2></div>
      <form className="composer-form" onSubmit={(event) => { event.preventDefault(); generate() }}>
        <div className="composer-fields">
          <label className="field prompt-field">
            <span>Prompt</span>
            <textarea value={settings.prompt} maxLength={4000}
              placeholder="Describe the reel you want to make…"
              onChange={(event) => change({ prompt: event.target.value })} />
          </label>
          <div className="creative-options">
            <fieldset className="format-field">
              <legend>Video style</legend>
              <div className="format-options mode-options">
                {VIDEO_MODES.map((mode) => {
                  const Icon = mode.icon
                  return <button key={mode.id} type="button" aria-pressed={settings.video_mode === mode.id} title={mode.description}
                    onClick={() => change({ video_mode: mode.id })}><Icon size={15} />{mode.name}</button>
                })}
              </div>
            </fieldset>
            <fieldset className="format-field">
              <legend>Aspect ratio</legend>
              <div className="format-options ratio-options">
                {Object.entries(RATIOS).map(([value, ratio]) => {
                  const Icon = RATIO_ICONS[value]
                  return <button key={value} type="button" aria-pressed={settings.format === value} aria-label={`${ratio.name} ${ratio.label}`}
                    title={ratio.name} onClick={() => change({ format: value })}><Icon size={15} />{ratio.label}</button>
                })}
              </div>
            </fieldset>
          </div>
          <details className="advanced">
            <summary><span><SlidersHorizontal size={15} /> Advanced configuration</span><ChevronDown size={16} /></summary>
            <div className="advanced-fields">
              <label className="field">
                <span>Narration</span>
                <select value={settings.voice} onChange={(event) => change({ voice: event.target.value })}>
                  <option value="auto">{health?.kokoro_voices?.af_heart ? 'Auto · Kokoro Heart' : 'Auto · neural voice'}</option>
                  {Object.entries(health?.kokoro_voices || {}).map(([id, label]) =>
                    <option key={id} value={`kokoro:${id}`}>{label} · Kokoro</option>)}
                  <option value="ava">Ava · US English</option>
                  <option value="andrew">Andrew · US English</option>
                  <option value="sonia">Sonia · UK English</option>
                  <option value="none">No narration</option>
                </select>
              </label>
              <label className="field"><span>Opening pause</span>
                <select value={settings.opening_pause_sec} onChange={(event) => change({ opening_pause_sec: event.target.value })}>
                  <option value="auto">Auto · 0.45 seconds</option><option value={0}>None</option>
                  <option value={0.75}>0.75 seconds</option><option value={1}>1 second</option>
                </select>
              </label>
              {settings.voice !== 'none' && <label className="field"><span>Delivery</span>
                <select value={settings.voice_style} onChange={(event) => change({ voice_style: event.target.value })}>
                  <option value="auto">Auto</option>
                  <option value="calm">Natural</option><option value="energetic">Upbeat</option><option value="dramatic">Cinematic</option>
                </select>
              </label>}
              <label className="field"><span>Tone</span>
                <select value={settings.tone} onChange={(event) => change({ tone: event.target.value })}>
                  <option value="auto">Auto · follow prompt</option>
                  <option value="motivational">Motivational</option><option value="storytelling">Storytelling</option>
                  <option value="educational">Educational</option><option value="viral">Punchy</option>
                </select>
              </label>
              {settings.video_mode === 'stock' && <label className="field"><span>Preferred stock source</span>
                <select value={settings.stock_provider} onChange={(event) => change({ stock_provider: event.target.value })}>
                  <option value="auto">Auto</option>
                  {Object.entries(SOURCE_NAMES).map(([value, name]) =>
                    <option key={value} value={value} disabled={health && !health.stock_sources?.includes(value)}>{name}</option>)}
                </select>
              </label>}
              <label className="field"><span>{settings.video_mode === 'stock' ? 'Footage keywords' : 'Drawing keywords'}</span>
                <input value={settings.visual_hint} maxLength={100} placeholder="Auto · follow prompt" onChange={(event) => change({ visual_hint: event.target.value })} />
              </label>
              <label className="field"><span>Target length</span>
                <select value={settings.duration} onChange={(event) => change({ duration: event.target.value })}>
                  <option value="">Auto · follow prompt</option><option value="15">15 seconds</option>
                  <option value="30">30 seconds</option><option value="45">45 seconds</option><option value="60">60 seconds</option>
                </select>
              </label>
              <label className="field"><span>Export resolution</span>
                <select value={quality} disabled={!!task} onChange={(event) => changeQuality(event.target.value)}>
                  <option value="auto">Auto · original size</option>
                  <option value="full">1080p</option><option value="hd">720p</option>
                </select>
              </label>
            </div>
          </details>
        </div>
        <button className="button generate-button" disabled={!!task || settings.prompt.trim().length < 3} type="submit">
          {task === 'Generating reel' ? <LoaderCircle className="spinner" size={17} /> : <WandSparkles size={17} />}
          {task === 'Generating reel' ? 'Generating reel…' : 'Generate reel'}
        </button>
      </form>
    </section>
  )
}

const defaults = {
  prompt: '', video_mode: 'stock', format: 'vertical', voice: 'auto',
  voice_style: 'auto', tone: 'auto', stock_provider: 'auto', visual_hint: '', duration: '', opening_pause_sec: 'auto',
}

const emptyHistory = (project = null) => ({ project, past: [], future: [], group: null, at: 0 })

function GenerationProgress({ sample, videoMode }) {
  const message = sample ? 'Loading the sample reel' : 'Creating your reel'
  const detail = videoMode === 'whiteboard' ? 'Drawing scenes and preparing narration' : 'Preparing footage and narration'
  return (
    <div className="generation-overlay" role="status" aria-live="polite" aria-atomic="true">
      <div className="generation-card">
        <div className="generation-illustration" aria-hidden="true">
          <img src={videoMode === 'whiteboard' ? generatingWhiteboardGif : generatingGif} alt="" width="112" height="84" />
          <WandSparkles className="generation-still" size={31} />
        </div>
        <strong>{message}</strong>
        <span>{detail}</span>
      </div>
    </div>
  )
}

export default function App() {
  const [settings, setSettings] = useState(defaults)
  const [health, setHealth] = useState(null)
  const [history, setHistory] = useState(() => emptyHistory())
  const project = history.project
  const [activeTab, setTab] = useState('clip')
  const [playhead, setPlayhead] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [task, setTask] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [exportLink, setExportLink] = useState('')
  const [quality, setQuality] = useState('auto')
  const [generationMode, setGenerationMode] = useState('stock')
  const positionRef = useRef(0)
  const revision = useRef(0)
  const taskLock = useRef(false)

  const total = project?.scenes.reduce((sum, scene) => sum + scene.duration_sec, 0) || 0
  const activeScene = project?.scenes.find((scene) => playhead < scene.start_sec + scene.duration_sec) || project?.scenes.at(-1)
  const ratio = RATIOS[project ? resolveFormat(project) : settings.format]
  const projectMode = project ? (project.meta?.video_mode || 'stock') : settings.video_mode
  const missingVisuals = project?.scenes.filter((scene) => !scene.video_file).length || 0
  const missingVoice = project?.meta?.narration_requested && project.scenes.filter((scene) => scene.voiceover && !scene.audio_file).length
  const generating = task === 'Generating reel' || task === 'Loading sample'

  useEffect(() => {
    let alive = true
    request('/health').then((result) => { if (alive) setHealth(result) }).catch(() => {})
    const directId = new URLSearchParams(window.location.search).get('project')
    const id = directId || localStorage.getItem(PROJECT_KEY)
    if (id) {
      request(`/project/${encodeURIComponent(id)}`).then(({ project: saved }) => {
        if (!alive || revision.current) return
        setHistory(emptyHistory(saved))
        rememberProject(saved.id)
        setSettings((previous) => ({
          ...previous, prompt: saved.meta?.prompt || '', video_mode: saved.meta?.video_mode === 'whiteboard' ? 'whiteboard' : 'stock',
          format: resolveFormat(saved), stock_provider: saved.meta?.stock_provider || 'auto',
          opening_pause_sec: [0, 0.75, 1].includes(saved.meta?.opening_pause_sec) ? String(saved.meta.opening_pause_sec) : 'auto',
          voice: saved.meta?.narration_requested === false ? 'none'
            : saved.tts_provider === 'kokoro' && saved.meta.kokoro_voice ? `kokoro:${saved.meta.kokoro_voice}`
            : saved.tts_provider === 'edge' && saved.meta.edge_voice ? saved.meta.edge_voice : 'auto',
        }))
      }).catch((exception) => { if (alive && !revision.current && directId) setError(exception.message) })
    }
    return () => { alive = false }
  }, [])

  useEffect(() => {
    if (!playing || !total) return undefined
    let frame
    let before = performance.now()
    const tick = (now) => {
      const next = Math.min(total, positionRef.current + (now - before) / 1000)
      positionRef.current = next
      setPlayhead(next)
      before = now
      if (next < total) frame = requestAnimationFrame(tick)
      else setPlaying(false)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [playing, total])

  function edit(change, group = null) {
    revision.current += 1
    const at = performance.now()
    setHistory((current) => {
      const next = typeof change === 'function' ? change(current.project) : change
      if (next === current.project) return current
      const merge = group && group === current.group && at - current.at < 400 && !current.future.length
      return {
        project: next,
        past: merge ? current.past : [...current.past.slice(-29), current.project],
        future: [], group, at,
      }
    })
    setExportLink('')
    setNotice('')
  }

  function restore(direction) {
    const previous = direction === 'undo'
    const source = previous ? history.past : history.future
    const target = source.at(-1)
    if (!target) return
    revision.current += 1
    setHistory({
      ...history, project: target, group: null,
      past: previous ? source.slice(0, -1) : [...history.past, project],
      future: previous ? [...history.future, project] : source.slice(0, -1),
    })
    setPlaying(false)
    const time = Math.min(positionRef.current, target.scenes.reduce((sum, scene) => sum + scene.duration_sec, 0))
    positionRef.current = time
    setPlayhead(time)
    setSettings((current) => ({ ...current, format: resolveFormat(target) }))
    setExportLink('')
    setNotice('')
  }

  function changeSettings(patch) {
    revision.current += 1
    setSettings((previous) => ({ ...previous, ...patch }))
    if (project && patch.format && patch.format !== resolveFormat(project)) edit((current) => updateFormat(current, patch.format))
  }

  function seek(value) {
    const time = clamp(value, 0, total)
    positionRef.current = time
    setPlayhead(time)
  }

  function select(scene) {
    if (!scene) return
    setPlaying(false)
    seek(scene.start_sec + Math.min(0.05, scene.duration_sec / 2))
  }

  function playingChange(next) {
    if (next && playhead >= total - 0.03) seek(0)
    setPlaying(next)
  }

  function reset() {
    revision.current += 1
    setPlaying(false)
    seek(0)
    setHistory(emptyHistory())
    setSettings(defaults)
    setError('')
    setNotice('')
    setExportLink('')
    setQuality('auto')
    setTab('clip')
    rememberProject(null)
  }

  async function run(label, action) {
    if (taskLock.current) return
    taskLock.current = true
    revision.current += 1
    setTask(label)
    setPlaying(false)
    setError('')
    setNotice('')
    try {
      await action()
    } catch (exception) {
      setError(exception.message)
    } finally {
      taskLock.current = false
      setTask('')
    }
  }

  function openProject(fresh) {
    setPlaying(false)
    seek(0)
    setHistory(emptyHistory(fresh))
    setExportLink('')
    setSettings((previous) => ({
      ...previous, format: resolveFormat(fresh),
      video_mode: fresh.meta?.video_mode === 'whiteboard' ? 'whiteboard' : 'stock',
    }))
    setTab('clip')
    rememberProject(fresh.id)
  }

  function build(example = false) {
    if (!example && settings.prompt.trim().length < 3) return
    run(example ? 'Loading sample' : 'Generating reel', async () => {
      const { voice, duration, voice_style, opening_pause_sec, ...payload } = settings
      setGenerationMode(payload.video_mode)
      const kokoro = voice.startsWith('kokoro:')
      const automatic = ['auto', 'none'].includes(voice)
      const result = example
        ? await request(`/example?${new URLSearchParams({ video_mode: payload.video_mode, format: payload.format })}`, { method: 'POST' })
        : await request('/generate', json({
          ...payload, input_mode: 'idea', narration: voice !== 'none', tts_provider: kokoro ? 'kokoro' : automatic ? 'auto' : 'edge',
          ...(voice_style === 'auto' ? {} : { voice_style }),
          ...(opening_pause_sec === 'auto' ? {} : { opening_pause_sec: Number(opening_pause_sec) }),
          edge_voice: kokoro || automatic ? 'ava' : voice,
          kokoro_voice: kokoro ? voice.slice(7) : null,
          target_duration_sec: duration ? Number(duration) : null,
        }))
      openProject(result.project)
      if (example) setSettings((current) => ({ ...current, prompt: result.project.meta?.prompt || '' }))
    })
  }

  function patchScene(id, change, group = null) {
    edit((current) => ({ ...current, scenes: current.scenes.map((scene) =>
      scene.id === id ? { ...scene, ...(typeof change === 'function' ? change(scene) : change) } : scene) }), group)
  }

  function applyTimeline(next, sceneId, localOffset = 0, group = null) {
    const target = next.scenes.find((scene) => scene.id === sceneId)
    setPlaying(false)
    edit(next, group)
    if (target) {
      const time = target.start_sec + Math.min(localOffset, Math.max(0, target.duration_sec - 0.02))
      positionRef.current = time
      setPlayhead(time)
    }
  }

  function adjustScenes(scenes, sceneId, localOffset = 0, group = null) {
    applyTimeline(updateTimeline(project, scenes), sceneId, localOffset, group)
  }

  function adjustDuration(duration) {
    adjustScenes(project.scenes.map((scene) => scene.id === activeScene.id ? { ...scene, duration_sec: duration } : scene),
      activeScene.id, Math.max(0, playhead - activeScene.start_sec), `duration:${activeScene.id}`)
  }

  function moveScene(sourceId, targetId, after) {
    if (sourceId === targetId) return
    const source = project.scenes.find((scene) => scene.id === sourceId)
    const scenes = project.scenes.filter((scene) => scene.id !== sourceId)
    const target = scenes.findIndex((scene) => scene.id === targetId)
    if (!source || target < 0) return
    scenes.splice(target + Number(after), 0, source)
    if (scenes.some((scene, index) => scene !== project.scenes[index])) adjustScenes(scenes, sourceId, 0.05)
  }

  function move(offset) {
    const scenes = [...project.scenes]
    const index = scenes.indexOf(activeScene)
    const other = index + offset
    if (other < 0 || other >= scenes.length) return
    ;[scenes[index], scenes[other]] = [scenes[other], scenes[index]]
    adjustScenes(scenes, activeScene.id, 0.05)
  }

  function remove() {
    const index = project.scenes.indexOf(activeScene)
    const scenes = project.scenes.filter((scene) => scene.id !== activeScene.id)
    if (scenes.length) adjustScenes(scenes, scenes[Math.min(index, scenes.length - 1)].id, 0.05)
  }

  const cutTime = activeScene ? frameTime(playhead - activeScene.start_sec, project.fps) : 0
  const canCut = activeScene && cutTime >= MIN_CLIP && cutTime <= activeScene.duration_sec - MIN_CLIP

  function cut(mark) {
    if (!canCut) return
    if (mark === 'split') {
      const id = crypto.randomUUID()
      applyTimeline(splitScene(project, activeScene, cutTime, id), id)
    } else {
      const from = mark === 'in' ? cutTime : 0
      const to = mark === 'out' ? cutTime : activeScene.duration_sec
      applyTimeline(trimScene(project, activeScene, from, to), activeScene.id, mark === 'out' ? to : 0)
    }
  }

  function duplicate() {
    if (!activeScene) return
    const id = crypto.randomUUID()
    applyTimeline(duplicateScene(project, activeScene, id), id)
  }

  function addClip(file) {
    run('Preparing clip', async () => {
      const owner = project || (await request('/project', json({ format: settings.format }))).project
      const form = new FormData()
      form.append('file', file)
      const result = await request(`/project/${owner.id}/video`, { method: 'POST', body: form })
      const name = file.name.replace(/\.[^.]*$/, '').trim().slice(0, 100) || 'Uploaded clip'
      const id = crypto.randomUUID()
      const next = insertClip(owner, result.footage, name, id, activeScene?.id)
      if (project) {
        edit((current) => insertClip(current, result.footage, name, id, activeScene?.id))
        const position = next.scenes.find((scene) => scene.id === id).start_sec
        positionRef.current = position
        setPlayhead(position)
      } else {
        await request(`/project/${owner.id}`, json(next, 'PUT'))
        openProject(next)
      }
      setNotice('Clip added to the timeline.')
    })
  }

  function toggleCaptions() {
    edit((current) => ({ ...current, captions_enabled: current.captions_enabled === false }))
  }

  function upload(file, type) {
    run(type === 'music' ? 'Uploading music' : 'Preparing clip', async () => {
      const form = new FormData()
      form.append('file', file)
      const result = await request(`/project/${project.id}/${type}`, { method: 'POST', body: form })
      if (type === 'music') {
        edit((current) => ({ ...current, audio: { ...current.audio, music_file: result.project.audio.music_file } }))
      } else {
        patchScene(activeScene.id, result.footage)
      }
      setNotice(type === 'music' ? 'Music added.' : 'Clip added to the scene.')
    })
  }

  function replaceFootage(query) {
    run('Searching stock footage', async () => {
      const result = await request(`/project/${project.id}/footage`, json({
        query, provider: settings.stock_provider, exclude_file: activeScene.video_file,
      }))
      patchScene(activeScene.id, result.footage)
      setNotice('Footage replaced.')
    })
  }

  function save() {
    run('Saving project', async () => {
      const savedRevision = revision.current
      await request(`/project/${project.id}`, json(project, 'PUT'))
      setNotice(savedRevision === revision.current ? 'Project saved.' : 'Project saved. New edits are pending.')
    })
  }

  function render() {
    run('Rendering MP4', async () => {
      const renderedRevision = revision.current
      const result = await request('/export', json({ project, quality: quality === 'auto' ? 'full' : quality }))
      if (renderedRevision !== revision.current) {
        setNotice('Edits were made during export. Export again to include them.')
        return
      }
      setExportLink(`${API}${result.download_url}?download=true`)
      setNotice('Your MP4 is ready.')
    })
  }

  const sceneIndex = project?.scenes.indexOf(activeScene) ?? -1
  return (
    <div className="app">
      <header className="global-header">
        <div className="header-inner">
          <div className="brand"><span className="brand-icon"><Clapperboard size={20} strokeWidth={2.5} /></span><span>QuoteReels<span className="brand-period">.</span></span></div>
          <div className="header-actions">
            {project && <button className="button quiet-button" type="button" disabled={!!task} onClick={save} aria-label="Save project"><Save size={16} /> <span>Save</span></button>}
            <button className="button secondary new-project" type="button" disabled={!!task} onClick={reset} aria-label="New project" title="New project">
              <Plus size={17} /> <span>New project</span>
            </button>
          </div>
        </div>
      </header>
      <main className="workspace">
        <div className="workspace-heading">
          <div>
            <h1>Reel Studio<span>.</span></h1>
            <p>Create a reel with stock footage or animated drawings.</p>
          </div>
          <div className="workspace-actions">
            <button className="button secondary sample-button" disabled={!!task} onClick={() => build(true)}>
              {task === 'Loading sample' ? <LoaderCircle className="spinner" size={16} /> : <Sparkles size={16} />}
              Try sample
            </button>
            {exportLink
              ? <a className="button export-button" href={exportLink}><ArrowDownToLine size={17} /> Download MP4</a>
              : <button className="button export-button" disabled={!activeScene || !!task} onClick={render}>
                {task === 'Rendering MP4' ? <LoaderCircle className="spinner" size={16} /> : <ArrowDownToLine size={17} />}
                Export MP4
              </button>}
          </div>
        </div>
        {(error || (!generating && (task || notice || project?.meta?.warning || missingVisuals > 0 || missingVoice > 0))) && (
          <div className={`status-strip ${error ? 'error' : ''}`}>
            {error ? <p role="alert"><CircleAlert size={16} /> {error}</p> : (
              <div role="status">
                {task ? <p><LoaderCircle className="spinner" size={15} /> {task}…</p> : notice && <p>{notice}</p>}
                {!task && project?.meta?.warning && <p>{project.meta.warning}</p>}
                {!task && missingVisuals > 0 && <p>{missingVisuals === 1 ? 'One scene needs visuals.' : `${missingVisuals} scenes need visuals.`} Find replacement footage or upload a clip in Adjustments.</p>}
                {!task && missingVoice > 0 && <p>Narration is unavailable for {missingVoice === 1 ? 'one scene' : `${missingVoice} scenes`}. Those scenes still have captions.</p>}
              </div>
            )}
            {error && <button className="text-button" onClick={() => setError('')}>Dismiss</button>}
          </div>
        )}
        <div className="editor-grid">
          <Composer settings={settings} change={changeSettings} generate={() => build()} task={task} health={health}
            quality={quality} changeQuality={(next) => { setQuality(next); setExportLink('') }} />
          <div className="preview-pane">
            <Preview project={project} scene={activeScene} videoMode={settings.video_mode} ratio={ratio} total={total} playhead={playhead} playing={playing}
              setPlaying={playingChange} seek={seek} onSample={() => build(true)}
              onPrevious={() => select(project.scenes[Math.max(0, sceneIndex - 1)])}
              onNext={() => select(project.scenes[Math.min(sceneIndex + 1, project.scenes.length - 1)])}
              onCaptions={toggleCaptions}
              onPan={(position) => patchScene(activeScene.id, (scene) => ({ framing: { ...scene.framing, ...position } }), `frame:${activeScene.id}`)}
              busy={!!task} />
            {generating && <GenerationProgress sample={task === 'Loading sample'} videoMode={generationMode} />}
          </div>
          <Inspector project={project} scene={activeScene} tab={activeTab} setTab={setTab} playhead={playhead} seek={seek}
            setProject={edit} updateScene={(change) => patchScene(activeScene.id, change)} adjustDuration={adjustDuration}
            move={move} remove={remove} footage={replaceFootage} upload={(file) => upload(file, 'video')}
            uploadMusic={(file) => upload(file, 'music')} toggle={toggleCaptions} task={task} />
          <Timeline project={project} activeId={activeScene?.id} playhead={playhead} total={total}
            seek={(time) => { setPlaying(false); seek(time) }} select={select} busy={!!task} addClip={addClip}
            moveScene={moveScene} cut={cut} canCut={Boolean(canCut)} duplicate={duplicate} remove={remove}
            undo={() => restore('undo')} redo={() => restore('redo')}
            canUndo={!!history.past.at(-1)} canRedo={!!history.future.at(-1)} />
        </div>
        <div className="workspace-footer">
          <span><Captions size={14} /> {project?.title || 'Short-form video workspace'}</span>
          {projectMode === 'stock' && <div className="provider-links">
            <span>Stock sources</span>
            <a href="https://www.pexels.com/" target="_blank" rel="noreferrer">Pexels <ArrowUpRight size={12} /></a>
            <a href="https://pixabay.com/" target="_blank" rel="noreferrer">Pixabay <ArrowUpRight size={12} /></a>
            <a href="https://coverr.co/" target="_blank" rel="noreferrer">Coverr <ArrowUpRight size={12} /></a>
          </div>}
        </div>
      </main>
    </div>
  )
}
