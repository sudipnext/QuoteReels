import { createElement, useId, useState } from 'react'
import {
  ArrowDown, ArrowUp, AudioLines, Captions, Crop, FileAudio, Film, FolderUp,
  RotateCcw, Search, SlidersHorizontal, Trash2,
} from 'lucide-react'
import { DEFAULT_FRAME, SOURCE_NAMES } from './studio'

function Range({ label, value, onChange, min = 0, max = 1, step = 0.01, output, disabled = false }) {
  const id = useId()
  return (
    <div className="range-field">
      <div><label htmlFor={id}>{label}</label><span aria-hidden="true">{output}</span></div>
      <input id={id} type="range" min={min} max={max} step={step} value={value} disabled={disabled} aria-valuetext={output}
        onChange={(event) => onChange(Number(event.target.value))} />
    </div>
  )
}

const percentage = (value) => `${Math.round(value * 100)}%`

function ClipControls({ project, scene, updateScene, adjustDuration, move, remove, footage, upload, task }) {
  const [query, setQuery] = useState(scene.visual_keywords || '')
  const frame = scene.framing || DEFAULT_FRAME
  const position = project.scenes.indexOf(scene)
  const lengthMin = Math.min(scene.duration_sec, Math.max(0.25, Math.ceil(((scene.tts_duration_sec || 0) + (scene.audio_delay_sec || 0)) * 10) / 10))
  const updateFrame = (change) => updateScene({ framing: { ...frame, ...change } })
  const fit = frame.mode === 'fit'
  const maxTrim = Math.max(0, (scene.video_duration_sec || 0) - 0.1)
  return (
    <div className="inspector-content">
      <div className="scene-heading">
        <div><h3>Scene {String(position + 1).padStart(2, '0')}</h3><p>{scene.stock_query_used || scene.visual_keywords || 'Custom footage'}</p></div>
        <div className="scene-actions">
          <button className="icon-button" aria-label="Move scene earlier" title="Move earlier" disabled={position === 0 || !!task} onClick={() => move(-1)}><ArrowUp size={15} /></button>
          <button className="icon-button" aria-label="Move scene later" title="Move later" disabled={position >= project.scenes.length - 1 || !!task} onClick={() => move(1)}><ArrowDown size={15} /></button>
          <button className="icon-button" aria-label="Remove scene" title="Remove scene" disabled={project.scenes.length <= 1 || !!task} onClick={remove}><Trash2 size={15} /></button>
        </div>
      </div>
      <div className="inspector-section">
        <div className="control-heading"><span><Crop size={15} /> Framing</span>
          <button className="text-button" onClick={() => updateScene({ framing: DEFAULT_FRAME })} disabled={!scene.video_file}><RotateCcw size={13} /> Reset</button>
        </div>
        <div className="segmented two" aria-label="Framing mode">
          <button aria-pressed={!fit} disabled={!scene.video_file} onClick={() => updateFrame({ mode: 'fill', zoom: Math.max(1, frame.zoom) })}>Fill frame</button>
          <button aria-pressed={fit} disabled={!scene.video_file} onClick={() => updateFrame({ mode: 'fit', zoom: Math.min(1, frame.zoom) })}>Fit inside</button>
        </div>
        <Range label="Scale" min={fit ? 0.25 : 1} max={fit ? 1 : 3} value={frame.zoom} output={`${frame.zoom.toFixed(2)}×`}
          disabled={!scene.video_file} onChange={(zoom) => updateFrame({ zoom })} />
        <Range label="Horizontal position" value={frame.x} output={percentage(frame.x)}
          disabled={!scene.video_file} onChange={(x) => updateFrame({ x })} />
        <Range label="Vertical position" value={frame.y} output={percentage(frame.y)}
          disabled={!scene.video_file} onChange={(y) => updateFrame({ y })} />
      </div>
      <div className="inspector-section">
        <div className="control-heading"><span><Film size={15} /> Timing</span></div>
        <Range label="In point" min={0} max={maxTrim || 1} step={0.05} value={Math.min(scene.trim_start_sec || 0, maxTrim)}
          output={`${(scene.trim_start_sec || 0).toFixed(1)}s`} disabled={!maxTrim}
          onChange={(trim_start_sec) => updateScene({ trim_start_sec })} />
        <Range label="Scene duration" min={lengthMin} max={Math.max(18, Math.ceil(scene.duration_sec))} step={0.1}
          value={scene.duration_sec} output={`${scene.duration_sec.toFixed(1)}s`} onChange={adjustDuration} />
        <label className="field inline-field"><span>Transition</span>
          <select value={scene.transition === 'fade' ? 'fade' : 'cut'} onChange={(event) => updateScene({ transition: event.target.value })}>
            <option value="cut">Cut</option><option value="fade">Fade</option>
          </select>
        </label>
      </div>
      <div className="inspector-section footage-tools">
        <form className="search-form" onSubmit={(event) => { event.preventDefault(); footage(query) }}>
          <label className="sr-only" htmlFor="stock-search">Stock search</label>
          <input id="stock-search" value={query} maxLength={100} placeholder="Search for footage" onChange={(event) => setQuery(event.target.value)} />
          <button className="icon-button" disabled={query.trim().length < 2 || !!task} aria-label="Find replacement footage"><Search size={16} /></button>
        </form>
        <label className={`button secondary file-button ${task ? 'disabled' : ''}`}>
          <FolderUp size={15} /> Upload a clip
          <input className="sr-only" type="file" aria-label="Upload a clip" accept="video/mp4,video/quicktime,video/webm,.m4v,.mkv"
            disabled={!!task} onChange={(event) => { const file = event.target.files?.[0]; if (file) upload(file); event.target.value = '' }} />
        </label>
        {scene.stock_credit && (scene.stock_page?.startsWith('https://')
          ? <a className="stock-credit" href={scene.stock_page} target="_blank" rel="noreferrer">Footage by {scene.stock_credit}{scene.stock_source ? ` · ${SOURCE_NAMES[scene.stock_source]}` : ''}</a>
          : <span className="stock-credit">{scene.stock_credit}</span>)}
      </div>
    </div>
  )
}

function CaptionControls({ project, scene, playhead, seek, setProject, toggle }) {
  const cues = project.textLayers.filter((layer) =>
    layer.scene_id === scene?.id || (!layer.scene_id && layer.start < scene?.start_sec + scene?.duration_sec && layer.end > scene?.start_sec),
  )
  const selected = cues.find((layer) => layer.start <= playhead && layer.end > playhead) || cues[0]
  const apply = (patch) => setProject((current) => ({
    ...current, textLayers: current.textLayers.map((layer) => ({ ...layer, ...patch(layer) })),
  }))
  const sizeScale = Math.min(project.width / 1080, project.height / 1600)
  return (
    <div className="inspector-content">
      <label className="checkbox"><input type="checkbox" checked={project.captions_enabled !== false} onChange={toggle} /> Show captions</label>
      {selected ? (
        <>
          <div className="inspector-section">
            <p className="control-heading">Style</p>
            <div className="segmented three">
              {['classic', 'boxed', 'bold'].map((style) => (
                <button key={style} aria-pressed={(selected.style || 'classic') === style} onClick={() => apply(() => ({ style }))}>
                  {style[0].toUpperCase() + style.slice(1)}
                </button>
              ))}
            </div>
            <Range label="Size" min={Math.round(30 * sizeScale)} max={Math.round(92 * sizeScale)} step={1}
              value={selected.fontSize} output={`${selected.fontSize} px`} onChange={(fontSize) => apply(() => ({ fontSize }))} />
            <Range label="Position" min={0.08} max={0.86} value={selected.y / project.height}
              output={percentage(selected.y / project.height)} onChange={(value) => apply(() => ({ y: project.height * value }))} />
            <label className="field inline-field"><span>Text color</span>
              <input type="color" value={/^#[\da-f]{6}$/i.test(selected.fill) ? selected.fill : '#ffffff'}
                onChange={(event) => { const fill = event.target.value; apply(() => ({ fill })) }} />
            </label>
          </div>
          <div className="inspector-section">
            <label className="field"><span>Caption segment</span>
              <select value={selected.id} onChange={(event) => {
                const next = cues.find((layer) => layer.id === event.target.value)
                if (next) seek(next.start + 0.02)
              }}>{cues.map((layer, index) => <option key={layer.id} value={layer.id}>{index + 1}. {layer.text.replaceAll('\n', ' ')}</option>)}</select>
            </label>
            <label className="field"><span>Caption text</span>
              <textarea rows={2} maxLength={180} value={selected.text} onChange={(event) => {
                const text = event.target.value
                apply((layer) => layer.id === selected.id ? { text } : {})
              }} />
            </label>
          </div>
        </>
      ) : <p className="quiet">This scene has no caption segments.</p>}
    </div>
  )
}

function AudioControls({ project, setProject, uploadMusic, task }) {
  const audio = project.audio
  const update = (patch) => setProject((current) => ({ ...current, audio: { ...current.audio, ...patch } }))
  return (
    <div className="inspector-content">
      <div className="inspector-section">
        <Range label="Narration volume" value={audio.voiceVolume} output={percentage(audio.voiceVolume)}
          onChange={(voiceVolume) => update({ voiceVolume })} />
        {project.meta?.voice_engines?.length > 0 && <p className="quiet">{project.meta.voice_engines.join(', ')} narration</p>}
      </div>
      <div className="inspector-section">
        <Range label="Music volume" value={audio.musicVolume} output={percentage(audio.musicVolume)}
          onChange={(musicVolume) => update({ musicVolume })} disabled={!audio.music_file} />
        <label className={`button secondary file-button ${task ? 'disabled' : ''}`}>
          <FileAudio size={16} /> {audio.music_file ? 'Replace music' : 'Upload music'}
          <input className="sr-only" type="file" accept="audio/*,.m4a,.flac" aria-label="Upload background music" disabled={!!task}
            onChange={(event) => { const file = event.target.files?.[0]; if (file) uploadMusic(file); event.target.value = '' }} />
        </label>
        {audio.music_file && <button className="text-button" onClick={() => update({ music_file: null })}>Remove music</button>}
      </div>
      <div className="inspector-section">
        <Range label="Fade in" min={0} max={2} step={0.05} value={audio.fadeInSec} output={`${audio.fadeInSec.toFixed(2)}s`}
          onChange={(fadeInSec) => update({ fadeInSec })} />
        <Range label="Fade out" min={0} max={2} step={0.05} value={audio.fadeOutSec} output={`${audio.fadeOutSec.toFixed(2)}s`}
          onChange={(fadeOutSec) => update({ fadeOutSec })} />
      </div>
    </div>
  )
}

const TABS = [
  { value: 'clip', label: 'Clip', Icon: Film },
  { value: 'captions', label: 'Captions', Icon: Captions },
  { value: 'audio', label: 'Audio', Icon: AudioLines },
]

export default function Inspector({ project, scene, tab, setTab, playhead, seek, setProject, ...actions }) {
  return (
    <section className="panel inspector-panel" aria-label="Editor">
      <div className="panel-header"><h2><SlidersHorizontal size={17} /> Adjustments</h2></div>
      <div className="inspector-tabs" aria-label="Editing controls">
        {TABS.map(({ value, label, Icon }) => {
          const icon = createElement(Icon, { size: 15 })
          return (
            <button key={value} className={tab === value ? 'current' : ''} aria-pressed={tab === value} onClick={() => setTab(value)}>
              {icon} {label}
            </button>
          )
        })}
      </div>
      {project && scene ? (
        <>
          {tab === 'clip' && <ClipControls key={`${project.id}:${scene.id}:${scene.video_file}`} project={project} scene={scene} {...actions} />}
          {tab === 'captions' && <CaptionControls project={project} scene={scene} playhead={playhead} seek={seek} setProject={setProject} toggle={actions.toggle} />}
          {tab === 'audio' && <AudioControls project={project} setProject={setProject} uploadMusic={actions.uploadMusic} task={actions.task} />}
        </>
      ) : (
        <div className="inspector-idle">
          <div className="idle-icon">{tab === 'audio' ? <AudioLines size={23} /> : tab === 'captions' ? <Captions size={23} /> : <Crop size={23} />}</div>
          <h3>{tab === 'clip' ? 'Select a scene' : tab === 'captions' ? 'Caption controls' : 'Audio controls'}</h3>
          <p>{tab === 'clip' ? 'Generate a reel, then select a scene in the timeline to crop, trim, or replace its footage.' : tab === 'captions' ? 'Generate a reel to edit caption text, style, and placement.' : 'Generate a reel to mix narration and add your own music.'}</p>
        </div>
      )}
    </section>
  )
}
