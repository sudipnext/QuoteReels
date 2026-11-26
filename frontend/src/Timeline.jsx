import { useState } from 'react'
import { AudioLines, Clapperboard, Copy, Image, Layers, Plus, Redo2, ScanLine, Scissors, Subtitles, Trash2, Undo2 } from 'lucide-react'
import { clock, posterUrl } from './studio'

function Tool({ label, children, onClick, disabled }) {
  return (
    <button type="button" className="timeline-tool" aria-label={label} title={label} disabled={disabled} onClick={onClick}>
      {children}
    </button>
  )
}

export default function Timeline({
  project, activeId, playhead, total, seek, select, busy, addClip, moveScene, cut, canCut, duplicate, remove,
  undo, redo, canUndo, canRedo,
}) {
  const [drop, setDrop] = useState(null)
  const scenes = project?.scenes || []
  const intervals = total > 120 ? 30 : total > 45 ? 10 : total > 18 ? 5 : total > 8 ? 3 : 2
  const end = total || 12
  const ticks = Array.from({ length: Math.floor(end / intervals) + 1 }, (_, index) => index * intervals)
  const sceneEnds = new Map(scenes.map((scene) => [scene.id, scene.start_sec + scene.duration_sec]))
  function dropSide(event, scene) {
    const bounds = event.currentTarget.getBoundingClientRect()
    return { id: scene.id, after: event.clientX > bounds.left + bounds.width / 2 }
  }

  return (
    <section className="panel timeline-panel" aria-label="Timeline">
      <div className="panel-header timeline-header">
        <h2><Layers size={17} /> Timeline</h2>
        <div className="timeline-tools" role="group" aria-label="Timeline edits">
          <Tool label="Undo edit" onClick={undo} disabled={busy || !canUndo}><Undo2 size={15} /></Tool>
          <Tool label="Redo edit" onClick={redo} disabled={busy || !canRedo}><Redo2 size={15} /></Tool>
          <span className="toolbar-divider" aria-hidden="true" />
          <Tool label="Split at playhead" onClick={() => cut('split')} disabled={busy || !canCut}><Scissors size={15} /><span>Split</span></Tool>
          <Tool label="Trim in at playhead" onClick={() => cut('in')} disabled={busy || !canCut}><ScanLine size={14} /><span>Trim in</span></Tool>
          <Tool label="Trim out at playhead" onClick={() => cut('out')} disabled={busy || !canCut}><ScanLine size={14} /><span>Trim out</span></Tool>
          <Tool label="Duplicate scene" onClick={duplicate} disabled={busy || !activeId}><Copy size={15} /></Tool>
          <Tool label="Delete scene" onClick={remove} disabled={busy || scenes.length < 2}><Trash2 size={15} /></Tool>
          <span className="toolbar-divider" aria-hidden="true" />
          <label className={`timeline-tool timeline-upload ${busy ? 'disabled' : ''}`}>
            <Plus size={15} /><span>Add clip</span>
            <input className="sr-only" type="file" accept="video/mp4,video/quicktime,video/webm,.m4v,.mkv" aria-label="Add clip to timeline"
              disabled={busy} onChange={(event) => { const file = event.target.files?.[0]; if (file) addClip(file); event.target.value = '' }} />
          </label>
        </div>
        <span className="quiet timeline-count">{scenes.length ? `${scenes.length} ${scenes.length === 1 ? 'scene' : 'scenes'} · ${total.toFixed(1)}s` : 'No scenes yet'}</span>
      </div>
      <div className="timeline-body">
        <div className="track-labels" aria-hidden="true">
          <span><Clapperboard size={14} /> Footage</span>
          <span><AudioLines size={14} /> Narration</span>
          <span><Subtitles size={14} /> Captions</span>
        </div>
        <div className="tracks">
          <div className="ruler" aria-hidden="true">{ticks.map((tick) => (
            <span key={tick} style={{ left: `${tick / end * 100}%` }}>{clock(tick)}</span>
          ))}</div>
          {scenes.length ? (
            <>
              <input className="timeline-scrubber" aria-label="Seek timeline" type="range" min="0" max={total} step={1 / project.fps}
                aria-valuetext={`${playhead.toFixed(2)} seconds`} value={playhead} onChange={(event) => seek(Number(event.target.value))} />
              <div className="clip-track">
                {scenes.map((scene, index) => {
                  const number = String(index + 1).padStart(2, '0')
                  const name = scene.stock_query_used || scene.visual_keywords || 'Scene'
                  return <button key={scene.id} type="button" onClick={() => select(scene)} aria-pressed={scene.id === activeId}
                    aria-label={`Scene ${number} ${name}`}
                    className="timeline-clip" style={{ flexGrow: scene.duration_sec }}
                    draggable={!busy} data-drop={drop?.id === scene.id ? (drop.after ? 'after' : 'before') : undefined}
                    onDragStart={(event) => { event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('text/plain', scene.id) }}
                    onDragOver={(event) => { if (!busy) { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; setDrop(dropSide(event, scene)) } }}
                    onDragLeave={() => setDrop(null)} onDragEnd={() => setDrop(null)}
                    onDrop={(event) => {
                      event.preventDefault()
                      setDrop(null)
                      if (!busy) moveScene(event.dataTransfer.getData('text/plain'), scene.id, dropSide(event, scene).after)
                    }}>
                    {scene.video_file && scene.video_duration_sec ? <img src={posterUrl(project, scene)} alt="" draggable={false} /> : <Image size={14} />}
                    <span>{number} <b>{name}</b></span>
                  </button>
                })}
              </div>
              <div className="voice-track" aria-hidden="true">
                {scenes.map((scene) => {
                  const from = (scene.audio_delay_sec || 0) / scene.duration_sec
                  const length = Math.min(1 - from, (scene.tts_duration_sec || scene.duration_sec) / scene.duration_sec)
                  return <span key={scene.id} style={{ flexGrow: scene.duration_sec }}>
                    {scene.audio_file && <i style={{ left: `${from * 100}%`, width: `${Math.max(0, length) * 100}%` }} />}
                  </span>
                })}
              </div>
              <div className="caption-track" aria-hidden="true">
                {project.captions_enabled !== false && project.textLayers.map((layer) => {
                  const end = Math.min(layer.end, sceneEnds.get(layer.scene_id) ?? total)
                  return end > layer.start && (
                    <span key={layer.id} style={{ left: `${layer.start / total * 100}%`, width: `${(end - layer.start) / total * 100}%` }} />
                  )
                })}
              </div>
              <div className="playhead" style={{ left: `${playhead / total * 100}%` }} />
            </>
          ) : (
            <div className="timeline-empty">Generate a reel or add a clip to start editing.</div>
          )}
        </div>
      </div>
    </section>
  )
}
