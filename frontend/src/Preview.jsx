import { useEffect, useRef, useState } from 'react'
import { Captions, Film, Maximize, MoveDiagonal2, Pause, Play, SkipBack, SkipForward, Volume2, VolumeX } from 'lucide-react'
import { clamp, clock, DEFAULT_FRAME, mediaUrl, posterUrl } from './studio'
import sampleImage from './assets/alpine-preview.webp'
import whiteboardImage from './assets/whiteboard-preview.webp'

function syncMedia(element, time, playing, loop = false, limit = Infinity) {
  if (!element || !Number.isFinite(element.duration) || !element.duration) return
  const end = Math.min(element.duration, limit)
  const ended = !loop && time >= end
  const target = loop ? time % element.duration : clamp(time, 0, Math.max(0, end - 0.015))
  if (Math.abs(element.currentTime - target) > (playing ? (loop ? 0.24 : 0.10) : 0.02)) element.currentTime = target
  if (playing && !ended) {
    if (element.paused) element.play().catch(() => {})
  } else if (!element.paused) {
    element.pause()
  }
}

function captionStyle(layer, width, height, playhead) {
  const elapsed = playhead - layer.start
  const remaining = layer.end - playhead
  const fadeLength = Math.min(0.16, (layer.end - layer.start) / 3)
  const opacity = layer.animation === 'fade' ? clamp(Math.min(elapsed, remaining) / fadeLength, 0, 1) : 1
  const offset = layer.animation === 'slide' ? Math.max(0, 1 - elapsed / 0.23) * layer.fontSize * 0.6 : 0
  const scale = layer.animation === 'pop' ? Math.min(1, 0.88 + elapsed / 0.18 * 0.12) : layer.style === 'bold' ? 1.05 : 1
  return {
    left: `${layer.x / width * 100}%`, top: `${(layer.y + offset) / height * 100}%`,
    width: `${layer.width / width * 100}%`, color: layer.fill, opacity,
    fontSize: `${layer.fontSize / width * 100}cqw`,
    '--stroke': `${layer.strokeWidth * 2 / width * 100}cqw`, '--stroke-color': layer.stroke,
    transform: `rotate(${layer.rotation || 0}deg) scale(${scale})`, zIndex: layer.zIndex,
  }
}

export default function Preview({
  project, scene, ratio, videoMode, total, playhead, playing, setPlaying, seek, onSample, onPrevious, onNext, onCaptions, onPan, busy,
}) {
  const [muted, setMuted] = useState(false)
  const [dimensions, setDimensions] = useState(null)
  const frameRef = useRef(null)
  const videoRef = useRef(null)
  const voiceRef = useRef(null)
  const musicRef = useRef(null)
  const dragRef = useRef(null)
  const video = mediaUrl(project, scene?.video_file)
  const voice = mediaUrl(project, scene?.audio_file)
  const music = mediaUrl(project, project?.audio?.music_file)
  const local = Math.max(0, playhead - (scene?.start_sec || 0))
  const delay = scene?.audio_delay_sec || 0
  const voiceStart = scene?.audio_offset_sec || 0
  const voiceTime = voiceStart + Math.max(0, local - delay)
  const voiceLimit = scene?.audio_offset_sec == null ? Infinity : voiceStart + scene.tts_duration_sec
  const speaking = playing && local >= delay
  const framing = scene?.framing || DEFAULT_FRAME
  const minimumZoom = framing.mode === 'fit' ? 0.25 : 1
  const maximumZoom = framing.mode === 'fit' ? 1 : 3

  function updateVideo() {
    syncMedia(videoRef.current, local + (scene?.trim_start_sec || 0), playing, true)
  }

  function updateAudio(element, time, volume, loop, runs, limit = Infinity) {
    if (!element || !project) return
    const mix = project.audio
    const fadeIn = clamp(playhead / (mix.fadeInSec || 0.001), 0, 1)
    const fadeOut = clamp((total - playhead) / (mix.fadeOutSec || 0.001), 0, 1)
    element.volume = muted ? 0 : clamp(volume * Math.min(fadeIn, fadeOut), 0, 1)
    syncMedia(element, time, runs, loop, limit)
  }

  useEffect(() => {
    syncMedia(videoRef.current, local + (scene?.trim_start_sec || 0), playing, true)
    const fadeIn = clamp(playhead / (project?.audio.fadeInSec || 0.001), 0, 1)
    const fadeOut = clamp((total - playhead) / (project?.audio.fadeOutSec || 0.001), 0, 1)
    for (const [element, time, volume, loop, runs, limit] of [
      [voiceRef.current, voiceTime, project?.audio.voiceVolume, false, speaking, voiceLimit],
      [musicRef.current, playhead, project?.audio.musicVolume, true, playing, Infinity],
    ]) {
      if (element) {
        element.volume = muted ? 0 : clamp(volume * Math.min(fadeIn, fadeOut), 0, 1)
        syncMedia(element, time, runs, loop, limit)
      }
    }
  }, [video, voice, music, scene?.trim_start_sec, local, playhead, playing, muted, total, project?.audio, voiceTime, voiceLimit, speaking])

  const format = project || ratio
  const whiteboardSample = videoMode === 'whiteboard'
  let videoStyle
  let spaceX = 0
  let spaceY = 0
  if (dimensions?.url === video && dimensions.width && dimensions.height) {
    const base = (framing.mode === 'fit'
      ? Math.min(format.width / dimensions.width, format.height / dimensions.height)
      : Math.max(format.width / dimensions.width, format.height / dimensions.height)) * clamp(framing.zoom, minimumZoom, maximumZoom)
    const w = dimensions.width * base / format.width * 100
    const h = dimensions.height * base / format.height * 100
    spaceX = 1 - w / 100
    spaceY = 1 - h / 100
    videoStyle = { width: `${w}%`, height: `${h}%`, left: `${(100 - w) * framing.x}%`, top: `${(100 - h) * framing.y}%` }
  }
  const canResize = Boolean(scene && videoStyle && !busy && !playing)
  const canPan = canResize && (Math.abs(spaceX) > 0.005 || Math.abs(spaceY) > 0.005)

  function startPan(event, resize = false) {
    if (event.button !== 0 || !(resize ? canResize : canPan)) return
    const frame = event.currentTarget.closest('.video-frame')
    const { width, height } = frame.getBoundingClientRect()
    dragRef.current = {
      clientX: event.clientX, clientY: event.clientY, x: framing.x, y: framing.y,
      width: width * spaceX, height: height * spaceY, resize, zoom: framing.zoom,
      diagonal: Math.max(100, (width + height) / 2),
    }
    frame.setPointerCapture(event.pointerId)
    setPlaying(false)
  }

  function dragPan(event) {
    const drag = dragRef.current
    if (!drag) return
    const dx = event.clientX - drag.clientX
    const dy = event.clientY - drag.clientY
    if (drag.resize) {
      onPan({ zoom: clamp(drag.zoom + (dx + dy) / drag.diagonal, minimumZoom, maximumZoom) })
      return
    }
    onPan({
      x: Math.abs(drag.width) > 1 ? clamp(drag.x + dx / drag.width, 0, 1) : drag.x,
      y: Math.abs(drag.height) > 1 ? clamp(drag.y + dy / drag.height, 0, 1) : drag.y,
    })
  }

  let shade = 0
  if (scene?.transition === 'fade') {
    const duration = Math.min(0.22, scene.duration_sec / 3)
    if (scene.start_sec > 0) shade = Math.max(shade, 1 - local / duration)
    if (scene.start_sec + scene.duration_sec < total - 0.01) {
      shade = Math.max(shade, 1 - (scene.duration_sec - local) / duration)
    }
  }

  const visible = project?.captions_enabled !== false
    ? (project?.textLayers || []).filter((layer) => (
      (!layer.scene_id || layer.scene_id === scene?.id) && layer.start <= playhead && layer.end > playhead
    ))
    : []

  return (
    <section className="panel preview-panel" aria-label="Reel preview">
      <div className="panel-header">
        <h2><Film size={17} /> Preview</h2>
        <span className="ratio-label">{ratio.label}</span>
      </div>
      <div className="viewfinder" ref={frameRef}>
        <div className="frame-wrap" style={{ '--aspect': format.width / format.height }}>
          <div className={`video-frame ${canPan ? 'can-pan' : ''}`} aria-label={project ? 'Reel canvas' : 'Sample reel poster'}
            title={canPan ? 'Drag to move footage' : undefined} onPointerDown={(event) => startPan(event)} onPointerMove={dragPan}
            onLostPointerCapture={() => { dragRef.current = null }}>
            {project ? (
              <>
                {video && (
                  <video
                    key={video}
                    ref={videoRef}
                    className="footage"
                    style={videoStyle}
                    src={video}
                    poster={scene.video_duration_sec && !scene.video_file.startsWith('whiteboard_') ? posterUrl(project, scene) : undefined}
                    muted
                    loop
                    playsInline
                    preload="auto"
                    onLoadedMetadata={(event) => {
                      const { videoWidth: width, videoHeight: height } = event.currentTarget
                      setDimensions({ url: video, width, height })
                      updateVideo()
                    }}
                  />
                )}
                {shade > 0 && <div className="fade-shade" style={{ opacity: shade }} />}
                {visible.map((layer) => (
                  <div key={layer.id} className={`caption caption-${layer.style || 'classic'}`}
                    style={captionStyle(layer, format.width, format.height, playhead)}>
                    <span>{layer.text}</span>
                  </div>
                ))}
                {canResize && <button type="button" className="frame-resize" aria-label="Resize footage" title="Drag to resize or use the arrow keys"
                  onPointerDown={(event) => { event.stopPropagation(); startPan(event, true) }}
                  onKeyDown={(event) => {
                    const direction = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key]
                    if (direction) { event.preventDefault(); onPan({ zoom: clamp(framing.zoom + direction * 0.05, minimumZoom, maximumZoom) }) }
                  }}><MoveDiagonal2 size={17} /></button>}
              </>
            ) : (
              <>
                {whiteboardSample ? (
                  <img src={whiteboardImage} alt="The two-minute rule, illustrated with a clock and a checklist"
                    style={{ objectFit: 'contain', background: '#f7f2e7' }} />
                ) : (
                  <>
                    <img src={sampleImage} alt="A turquoise alpine lake below steep mountains" />
                    <div className="poster-shade" />
                    <div className="poster-title"><span>SAMPLE REEL</span><strong>The slower<br /> trail.</strong></div>
                  </>
                )}
                <button className="poster-play" onClick={onSample} disabled={busy} aria-label="Open the sample reel"
                  style={whiteboardSample ? { top: '82%' } : undefined}><Play size={22} fill="currentColor" /></button>
              </>
            )}
          </div>
        </div>
      </div>
      {voice && <audio key={voice} ref={voiceRef} src={voice} preload="auto" onLoadedMetadata={() => updateAudio(voiceRef.current, voiceTime, project.audio.voiceVolume, false, speaking, voiceLimit)} />}
      {music && <audio key={music} ref={musicRef} src={music} preload="auto" onLoadedMetadata={() => updateAudio(musicRef.current, playhead, project.audio.musicVolume, true, playing)} />}
      <div className="transport">
        <div className="transport-left">
          <button className="icon-button" aria-label="Previous scene" disabled={!scene} onClick={onPrevious}><SkipBack size={16} /></button>
          <button className="icon-button play-button" aria-label={playing ? 'Pause reel' : 'Play reel'}
            disabled={!!project && !scene || busy && !project} onClick={() => project ? setPlaying(!playing) : onSample()}>
            {playing ? <Pause size={18} fill="currentColor" /> : <Play size={17} fill="currentColor" />}
          </button>
          <button className="icon-button" aria-label="Next scene" disabled={!scene} onClick={onNext}><SkipForward size={16} /></button>
          <span className="timecode">{clock(playhead)} <span>/ {clock(total)}</span></span>
        </div>
        <input className="preview-scrubber" type="range" min="0" max={total || 1} step="0.02" value={playhead}
          aria-label="Seek preview" disabled={!project} onChange={(event) => seek(Number(event.target.value))} />
        <div className="transport-right">
          <button type="button" className="icon-button" aria-label={muted ? 'Unmute preview' : 'Mute preview'} title={muted ? 'Unmute' : 'Mute'}
            disabled={!project} onClick={() => setMuted(!muted)}>{muted ? <VolumeX size={17} /> : <Volume2 size={17} />}</button>
          <button type="button" className="icon-button" aria-label="Show captions" title="Show captions"
            aria-pressed={!!project && project.captions_enabled !== false} disabled={!project} onClick={onCaptions}><Captions size={17} /></button>
          <button type="button" className="icon-button fullscreen-button" aria-label="Fullscreen preview" title="Fullscreen"
            onClick={() => frameRef.current?.requestFullscreen?.().catch(() => {})}><Maximize size={16} /></button>
        </div>
      </div>
    </section>
  )
}
