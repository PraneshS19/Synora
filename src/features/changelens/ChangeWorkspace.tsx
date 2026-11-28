import { useRef, useState } from 'react'
import {
  uploadFiles,
  compareDocuments,
  downloadChangeReport,
  type ChangeJob,
  type ChangeItem,
} from '../../api'
import { FileQueue, type LocalFile } from '../../components/FileQueue'
import { triggerBlobDownload } from '../../components/download'

export function ChangeWorkspace() {
  const documentTypes = ['.pdf', '.docx', '.txt']
  const [earlierFiles, setEarlierFiles] = useState<LocalFile[]>([])
  const [revisedFiles, setRevisedFiles] = useState<LocalFile[]>([])
  const [ignoreWhitespace, setIgnoreWhitespace] = useState(true)
  const [detectMoves, setDetectMoves] = useState(true)
  const [job, setJob] = useState<ChangeJob | null>(null)
  const [filter, setFilter] = useState<'changes' | 'all' | 'added' | 'removed' | 'modified' | 'moved' | 'unchanged'>('changes')
  const [viewMode, setViewMode] = useState<'side-by-side' | 'unified'>('side-by-side')
  const [isLoading, setIsLoading] = useState(false)
  const [downloadingFmt, setDownloadingFmt] = useState<string | null>(null)
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const requestIdRef = useRef(0)

  const handleCompare = async () => {
    if (!earlierFiles.length || !revisedFiles.length) {
      setError('Please select both an earlier version and a revised version to compare.')
      return
    }
    const reqId = ++requestIdRef.current
    setError(null)
    setIsLoading(true)
    setStatusMessage('Uploading document versions to local storage...')

    try {
      const [origUp, revUp] = await Promise.all([
        uploadFiles([earlierFiles[0].file], 'change'),
        uploadFiles([revisedFiles[0].file], 'change'),
      ])
      if (reqId !== requestIdRef.current) return

      setStatusMessage('Extracting structure and computing paragraph & word-level differences...')
      const result = await compareDocuments({
        originalFileId: origUp[0].id,
        revisedFileId: revUp[0].id,
        ignoreWhitespace,
        detectMoves,
      })
      if (reqId !== requestIdRef.current) return

      setJob(result)
      setFilter('changes')
      setStatusMessage(null)
    } catch (err: any) {
      if (reqId !== requestIdRef.current) return
      setError(err.message || 'Document comparison failed.')
      setStatusMessage(null)
    } finally {
      if (reqId === requestIdRef.current) {
        setIsLoading(false)
      }
    }
  }

  const handleReset = () => {
    requestIdRef.current++
    setEarlierFiles([])
    setRevisedFiles([])
    setJob(null)
    setError(null)
    setStatusMessage(null)
    setIsLoading(false)
  }

  const handleDownload = async (format: 'docx' | 'json' | 'txt') => {
    if (!job) return
    setDownloadingFmt(format)
    setError(null)
    try {
      const { blob, filename } = await downloadChangeReport(job.id, format)
      triggerBlobDownload(blob, filename)
    } catch (err: any) {
      setError(`Report export failed: ${err.message}`)
    } finally {
      setDownloadingFmt(null)
    }
  }

  const filteredItems: ChangeItem[] = (job?.items || []).filter((item) => {
    if (filter === 'all') return true
    if (filter === 'changes') return item.changeType !== 'unchanged'
    return item.changeType === filter
  })

  return (
    <div className="workspace-flow">
      <div className="two-up">
        <FileQueue
          title="Earlier version"
          accept={documentTypes}
          files={earlierFiles}
          onChange={(files) => {
            setEarlierFiles(files)
            setJob(null)
            setError(null)
          }}
          multiple={false}
          hint="PDF, DOCX, or TXT · up to 20 MB"
        />
        <FileQueue
          title="Revised version"
          accept={documentTypes}
          files={revisedFiles}
          onChange={(files) => {
            setRevisedFiles(files)
            setJob(null)
            setError(null)
          }}
          multiple={false}
          hint="PDF, DOCX, or TXT · up to 20 MB"
        />
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '16px', alignItems: 'center' }}>
        <label className={`cat-toggle ${ignoreWhitespace ? 'checked' : ''}`}>
          <input
            type="checkbox"
            checked={ignoreWhitespace}
            onChange={(e) => setIgnoreWhitespace(e.target.checked)}
          />
          Normalize minor spacing differences
        </label>
        <label className={`cat-toggle ${detectMoves ? 'checked' : ''}`}>
          <input
            type="checkbox"
            checked={detectMoves}
            onChange={(e) => setDetectMoves(e.target.checked)}
          />
          Detect moved passages
        </label>
      </div>

      {error && <div className="status-banner error" role="alert">{error}</div>}
      {statusMessage && (
        <div className="status-indicator">
          <div className="spinner" />
          <span>{statusMessage}</span>
        </div>
      )}

      <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
        <button
          type="button"
          className="button primary"
          disabled={!earlierFiles.length || !revisedFiles.length || isLoading}
          onClick={handleCompare}
        >
          {isLoading ? 'Comparing versions…' : 'Compare versions'}
        </button>
        {(earlierFiles.length > 0 || revisedFiles.length > 0 || job) && (
          <button
            type="button"
            className="button secondary"
            disabled={isLoading}
            onClick={handleReset}
          >
            Clear / Reset
          </button>
        )}
      </div>

      <section className="evidence-panel">
        <b>Comparison summary & differences</b>
        {!job && !isLoading && (
          <p>Select two document versions (PDF, DOCX, or TXT) and run comparison to inspect structural and word-level changes.</p>
        )}
        {job && job.summary && (
          <div>
            {job.limitations?.length > 0 && (
              <div className="status-banner warning" style={{ marginTop: '10px' }}>
                {job.limitations[0]}
              </div>
            )}

            <div className="stats-bar">
              <div className="stat-tile"><small>Similarity</small><strong>{job.summary.similarityPercent}%</strong></div>
              <div className="stat-tile"><small>Added</small><strong style={{ color: '#86efac' }}>+{job.summary.addedCount}</strong></div>
              <div className="stat-tile"><small>Removed</small><strong style={{ color: '#fca5a5' }}>-{job.summary.removedCount}</strong></div>
              <div className="stat-tile"><small>Modified</small><strong style={{ color: '#fde68a' }}>{job.summary.modifiedCount}</strong></div>
              <div className="stat-tile"><small>Moved</small><strong style={{ color: '#93c5fd' }}>{job.summary.movedCount}</strong></div>
              <div className="stat-tile"><small>Word delta</small><strong>+{job.summary.wordsAdded} / -{job.summary.wordsRemoved}</strong></div>
            </div>

            <div className="filter-row">
              <div className="filter-chips" role="group" aria-label="Filter change categories">
                {([
                  ['changes', `Changed (${job.summary.addedCount + job.summary.removedCount + job.summary.modifiedCount + job.summary.movedCount})`],
                  ['all', `All (${job.items.length})`],
                  ['added', `Added (${job.summary.addedCount})`],
                  ['removed', `Removed (${job.summary.removedCount})`],
                  ['modified', `Modified (${job.summary.modifiedCount})`],
                  ['moved', `Moved (${job.summary.movedCount})`],
                  ['unchanged', `Unchanged (${job.summary.unchangedCount})`],
                ] as const).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    className={`filter-chip ${filter === key ? 'active' : ''}`}
                    onClick={() => setFilter(key)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <div className="filter-chips">
                <button
                  type="button"
                  className={`filter-chip ${viewMode === 'side-by-side' ? 'active' : ''}`}
                  onClick={() => setViewMode('side-by-side')}
                >
                  Side-by-side
                </button>
                <button
                  type="button"
                  className={`filter-chip ${viewMode === 'unified' ? 'active' : ''}`}
                  onClick={() => setViewMode('unified')}
                >
                  Inline unified
                </button>
              </div>
            </div>

            {filteredItems.length === 0 ? (
              <div className="status-banner success" style={{ marginTop: '12px' }}>
                {job.summary.addedCount + job.summary.removedCount + job.summary.modifiedCount + job.summary.movedCount === 0
                  ? 'No differences detected. Both documents contain identical normalized text.'
                  : 'No blocks match the selected change filter.'}
              </div>
            ) : (
              <div className="diff-list">
                {filteredItems.map((item) => (
                  <article key={item.id} className={`diff-card ${item.changeType}`}>
                    <div className="diff-card-head">
                      <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
                        <span className={`diff-tag ${item.changeType}`}>{item.changeType}</span>
                        <span className="citation-badge">{item.blockType}</span>
                      </div>
                      <span style={{ fontSize: '11px', color: 'var(--muted)' }}>
                        {item.originalLocation ? `Orig: ${item.originalLocation}` : 'Orig: —'}
                        {' · '}
                        {item.revisedLocation ? `Rev: ${item.revisedLocation}` : 'Rev: —'}
                      </span>
                    </div>

                    {viewMode === 'side-by-side' ? (
                      <div className="diff-columns">
                        <div className="diff-pane">
                          <small>Original ({job.originalFileName})</small>
                          {item.changeType === 'modified' && item.tokens.length ? (
                            item.tokens
                              .filter((t) => t.type !== 'added')
                              .map((t, idx) => (
                                <span key={idx} className={t.type === 'removed' ? 'tok-removed' : undefined}>
                                  {t.text}
                                </span>
                              ))
                          ) : (
                            item.originalText ?? <span style={{ color: 'var(--muted)' }}>— Not present —</span>
                          )}
                        </div>
                        <div className="diff-pane">
                          <small>Revised ({job.revisedFileName})</small>
                          {item.changeType === 'modified' && item.tokens.length ? (
                            item.tokens
                              .filter((t) => t.type !== 'removed')
                              .map((t, idx) => (
                                <span key={idx} className={t.type === 'added' ? 'tok-added' : undefined}>
                                  {t.text}
                                </span>
                              ))
                          ) : (
                            item.revisedText ?? <span style={{ color: 'var(--muted)' }}>— Removed in revision —</span>
                          )}
                        </div>
                      </div>
                    ) : (
                      <div className="diff-pane">
                        {item.changeType === 'modified' && item.tokens.length ? (
                          item.tokens.map((t, idx) => (
                            <span
                              key={idx}
                              className={t.type === 'added' ? 'tok-added' : t.type === 'removed' ? 'tok-removed' : undefined}
                            >
                              {t.text}
                            </span>
                          ))
                        ) : item.changeType === 'added' ? (
                          <span className="tok-added">{item.revisedText}</span>
                        ) : item.changeType === 'removed' ? (
                          <span className="tok-removed">{item.originalText}</span>
                        ) : (
                          <span>{item.revisedText || item.originalText}</span>
                        )}
                      </div>
                    )}
                  </article>
                ))}
              </div>
            )}

            <div style={{ marginTop: '18px', paddingTop: '14px', borderTop: '1px solid var(--line)', display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="button secondary"
                disabled={downloadingFmt !== null}
                onClick={() => handleDownload('docx')}
              >
                {downloadingFmt === 'docx' ? 'Preparing DOCX…' : '⬇ Download DOCX report'}
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={downloadingFmt !== null}
                onClick={() => handleDownload('json')}
              >
                {downloadingFmt === 'json' ? 'Preparing JSON…' : '⬇ Download JSON'}
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={downloadingFmt !== null}
                onClick={() => handleDownload('txt')}
              >
                {downloadingFmt === 'txt' ? 'Preparing TXT…' : '⬇ Download TXT'}
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
