import { useRef, useState } from 'react'
import {
  uploadFiles,
  createTranslationJob,
  getTranslationJob,
  updateTranslationSegment,
  downloadTranslatedDocument,
  type TranslationJob,
} from '../../api'
import { FileQueue, type LocalFile } from '../../components/FileQueue'

export function TranslateWorkspace() {
  const documentTypes = ['.pdf', '.docx', '.txt']
  const [translateFiles, setTranslateFiles] = useState<LocalFile[]>([])
  const [sourceLang, setSourceLang] = useState('English')
  const [targetLang, setTargetLang] = useState('Tamil')
  const [sourceText, setSourceText] = useState('')
  const [job, setJob] = useState<TranslationJob | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [isDownloading, setIsDownloading] = useState(false)
  const [pendingSaves, setPendingSaves] = useState(0)
  const [failedSaveCount, setFailedSaveCount] = useState(0)
  const failedSaves = useRef(new Set<string>())
  const saveQueue = useRef<Promise<void>>(Promise.resolve())
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const handleDownload = async () => {
    if (!job) return
    setIsDownloading(true)
    setError(null)
    try {
      await saveQueue.current
      if (failedSaves.current.size > 0) throw new Error('Save the affected segments before downloading.')
      const { blob, filename } = await downloadTranslatedDocument(job.id)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    } catch (err: any) {
      setError(`Download failed: ${err.message}`)
    } finally {
      setIsDownloading(false)
    }
  }

  const handleTranslate = async () => {
    if (!translateFiles.length && !sourceText.trim()) {
      setError('Please provide a document or paste source text to translate.')
      return
    }

    if (sourceLang.toLowerCase() === targetLang.toLowerCase()) {
      setError('Source and target languages cannot be identical. Please select distinct languages.')
      return
    }

    setError(null)
    setIsLoading(true)
    failedSaves.current.clear()
    setFailedSaveCount(0)
    setStatusMessage('Uploading and extracting source content...')

    try {
      let fileIds: string[] = []
      if (translateFiles.length) {
        const uploaded = await uploadFiles(translateFiles.map((f) => f.file), 'translate')
        fileIds = uploaded.map((u) => u.id)
      }

      setStatusMessage(`Submitting translation task...`)
      const res = await createTranslationJob({
        fileIds,
        sourceText: sourceText.trim() || undefined,
        sourceLanguage: sourceLang,
        targetLanguage: targetLang,
      })

      setStatusMessage(`Fetching translation draft...`)
      // Fetch and poll GET /api/translate/jobs/{job_id}
      let currentJob = await getTranslationJob(res.id)
      let attempts = 0
      while ((currentJob.status === 'queued' || currentJob.status === 'processing') && attempts < 30) {
        await new Promise((resolve) => setTimeout(resolve, 500))
        currentJob = await getTranslationJob(res.id)
        attempts++
      }

      if (currentJob.status === 'failed') {
        setError(currentJob.error || 'Translation job failed.')
        setJob(null)
      } else {
        setJob(currentJob)
      }
      setStatusMessage(null)
    } catch (err: any) {
      setError(err.message || 'An error occurred during translation.')
      setStatusMessage(null)
    } finally {
      setIsLoading(false)
    }
  }

  const handleSegmentEdit = (
    segmentId: string,
    newText: string,
    reviewFlag: 'unreviewed' | 'approved' | 'edited' | 'no_model'
  ) => {
    if (!job) return
    const jobId = job.id
    setPendingSaves((count) => count + 1)
    setJob((current) => current?.id === jobId ? {
      ...current,
      segments: current.segments.map((segment) => segment.id === segmentId
        ? { ...segment, reviewFlag } : segment),
    } : current)
    // Preserve request order, and never replace other unsaved segment edits
    // with the complete (possibly older) job returned by an autosave.
    saveQueue.current = saveQueue.current.then(async () => {
      await updateTranslationSegment(jobId, segmentId, newText, reviewFlag)
      failedSaves.current.delete(segmentId)
    }).catch((err: Error) => {
      failedSaves.current.add(segmentId)
      setError(`Failed to save edit: ${err.message}`)
    }).finally(() => {
      setFailedSaveCount(failedSaves.current.size)
      setPendingSaves((count) => count - 1)
    })
  }

  return (
    <div className="workspace-flow">
      <FileQueue
        title="Upload institutional document"
        accept={documentTypes}
        files={translateFiles}
        disabled={isLoading}
        onChange={(files) => {
          setTranslateFiles(files)
          setJob(null)
        }}
        hint="PDF, DOCX, or TXT · up to 20 MB each"
      />
      <div className="two-up">
        <label className="field">
          Source language
          <select value={sourceLang} disabled={isLoading} onChange={(e) => setSourceLang(e.target.value)}>
            <option>English</option>
            <option>Tamil</option>
            <option>Hindi</option>
            <option>Telugu</option>
            <option>Kannada</option>
            <option>Malayalam</option>
          </select>
        </label>
        <label className="field">
          Target language
          <select value={targetLang} disabled={isLoading} onChange={(e) => setTargetLang(e.target.value)}>
            <option>Tamil</option>
            <option>Hindi</option>
            <option>Telugu</option>
            <option>Kannada</option>
            <option>Malayalam</option>
            <option>Bengali</option>
            <option>Marathi</option>
            <option>English</option>
          </select>
        </label>
      </div>
      <label className="field">
        Optional source text
        <textarea
          value={sourceText}
          disabled={isLoading}
          onChange={(e) => setSourceText(e.target.value)}
          placeholder="Paste a short passage only when a document is not available…"
        />
      </label>
      <p className="integration-state">
        {job
          ? `Translation job completed (${job.segments.length} segment${job.segments.length > 1 ? 's' : ''}). All segments are editable drafts.`
          : 'Document extraction and translation are ready. The original file remains unchanged.'}
      </p>
      {error && <div className="status-banner error" role="alert">{error}</div>}
      {statusMessage && (
        <div className="status-indicator">
          <div className="spinner" />
          <span>{statusMessage}</span>
        </div>
      )}
      <button
        className="button primary"
        disabled={(!translateFiles.length && !sourceText.trim()) || isLoading || isDownloading || pendingSaves > 0}
        onClick={handleTranslate}
      >
        {isLoading ? 'Translating…' : 'Extract and translate'}
      </button>

      <section className="translation-review">
        <b>Translation review & editing</b>
        {!job && !isLoading && (
          <p>Original and translated content will appear here side by side after real extraction and translation are available.</p>
        )}
        {job && (
          <div>
            <div className="status-banner warning" style={{ margin: '12px 0' }}>
              {job.limitations?.[0] || 'Machine translation draft. Human review required before institutional publication.'}
            </div>
            <div className="segment-list">
              {job.segments.map((seg, segmentIndex) => {
                const isNoModel = seg.reviewFlag === 'no_model' || !seg.translated?.trim()
                const tagLabel = isNoModel
                  ? 'No translation model configured'
                  : seg.reviewFlag === 'approved'
                  ? '✓ Approved'
                  : seg.reviewFlag === 'edited'
                  ? '✎ Edited'
                  : 'Review required'

                const blockLabel = seg.blockType === 'heading'
                  ? `Heading ${seg.blockLevel || 1}`
                  : seg.blockType === 'bullet'
                  ? 'Bullet item'
                  : seg.blockType === 'table_cell'
                  ? `Table ${((seg.tableIndex ?? 0) + 1)} · Cell [R${((seg.rowIndex ?? 0) + 1)}, C${((seg.cellIndex ?? 0) + 1)}]`
                  : null

                return (
                  <div key={seg.id} className="segment-card">
                    <div className="segment-source">
                      <small style={{ display: 'block', marginBottom: '4px', color: 'var(--muted)' }}>
                        Source ({job.sourceLanguage})
                        {blockLabel && <span style={{ marginLeft: '6px', opacity: 0.85, fontWeight: 500 }}>· {blockLabel}</span>}
                      </small>
                      {seg.source}
                    </div>
                    <div className="segment-target">
                      <div className="segment-actions">
                        <small style={{ color: 'var(--muted)' }}>Draft ({job.targetLanguage})</small>
                        <button
                          type="button"
                          disabled={isDownloading}
                          className={`review-tag ${isNoModel ? 'no-model' : seg.reviewFlag}`}
                          title={isNoModel ? 'Translation model is not configured. Type draft manually.' : 'Click to toggle status'}
                          onClick={() => {
                            if (isNoModel) return
                            const nextFlag = seg.reviewFlag === 'approved' ? 'unreviewed' : 'approved'
                            handleSegmentEdit(seg.id, seg.translated, nextFlag)
                          }}
                        >
                          {tagLabel}
                        </button>
                      </div>
                      <textarea
                        className="segment-textarea"
                        disabled={isDownloading}
                        aria-label={`Translation segment ${segmentIndex + 1}, ${job.targetLanguage}`}
                        value={seg.translated}
                        placeholder={
                          isNoModel
                            ? 'No translation model is configured. Enter translation draft manually…'
                            : 'Enter or refine translation draft…'
                        }
                        onChange={(e) => {
                          const val = e.target.value
                          setJob({
                            ...job,
                            segments: job.segments.map((s) => s.id === seg.id ? { ...s, translated: val, reviewFlag: 'edited' } : s)
                          })
                        }}
                        onBlur={(e) => handleSegmentEdit(seg.id, e.target.value, 'edited')}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        )}
      </section>

      {job && job.status === 'completed' && job.segments.length > 0 && (
        <section className="download-section" style={{ marginTop: '24px', paddingTop: '16px', borderTop: '1px solid var(--border)' }}>
          <b>Download translated document</b>
          <p style={{ color: 'var(--sub)', fontSize: '13px', marginBottom: '12px' }}>
            The downloaded file will contain your latest edits. For PDF inputs, download produces a DOCX file (PDF visual layout cannot be reproduced from translated text).
          </p>
          {failedSaveCount > 0 && <p role="alert">Some edits could not be saved. Focus and leave each affected segment to retry before downloading.</p>}
          <button
            className="button secondary"
            disabled={isDownloading || failedSaveCount > 0}
            onClick={handleDownload}
          >
            {isDownloading ? 'Preparing download…' : '⬇ Download translated document'}
          </button>
        </section>
      )}
    </div>
  )
}
