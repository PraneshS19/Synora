import { useEffect, useRef, useState } from 'react'
import {
  uploadFiles,
  createMeetingJob,
  getMeetingJob,
  updateMeetingDraft,
  transcribeMeetingAudio,
  listMeetingJobs,
  downloadMeetingDocx,
  type MeetingJob,
  type MeetingDraft,
  type ProcessingMode,
  type SourceEvidence,
} from '../../api'
import { FileQueue, type LocalFile } from '../../components/FileQueue'
import { AiControls, ProcessingNotice } from '../../components/AiControls'

function TranscriptEvidence({ sources }: { sources?: SourceEvidence[] }) {
  if (!sources?.length) return null
  return <details className="source-evidence"><summary>Transcript evidence ({sources.length})</summary>
    <ul>{sources.map((source, index) => <li key={index}><b>{source.timestamp || source.evidenceId}</b><p>{source.quote}</p></li>)}</ul>
  </details>
}

export function MeetingWorkspace() {
  const [audioFiles, setAudioFiles] = useState<LocalFile[]>([])
  const [transcriptFiles, setTranscriptFiles] = useState<LocalFile[]>([])
  const [meetingTitle, setMeetingTitle] = useState('Institutional Meeting')
  const [transcriptText, setTranscriptText] = useState('')
  const [job, setJob] = useState<MeetingJob | null>(null)
  const [draft, setDraft] = useState<MeetingDraft | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [isTranscribing, setIsTranscribing] = useState(false)
  const [isSaving, setIsSaving] = useState(false)
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saveMessage, setSaveMessage] = useState<string | null>(null)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [mode, setMode] = useState<ProcessingMode>('standard')
  const generation = useRef<AbortController | null>(null)
  const generationId = useRef(0)
  useEffect(() => () => { generationId.current++; generation.current?.abort() }, [])

  // Saved drafts state & tabs
  const [activeTab, setActiveTab] = useState<'editor' | 'saved'>('editor')
  const [savedDrafts, setSavedDrafts] = useState<MeetingJob[]>([])
  const [isLoadingSaved, setIsLoadingSaved] = useState(false)
  const [isDownloading, setIsDownloading] = useState<string | null>(null)
  const [isRestoring, setIsRestoring] = useState(true)

  const refreshSavedDrafts = async () => {
    try {
      setIsLoadingSaved(true)
      const list = await listMeetingJobs()
      setSavedDrafts(list)
      return list
    } catch {
      return []
    } finally {
      setIsLoadingSaved(false)
    }
  }

  // Restore latest draft or active job on component mount / browser refresh
  useEffect(() => {
    let isMounted = true
    const restoreActiveJob = async () => {
      const savedJobs = await refreshSavedDrafts()
      const activeJobId = localStorage.getItem('synora_active_meeting_job_id')
      let loadedJob: MeetingJob | null = null

      if (activeJobId) {
        try {
          loadedJob = await getMeetingJob(activeJobId)
        } catch {
          // If active ID is missing or invalid, fall back to latest
        }
      }

      loadedJob ??= savedJobs[0] ?? null

      if (!isMounted) return
      setIsRestoring(false)
      if (loadedJob) {
        setJob(loadedJob)
        if (loadedJob.draft) {
          setDraft(loadedJob.draft)
          setMeetingTitle(loadedJob.draft.title || 'Institutional Meeting')
        }
        if (loadedJob.transcript) {
          setTranscriptText(loadedJob.transcript)
        }
      }
    }

    restoreActiveJob()
    return () => { isMounted = false }
  }, [])

  const handleTranscribeAudio = async () => {
    if (!audioFiles.length) {
      setError('Please upload an audio recording (.mp3, .wav, or .m4a) to transcribe.')
      return
    }

    setError(null)
    setSaveMessage(null)
    setSaveError(null)
    setIsTranscribing(true)
    setStatusMessage('Uploading audio recording for transcription...')

    try {
      const audioUp = await uploadFiles([audioFiles[0].file], 'meeting')
      if (!audioUp.length) throw new Error('Audio file upload failed.')

      setStatusMessage('Transcribing audio locally with OpenAI Whisper (timestamps preserved)...')
      const res = await transcribeMeetingAudio(audioUp[0].id)
      setTranscriptText(res.transcript)
      setStatusMessage(null)
      setSaveMessage(`Audio recording successfully transcribed (${res.audioFileName}). You can review and edit below, then generate draft minutes.`)
      setTimeout(() => setSaveMessage(null), 6000)
    } catch (err: any) {
      setError(err.message || 'Audio transcription failed.')
      setStatusMessage(null)
    } finally {
      setIsTranscribing(false)
    }
  }

  const handleGenerate = async () => {
    if (generation.current) return
    const hasText = Boolean(transcriptText.trim())
    if (!audioFiles.length && !transcriptFiles.length && !hasText) {
      setError('Please upload an audio recording, upload a transcript file, or enter transcript text.')
      return
    }

    setError(null)
    setSaveMessage(null)
    setSaveError(null)
    setIsLoading(true)
    setJob(null)
    setDraft(null)
    const requestId = ++generationId.current
    const active = new AbortController()
    generation.current = active

    try {
      let audioFileIds: string[] = []
      let transcriptFileIds: string[] = []

      // If user has edited or entered transcript text, use that directly
      if (hasText) {
        setStatusMessage('Reconciling evidence and drafting minutes from edited transcript...')
        const res = await createMeetingJob({
          rawTranscriptText: transcriptText.trim(),
          meetingTitle: meetingTitle || undefined,
          processingMode: mode,
        }, active.signal)
        if (requestId !== generationId.current) return

        if (res.status === 'failed') {
          setError(res.error || 'ForumNotes generation failed.')
          setJob(null)
          setDraft(null)
        } else {
          setJob(res)
          setDraft(res.draft || null)
          if (res.transcript) setTranscriptText(res.transcript)
          if (res.draft?.title) setMeetingTitle(res.draft.title)
          localStorage.setItem('synora_active_meeting_job_id', res.id)
          refreshSavedDrafts()
        }
      } else {
        setStatusMessage('Uploading meeting source files...')
        if (audioFiles.length) {
          const audioUp = await uploadFiles(audioFiles.map((f) => f.file), 'meeting')
          audioFileIds = audioUp.map((u) => u.id)
        }
        if (transcriptFiles.length) {
          const transUp = await uploadFiles(transcriptFiles.map((f) => f.file), 'meeting')
          transcriptFileIds = transUp.map((u) => u.id)
        }

        setStatusMessage('Extracting proceedings, reconciling evidence, and drafting minutes...')
        if (active.signal.aborted) return
        const res = await createMeetingJob({
          audioFileIds,
          transcriptFileIds,
          meetingTitle: meetingTitle || undefined,
          processingMode: mode,
        }, active.signal)
        if (requestId !== generationId.current) return

        if (res.status === 'failed') {
          setError(res.error || 'ForumNotes generation failed.')
          setJob(null)
          setDraft(null)
        } else {
          setJob(res)
          setDraft(res.draft || null)
          if (res.transcript) setTranscriptText(res.transcript)
          if (res.draft?.title) setMeetingTitle(res.draft.title)
          localStorage.setItem('synora_active_meeting_job_id', res.id)
          refreshSavedDrafts()
        }
      }
      setStatusMessage(null)
    } catch (err: unknown) {
      if (active.signal.aborted || requestId !== generationId.current) return
      setError(err instanceof Error ? err.message : 'An error occurred during ForumNotes generation.')
      setStatusMessage(null)
    } finally {
      if (requestId === generationId.current) { generation.current = null; setIsLoading(false) }
    }
  }

  const handleSaveDraft = async () => {
    if (!job || !draft) return
    setError(null)
    setSaveError(null)
    setSaveMessage(null)
    setIsSaving(true)

    try {
      // Ensure title in draft is synchronized with the latest input value
      const currentTitle = draft.title?.trim() || meetingTitle.trim() || 'Institutional Meeting'
      const draftToSave: MeetingDraft = {
        ...draft,
        title: currentTitle,
      }

      const updatedJob = await updateMeetingDraft(job.id, draftToSave)
      setJob((current) => current?.id === job.id ? updatedJob : current)
      if (updatedJob.draft) {
        setDraft((current) => current === draft ? updatedJob.draft! : current)
      }
      localStorage.setItem('synora_active_meeting_job_id', job.id)
      setSaveMessage(`Draft edits successfully saved (Title: "${currentTitle}").`)
      setTimeout(() => setSaveMessage(null), 5000)
      refreshSavedDrafts()
    } catch (err: any) {
      setSaveError(`Failed to save draft edits: ${err.message}`)
    } finally {
      setIsSaving(false)
    }
  }

  const handleDownloadCurrentDocx = async () => {
    if (!job || !draft) return
    setError(null)
    setIsDownloading('current')
    try {
      // Save latest draft edits first so DOCX uses latest edits
      const currentTitle = draft.title?.trim() || meetingTitle.trim() || 'Institutional Meeting'
      const draftToSave: MeetingDraft = { ...draft, title: currentTitle }
      const updatedJob = await updateMeetingDraft(job.id, draftToSave)
      setJob((current) => current?.id === job.id ? updatedJob : current)
      if (updatedJob.draft) {
        setDraft((current) => current === draft ? updatedJob.draft! : current)
      }

      const { blob, filename } = await downloadMeetingDocx(job.id)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
      setSaveMessage(`Downloaded "${filename}" with latest saved edits.`)
      setTimeout(() => setSaveMessage(null), 5000)
      refreshSavedDrafts()
    } catch (err: any) {
      setError(err.message || 'Failed to download DOCX.')
    } finally {
      setIsDownloading(null)
    }
  }

  const handleDownloadSavedDocx = async (savedJobId: string, e?: React.MouseEvent) => {
    if (e) e.stopPropagation()
    setIsDownloading(savedJobId)
    try {
      const { blob, filename } = await downloadMeetingDocx(savedJobId)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    } catch (err: any) {
      setError(err.message || 'Failed to download DOCX.')
    } finally {
      setIsDownloading(null)
    }
  }

  const handleReopenDraft = (savedJob: MeetingJob) => {
    setJob(savedJob)
    if (savedJob.draft) {
      setDraft(savedJob.draft)
      setMeetingTitle(savedJob.draft.title || 'Institutional Meeting')
    } else {
      setDraft(null)
    }
    if (savedJob.transcript) {
      setTranscriptText(savedJob.transcript)
    }
    localStorage.setItem('synora_active_meeting_job_id', savedJob.id)
    setActiveTab('editor')
    setSaveMessage(`Reopened draft: "${savedJob.draft?.title || 'Saved Draft'}"`)
    setTimeout(() => setSaveMessage(null), 4000)
  }

  return (
    <div className="workspace-flow meeting-flow">
      <AiControls mode={mode} onChange={setMode} busy={isLoading || isSaving || isTranscribing || isRestoring} />
      {/* Navigation tabs */}
      <div style={{ display: 'flex', gap: '8px', borderBottom: '1px solid var(--border)', paddingBottom: '12px', marginBottom: '16px' }}>
        <button
          type="button"
          className={`button ${activeTab === 'editor' ? 'primary' : 'secondary'}`}
          onClick={() => setActiveTab('editor')}
        >
          Draft Editor
        </button>
        <button
          type="button"
          className={`button ${activeTab === 'saved' ? 'primary' : 'secondary'}`}
          onClick={() => {
            setActiveTab('saved')
            refreshSavedDrafts()
          }}
        >
          Saved Drafts ({savedDrafts.length})
        </button>
      </div>

      {activeTab === 'saved' ? (
        <div className="saved-drafts-panel" style={{ display: 'grid', gap: '16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
            <div>
              <h2 style={{ fontSize: '18px', margin: 0 }}>Saved ForumNotes Drafts</h2>
              <p style={{ color: 'var(--muted)', fontSize: '13px', margin: '4px 0 0 0' }}>
                Browse saved drafts, reopen any draft to continue editing, or download the latest formatted DOCX.
              </p>
            </div>
            <button
              type="button"
              className="button secondary"
              disabled={isLoadingSaved}
              onClick={refreshSavedDrafts}
              style={{ fontSize: '12px', padding: '6px 12px' }}
            >
              {isLoadingSaved ? 'Refreshing…' : '↻ Refresh list'}
            </button>
          </div>

          {savedDrafts.length === 0 ? (
            <div className="draft-card" style={{ textAlign: 'center', padding: '36px 20px', color: 'var(--muted)' }}>
              <p style={{ margin: 0, fontSize: '14px' }}>No saved ForumNotes drafts found.</p>
              <p style={{ margin: '8px 0 16px 0', fontSize: '12px' }}>
                Upload an audio recording or transcript in the Draft Editor, generate minutes, and save your edits to see them listed here.
              </p>
              <button
                type="button"
                className="button primary"
                onClick={() => setActiveTab('editor')}
              >
                Go to Draft Editor
              </button>
            </div>
          ) : (
            <div style={{ display: 'grid', gap: '12px' }}>
              {savedDrafts.map((item) => {
                const itemTitle = item.draft?.title || 'Untitled Meeting Record'
                const dateStr = item.updatedAt || item.createdAt
                const formattedDate = dateStr
                  ? new Date(dateStr).toLocaleString('en-US', {
                      year: 'numeric',
                      month: 'short',
                      day: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                    })
                  : 'Date recorded'

                const topicsCount = item.draft?.discussions?.length ?? 0
                const decsCount = item.draft?.decisions?.length ?? 0
                const actsCount = item.draft?.actionItems?.length ?? 0

                return (
                  <div
                    key={item.id}
                    className="draft-card"
                    style={{
                      display: 'grid',
                      gap: '10px',
                      borderLeft: job?.id === item.id ? '3px solid var(--accent, #6366f1)' : undefined,
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px', flexWrap: 'wrap' }}>
                      <div style={{ flex: 1, minWidth: '220px' }}>
                        <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 600 }}>{itemTitle}</h3>
                        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center', marginTop: '6px' }}>
                          <span style={{ fontSize: '12px', color: 'var(--muted)' }}>
                            📅 {formattedDate}
                          </span>
                          <span className="citation-badge" style={{ fontSize: '11px' }}>
                            {item.source === 'audio' ? `🎙 ${item.audioFileName || 'Audio'}` : '📄 Transcript'}
                          </span>
                          {job?.id === item.id && (
                            <span className="draft-badge" style={{ fontSize: '11px', background: '#312e81', color: '#c7d2fe' }}>
                              Active in Editor
                            </span>
                          )}
                        </div>
                      </div>

                      <div style={{ display: 'flex', gap: '8px', flexShrink: 0 }}>
                        <button
                          type="button"
                          className="button secondary"
                          disabled={isDownloading === item.id}
                          onClick={(e) => handleDownloadSavedDocx(item.id, e)}
                          style={{ fontSize: '12px', padding: '6px 12px' }}
                        >
                          {isDownloading === item.id ? 'Downloading…' : '⬇ Download DOCX'}
                        </button>
                        <button
                          type="button"
                          className="button primary"
                          onClick={() => handleReopenDraft(item)}
                          style={{ fontSize: '12px', padding: '6px 12px' }}
                        >
                          Reopen & Edit
                        </button>
                      </div>
                    </div>

                    {item.draft?.summary && (
                      <p style={{ margin: 0, fontSize: '13px', color: 'var(--sub)', lineHeight: '1.4' }}>
                        {item.draft.summary.length > 200 ? `${item.draft.summary.slice(0, 200)}…` : item.draft.summary}
                      </p>
                    )}

                    <div style={{ display: 'flex', gap: '14px', fontSize: '12px', color: 'var(--muted)', borderTop: '1px solid var(--border)', paddingTop: '8px', flexWrap: 'wrap' }}>
                      <span><b>{topicsCount}</b> discussion topics</span>
                      <span>•</span>
                      <span><b>{decsCount}</b> decisions</span>
                      <span>•</span>
                      <span><b>{actsCount}</b> action items</span>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      ) : (
        <>
          <label className="field">
            Meeting Title
            <input
              value={draft ? draft.title : meetingTitle}
              disabled={isRestoring || isLoading || isTranscribing}
              onChange={(e) => {
                const val = e.target.value
                setMeetingTitle(val)
                if (draft) {
                  setDraft({ ...draft, title: val })
                }
              }}
              placeholder="e.g. Academic Council Annual Meeting"
            />
          </label>

          <FileQueue
            title="Upload audio recording"
            accept={['.mp3', '.wav', '.m4a']}
            files={audioFiles}
            disabled={isRestoring || isLoading || isTranscribing}
            onChange={(files) => {
              setAudioFiles(files)
              setJob(null)
              setDraft(null)
              if (files.length > 0) setTranscriptText('')
            }}
            hint="MP3, WAV, or M4A · up to 200 MB each"
            maxMb={200}
          />
          <FileQueue
            title="Upload transcript"
            accept={['.txt', '.docx', '.pdf', '.vtt', '.srt']}
            files={transcriptFiles}
            disabled={isRestoring || isLoading || isTranscribing}
            onChange={(files) => {
              setTranscriptFiles(files)
              setJob(null)
              setDraft(null)
              if (files.length > 0) setTranscriptText('')
            }}
            hint="TXT, DOCX, PDF, VTT, or SRT · up to 20 MB each"
          />
          <p className="integration-state">
            {draft
              ? 'ForumNotes generated. Review decisions and verify flagged action item owners and deadlines.'
              : 'Use audio, a transcript, or both. Transcribe audio locally with Whisper, inspect and edit proceedings, and generate verifiable draft minutes.'}
          </p>
          {error && <div className="status-banner error" role="alert">{error}</div>}
          {statusMessage && (
            <div className="status-indicator">
              <div className="spinner" />
              <span>{statusMessage}</span>
            </div>
          )}

          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', marginTop: '4px' }}>
            {audioFiles.length > 0 && (
              <button
                type="button"
                className="button secondary"
                disabled={isTranscribing || isLoading}
                onClick={handleTranscribeAudio}
              >
                {isTranscribing ? 'Transcribing audio…' : 'Transcribe audio recording'}
              </button>
            )}
            <button
              type="button"
              className="button primary"
              disabled={(!audioFiles.length && !transcriptFiles.length && !transcriptText.trim()) || isRestoring || isLoading || isTranscribing || isSaving || isDownloading === 'current'}
              onClick={handleGenerate}
            >
              {isLoading ? 'Generating draft minutes…' : 'Generate draft minutes'}
            </button>
            {isLoading && <button type="button" className="button secondary" onClick={() => {
              generation.current?.abort(); generation.current = null; generationId.current++
              setIsLoading(false); setStatusMessage(null); setError(null)
            }}>Cancel analysis</button>}
          </div>

          <div className="draft-card" style={{ marginTop: '20px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
              <h3 style={{ margin: 0 }}>Meeting Transcript (Review & Edit)</h3>
              {transcriptText && (
                <span style={{ fontSize: '12px', color: 'var(--muted)' }}>
                  {transcriptText.split('\n').filter(Boolean).length} segments · {transcriptText.length} characters
                </span>
              )}
            </div>
            <p style={{ fontSize: '13px', color: 'var(--muted)', marginTop: 0, marginBottom: '8px' }}>
              Transcribed speech with segment timestamps [MM:SS] appears here. You can review, correct terms or speaker names, and generate or regenerate minutes from your edits.
            </p>
            <textarea
              aria-label="Meeting transcript"
              className="field"
              style={{ minHeight: '140px', fontFamily: 'monospace', fontSize: '13px', lineHeight: '1.5', width: '100%', boxSizing: 'border-box' }}
              value={transcriptText}
              onChange={(e) => setTranscriptText(e.target.value)}
              placeholder="Transcribed audio or extracted transcript text will appear here with segment timestamps [MM:SS]. You can also paste or type dialogue directly here..."
              disabled={isRestoring || isTranscribing || isLoading}
            />
            {transcriptText.trim() && (
              <div style={{ display: 'flex', gap: '8px', marginTop: '8px' }}>
                <button
                  type="button"
                  className="button primary"
                  disabled={isLoading || isTranscribing}
                  onClick={handleGenerate}
                >
                  {isLoading ? 'Regenerating minutes…' : 'Regenerate minutes from edited transcript'}
                </button>
              </div>
            )}
          </div>

          <section className="minutes-draft">
            <b>Reviewable minutes draft</b>
            {!draft && !isLoading && (
              <p>A generated draft will remain editable and will identify uncertain decisions, owners, and deadlines for review.</p>
            )}
            {draft && (
              <div className="draft-container">
                <ProcessingNotice value={job?.processing} />
                <div className="status-banner warning">
                  {job?.limitations?.[0] || 'Generated draft requires human review. Action owners and deadlines are included only when explicitly stated in source.'}
                </div>

                <div className="draft-card">
                  <h3>Draft Title & Summary</h3>
                  <input
                    className="field"
                    style={{ marginBottom: '12px', fontWeight: 600 }}
                    aria-label="Draft title"
                    value={draft.title}
                    onChange={(e) => setDraft({ ...draft, title: e.target.value })}
                  />
                  <textarea
                    className="field"
                    style={{ minHeight: '90px' }}
                    aria-label="Draft summary"
                    value={draft.summary}
                    onChange={(e) => setDraft({ ...draft, summary: e.target.value })}
                  />
                  <TranscriptEvidence sources={draft.summaryEvidence} />
                </div>

                <div className="draft-card">
                  <h3>Discussion Topics ({draft.discussions.length})</h3>
                  {draft.discussions.length === 0 ? (
                    <p style={{ color: 'var(--muted)', fontSize: '13px' }}>
                      No explicit discussion topics identified in the transcript.
                    </p>
                  ) : (
                    draft.discussions.map((d, i) => (
                      <div key={i} className="draft-item" style={{ marginBottom: '10px' }}>
                        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', marginBottom: '6px' }}>
                          <input
                            className="field"
                            style={{ fontWeight: 600, fontSize: '13px', marginBottom: 0, padding: '4px 8px', flex: 1 }}
                            aria-label={`Discussion topic ${i + 1}`}
                            value={d.topic}
                            onChange={(e) => {
                              const next = [...draft.discussions]
                              next[i] = { ...d, topic: e.target.value }
                              setDraft({ ...draft, discussions: next })
                            }}
                          />
                          {d.timestamp && <span className="citation-badge">{d.timestamp}</span>}
                        </div>
                        <div style={{ display: 'grid', gap: '4px', paddingLeft: '12px' }}>
                          {d.points.map((pt, j) => (
                            <textarea
                              key={j}
                              className="field"
                              style={{ minHeight: '36px', fontSize: '12px', margin: 0, padding: '4px 8px', color: 'var(--sub)' }}
                              aria-label={`Discussion ${i + 1}, point ${j + 1}`}
                              value={pt}
                              onChange={(e) => {
                                const next = [...draft.discussions]
                                const nextPts = [...d.points]
                                nextPts[j] = e.target.value
                                next[i] = { ...d, points: nextPts }
                                setDraft({ ...draft, discussions: next })
                              }}
                            />
                          ))}
                        </div>
                        <TranscriptEvidence sources={d.sourceEvidence} />
                      </div>
                    ))
                  )}
                </div>

                <div className="draft-card">
                  <h3>Formal Decisions ({draft.decisions.length})</h3>
                  {draft.decisions.length === 0 ? (
                    <p style={{ color: 'var(--muted)', fontSize: '13px' }}>
                      No formal resolutions or voting outcomes were explicitly finalized in the recorded segment.
                    </p>
                  ) : (
                    draft.decisions.map((dec, i) => (
                      <div key={i} className="draft-item" style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: '8px', alignItems: 'center' }}>
                        <input
                          className="field"
                          style={{ fontSize: '13px', padding: '6px 8px', marginBottom: 0 }}
                          aria-label={`Decision ${i + 1}`}
                          value={dec.decision}
                          onChange={(e) => {
                            const next = [...draft.decisions]
                            next[i] = { ...dec, decision: e.target.value }
                            setDraft({ ...draft, decisions: next })
                          }}
                        />
                        <select
                          style={{ fontSize: '12px', padding: '6px 8px', borderRadius: '4px', border: '1px solid var(--border)', background: 'var(--bg)' }}
                          aria-label={`Decision ${i + 1} status`}
                          value={dec.status}
                          onChange={(e) => {
                            const next = [...draft.decisions]
                            next[i] = { ...dec, status: e.target.value as 'agreed' | 'pending' }
                            setDraft({ ...draft, decisions: next })
                          }}
                        >
                          <option value="agreed">agreed</option>
                          <option value="pending">pending</option>
                        </select>
                        <TranscriptEvidence sources={dec.sourceEvidence} />
                      </div>
                    ))
                  )}
                </div>

                <div className="draft-card">
                  <h3>Action Items ({draft.actionItems.length})</h3>
                  {draft.actionItems.length === 0 ? (
                    <p style={{ color: 'var(--muted)', fontSize: '13px' }}>
                      No explicit action assignments or task commitments were identified in the source.
                    </p>
                  ) : (
                    draft.actionItems.map((act, i) => (
                      <div key={i} className="draft-item" style={{ display: 'grid', gap: '8px' }}>
                        <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                          <input
                            className="field"
                            style={{ flex: 1, fontSize: '13px', padding: '6px 8px', marginBottom: 0 }}
                            aria-label={`Action ${i + 1} task`}
                            value={act.task}
                            onChange={(e) => {
                              const next = [...draft.actionItems]
                              next[i] = { ...act, task: e.target.value }
                              setDraft({ ...draft, actionItems: next })
                            }}
                          />
                          {act.uncertain && <span className="draft-badge uncertain">Uncertain</span>}
                        </div>
                        <div className="two-up" style={{ marginBottom: 0 }}>
                          <input
                            style={{ fontSize: '12px', padding: '6px 8px' }}
                            placeholder="Owner (optional)"
                            aria-label={`Action ${i + 1} owner`}
                            value={act.owner || ''}
                            onChange={(e) => {
                              const next = [...draft.actionItems]
                              next[i] = { ...act, owner: e.target.value || null, uncertain: !e.target.value || !act.dueDate }
                              setDraft({ ...draft, actionItems: next })
                            }}
                          />
                          <input
                            style={{ fontSize: '12px', padding: '6px 8px' }}
                            placeholder="Due Date (optional)"
                            aria-label={`Action ${i + 1} due date`}
                            value={act.dueDate || ''}
                            onChange={(e) => {
                              const next = [...draft.actionItems]
                              next[i] = { ...act, dueDate: e.target.value || null, uncertain: !act.owner || !e.target.value }
                              setDraft({ ...draft, actionItems: next })
                            }}
                          />
                        </div>
                        <TranscriptEvidence sources={act.sourceEvidence} />
                      </div>
                    ))
                  )}
                </div>

                {draft.uncertainties.length > 0 && (
                  <div className="uncertainty-box">
                    <b style={{ display: 'block', marginBottom: '6px' }}>Identified Source Uncertainties</b>
                    <div style={{ display: 'grid', gap: '4px' }}>
                      {draft.uncertainties.map((u, i) => (
                        <input
                          key={i}
                          className="field"
                          style={{ fontSize: '12px', padding: '4px 8px', marginBottom: 0 }}
                          aria-label={`Uncertainty ${i + 1}`}
                          value={u}
                          onChange={(e) => {
                            const next = [...draft.uncertainties]
                            next[i] = e.target.value
                            setDraft({ ...draft, uncertainties: next })
                          }}
                        />
                      ))}
                    </div>
                  </div>
                )}

                <div style={{ marginTop: '16px', display: 'grid', gap: '8px' }}>
                  {saveMessage && (
                    <div className="status-banner success" role="status" style={{ margin: 0 }}>
                      ✓ {saveMessage}
                    </div>
                  )}
                  {saveError && (
                    <div className="status-banner error" role="alert" style={{ margin: 0 }}>
                      ⚠ {saveError}
                    </div>
                  )}
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '10px', flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        className="button primary"
                        disabled={isSaving || isDownloading === 'current'}
                        onClick={handleSaveDraft}
                      >
                        {isSaving ? 'Saving edits…' : 'Save draft edits'}
                      </button>
                      <button
                        type="button"
                        className="button secondary"
                        disabled={isSaving || isDownloading === 'current'}
                        onClick={handleDownloadCurrentDocx}
                      >
                        {isDownloading === 'current' ? 'Generating DOCX…' : '⬇ Download formatted DOCX'}
                      </button>
                    </div>
                    {savedDrafts.length > 0 && (
                      <button
                        type="button"
                        className="button secondary"
                        onClick={() => {
                          setActiveTab('saved')
                          refreshSavedDrafts()
                        }}
                        style={{ fontSize: '12px' }}
                      >
                        Browse all saved drafts ({savedDrafts.length}) →
                      </button>
                    )}
                  </div>
                </div>

              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}
