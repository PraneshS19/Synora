import { useRef, useState } from 'react'
import {
  uploadFiles,
  scanShieldDocument,
  redactShieldJob,
  downloadShieldOutput,
  type ShieldJob,
  type ShieldFinding,
} from '../../api'
import { FileQueue, type LocalFile } from '../../components/FileQueue'
import { triggerBlobDownload } from '../../components/download'

const SHIELD_CATEGORY_OPTIONS: Array<{ id: string; label: string }> = [
  { id: 'AADHAAR', label: 'Aadhaar' },
  { id: 'PAN', label: 'PAN' },
  { id: 'INDIAN_MOBILE', label: 'Indian Mobile' },
  { id: 'EMAIL', label: 'Email' },
  { id: 'PASSPORT', label: 'Passport' },
  { id: 'BANK_ACCOUNT', label: 'Bank Account' },
  { id: 'IFSC', label: 'IFSC' },
  { id: 'CARD_NUMBER', label: 'Card Number' },
  { id: 'PERSON_NAME', label: 'Personal Name' },
  { id: 'ADDRESS', label: 'Address' },
  { id: 'DOB', label: 'Date of Birth' },
  { id: 'STUDENT_REG_NO', label: 'Student Reg No.' },
  { id: 'EMPLOYEE_ID', label: 'Employee ID' },
  { id: 'CUSTOM_PATTERN', label: 'Custom Rule' },
]

export function ShieldWorkspace() {
  const documentTypes = ['.pdf', '.docx', '.txt']
  const [shieldFiles, setShieldFiles] = useState<LocalFile[]>([])
  const [selectedCategories, setSelectedCategories] = useState<string[]>(
    SHIELD_CATEGORY_OPTIONS.map((c) => c.id)
  )
  const [customRuleName, setCustomRuleName] = useState('')
  const [customRuleRegex, setCustomRuleRegex] = useState('')
  const [job, setJob] = useState<ShieldJob | null>(null)
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [manualTermsText, setManualTermsText] = useState('')
  const [outputFormat, setOutputFormat] = useState<'auto' | 'txt'>('auto')
  const [categoryFilter, setCategoryFilter] = useState<string>('ALL')
  const [isScanning, setIsScanning] = useState(false)
  const [isRedacting, setIsRedacting] = useState(false)
  const [downloadingKind, setDownloadingKind] = useState<string | null>(null)
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const requestIdRef = useRef(0)

  const toggleCategory = (catId: string) => {
    setSelectedCategories((prev) =>
      prev.includes(catId) ? prev.filter((c) => c !== catId) : [...prev, catId]
    )
  }

  const handleScan = async () => {
    if (!shieldFiles.length) {
      setError('Please select a document (.pdf, .docx, or .txt) to inspect.')
      return
    }
    if (!selectedCategories.length) {
      setError('Select at least one sensitive information category to scan.')
      return
    }
    const reqId = ++requestIdRef.current
    setError(null)
    setIsScanning(true)
    setStatusMessage('Uploading document to private workspace...')

    try {
      const uploaded = await uploadFiles([shieldFiles[0].file], 'shield')
      if (reqId !== requestIdRef.current) return

      setStatusMessage('Running pattern validation and local NER inspection...')
      const customPatterns =
        customRuleName.trim() && customRuleRegex.trim()
          ? [{ name: customRuleName.trim(), pattern: customRuleRegex.trim(), riskLevel: 'medium' as const }]
          : []

      const scanned = await scanShieldDocument({
        fileId: uploaded[0].id,
        categories: selectedCategories,
        customPatterns,
      })
      if (reqId !== requestIdRef.current) return

      setJob(scanned)
      setSelectedIds(new Set(scanned.findings.filter((f) => f.selected).map((f) => f.id)))
      setCategoryFilter('ALL')
      setStatusMessage(null)
    } catch (err: any) {
      if (reqId !== requestIdRef.current) return
      setError(err.message || 'Document scan failed.')
      setStatusMessage(null)
    } finally {
      if (reqId === requestIdRef.current) {
        setIsScanning(false)
      }
    }
  }

  const handleRedact = async () => {
    if (!job) return
    const manualTerms = manualTermsText
      .split(/[\n,]+/)
      .map((s) => s.trim())
      .filter(Boolean)

    if (selectedIds.size === 0 && manualTerms.length === 0) {
      setError('Select at least one detected finding or enter a manual term to redact.')
      return
    }

    const reqId = ++requestIdRef.current
    setError(null)
    setIsRedacting(true)
    setStatusMessage('Applying permanent redaction and verifying exported output...')

    try {
      const res = await redactShieldJob(job.id, {
        selectedFindingIds: Array.from(selectedIds),
        manualTerms,
        outputFormat,
      })
      if (reqId !== requestIdRef.current) return
      setJob(res.job)
      setStatusMessage(null)
    } catch (err: any) {
      if (reqId !== requestIdRef.current) return
      setError(err.message || 'Redaction failed.')
      setStatusMessage(null)
    } finally {
      if (reqId === requestIdRef.current) {
        setIsRedacting(false)
      }
    }
  }

  const handleDownload = async (kind: 'redacted' | 'sanitized_txt' | 'report') => {
    if (!job) return
    setDownloadingKind(kind)
    setError(null)
    try {
      const { blob, filename } = await downloadShieldOutput(job.id, kind)
      triggerBlobDownload(blob, filename)
    } catch (err: any) {
      setError(`Download failed: ${err.message}`)
    } finally {
      setDownloadingKind(null)
    }
  }

  const handleReset = () => {
    requestIdRef.current++
    setShieldFiles([])
    setJob(null)
    setSelectedIds(new Set())
    setManualTermsText('')
    setError(null)
    setStatusMessage(null)
    setIsScanning(false)
    setIsRedacting(false)
  }

  const toggleFindingSelection = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const visibleFindings: ShieldFinding[] = (job?.findings || []).filter(
    (f) => categoryFilter === 'ALL' || f.category === categoryFilter
  )

  return (
    <div className="workspace-flow">
      <FileQueue
        title="Private document"
        accept={documentTypes}
        files={shieldFiles}
        onChange={(files) => {
          setShieldFiles(files)
          setJob(null)
          setSelectedIds(new Set())
          setError(null)
        }}
        multiple={false}
        hint="PDF, DOCX, or TXT · up to 20 MB · original file is never modified"
      />

      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
          <span style={{ fontSize: '13px', color: 'var(--sub)', fontWeight: 500 }}>
            Detection categories ({selectedCategories.length} selected)
          </span>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              type="button"
              className="filter-chip"
              onClick={() => setSelectedCategories(SHIELD_CATEGORY_OPTIONS.map((c) => c.id))}
            >
              Select all
            </button>
            <button
              type="button"
              className="filter-chip"
              onClick={() => setSelectedCategories([])}
            >
              Clear
            </button>
          </div>
        </div>
        <div className="category-grid">
          {SHIELD_CATEGORY_OPTIONS.map((cat) => {
            const checked = selectedCategories.includes(cat.id)
            return (
              <label key={cat.id} className={`cat-toggle ${checked ? 'checked' : ''}`}>
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggleCategory(cat.id)}
                />
                {cat.label}
              </label>
            )
          })}
        </div>
      </div>

      {selectedCategories.includes('CUSTOM_PATTERN') && (
        <div className="two-up" style={{ marginBottom: 0 }}>
          <label className="field" style={{ margin: 0 }}>
            Custom rule name (optional)
            <input
              value={customRuleName}
              onChange={(e) => setCustomRuleName(e.target.value)}
              placeholder="e.g. Institutional File Code"
            />
          </label>
          <label className="field" style={{ margin: 0 }}>
            Custom regex pattern (optional)
            <input
              value={customRuleRegex}
              onChange={(e) => setCustomRuleRegex(e.target.value)}
              placeholder="e.g. INST-\d{4}-[A-Z]{2}"
            />
          </label>
        </div>
      )}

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
          disabled={!shieldFiles.length || !selectedCategories.length || isScanning || isRedacting}
          onClick={handleScan}
        >
          {isScanning ? 'Scanning document…' : 'Inspect content'}
        </button>
        {(shieldFiles.length > 0 || job) && (
          <button
            type="button"
            className="button secondary"
            disabled={isScanning || isRedacting}
            onClick={handleReset}
          >
            Clear / Reset
          </button>
        )}
      </div>

      <section className="evidence-panel">
        <b>Sensitive information findings & redaction review</b>
        {!job && !isScanning && (
          <p>Upload a document and click "Inspect content" to detect sensitive identifiers locally with masked previews.</p>
        )}

        {job && (
          <div>
            <div className="stats-bar">
              <div className="stat-tile"><small>Total Findings</small><strong>{job.totalFindings}</strong></div>
              <div className="stat-tile"><small>Selected</small><strong>{selectedIds.size}</strong></div>
              <div className="stat-tile"><small>Local NER</small><strong style={{ fontSize: '13px' }}>{job.nerActive ? 'Active (spaCy)' : 'Pattern only'}</strong></div>
              <div className="stat-tile"><small>OCR Fallback</small><strong style={{ fontSize: '13px' }}>{job.ocrUsed ? job.ocrProvider : 'Not needed'}</strong></div>
            </div>

            {job.unsupportedStructures.length > 0 && (
              <div className="status-banner warning">
                <strong>Structural notice:</strong> {job.unsupportedStructures.join(' ')}
              </div>
            )}
            {job.limitations.length > 0 && (
              <div className="status-banner warning" style={{ opacity: 0.9 }}>
                {job.limitations[0]}
              </div>
            )}

            {job.findings.length === 0 ? (
              <div className="status-banner success" style={{ marginTop: '10px' }}>
                No sensitive identifiers matched the enabled categories in "{job.fileName}".
              </div>
            ) : (
              <>
                <div className="filter-row">
                  <div className="filter-chips">
                    <button
                      type="button"
                      className={`filter-chip ${categoryFilter === 'ALL' ? 'active' : ''}`}
                      onClick={() => setCategoryFilter('ALL')}
                    >
                      All ({job.findings.length})
                    </button>
                    {job.categorySummary.map((cs) => (
                      <button
                        key={cs.category}
                        type="button"
                        className={`filter-chip ${categoryFilter === cs.category ? 'active' : ''}`}
                        onClick={() => setCategoryFilter(cs.category)}
                      >
                        {cs.label} ({cs.count})
                      </button>
                    ))}
                  </div>
                  <div className="filter-chips">
                    <button
                      type="button"
                      className="filter-chip"
                      onClick={() => setSelectedIds(new Set(job.findings.map((f) => f.id)))}
                    >
                      Select all
                    </button>
                    <button
                      type="button"
                      className="filter-chip"
                      onClick={() => setSelectedIds(new Set(job.findings.filter((f) => f.riskLevel === 'high').map((f) => f.id)))}
                    >
                      High risk only
                    </button>
                    <button
                      type="button"
                      className="filter-chip"
                      onClick={() => setSelectedIds(new Set())}
                    >
                      Select none
                    </button>
                  </div>
                </div>

                <div className="diff-list">
                  {visibleFindings.map((f) => (
                    <div key={f.id} className="finding-card">
                      <div className="finding-head">
                        <div className="finding-left">
                          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}>
                            <input
                              type="checkbox"
                              checked={selectedIds.has(f.id)}
                              onChange={() => toggleFindingSelection(f.id)}
                            />
                            <strong style={{ fontSize: '13px' }}>{f.categoryLabel}</strong>
                          </label>
                          <span className={`risk-badge ${f.riskLevel}`}>{f.riskLevel}</span>
                          <span className="masked-value" title="Masked preview">{f.maskedPreview}</span>
                        </div>
                        <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', alignItems: 'center' }}>
                          <span className="citation-badge">{f.location}</span>
                          <span className="citation-badge">{f.validationStatus}</span>
                        </div>
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--sub)', paddingLeft: '22px' }}>
                        {f.contextSnippet}
                      </div>
                      {f.note && (
                        <div style={{ fontSize: '11px', color: 'var(--muted)', paddingLeft: '22px' }}>
                          {f.note}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </>
            )}

            <div style={{ marginTop: '16px', paddingTop: '14px', borderTop: '1px solid var(--line)', display: 'grid', gap: '12px' }}>
              <label className="field" style={{ margin: 0 }}>
                Manual redaction terms (optional — comma or newline separated exact phrases)
                <textarea
                  style={{ minHeight: '64px' }}
                  value={manualTermsText}
                  onChange={(e) => setManualTermsText(e.target.value)}
                  placeholder="Enter any additional exact names, file numbers, or phrases to redact…"
                />
              </label>

              <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', alignItems: 'center' }}>
                <label className="field" style={{ margin: 0, minWidth: '220px' }}>
                  Export format
                  <select value={outputFormat} onChange={(e) => setOutputFormat(e.target.value as 'auto' | 'txt')}>
                    <option value="auto">Original format ({job.fileExt.toUpperCase()}) + TXT fallback</option>
                    <option value="txt">Sanitized plain text (.TXT)</option>
                  </select>
                </label>

                <button
                  type="button"
                  className="button primary"
                  style={{ marginTop: '18px' }}
                  disabled={isRedacting || (selectedIds.size === 0 && !manualTermsText.trim())}
                  onClick={handleRedact}
                >
                  {isRedacting ? 'Redacting & verifying…' : 'Apply redaction & verify'}
                </button>
              </div>
            </div>

            {job.verification && (
              <div className={`verification-card ${job.verification.passed ? 'passed' : 'warn'}`}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
                  <strong style={{ fontSize: '14px' }}>
                    {job.verification.passed ? '✓ Redaction verification passed' : '⚠ Redaction verification reported warnings'}
                  </strong>
                  <span className="citation-badge">
                    Redacted: {job.verification.redactedCount} · Metadata cleared: {job.verification.metadataCleared ? 'Yes' : 'Partial'}
                  </span>
                </div>
                <p style={{ marginTop: '6px', color: 'var(--sub)', fontSize: '13px' }}>
                  {job.verification.summary}
                </p>
                <p style={{ marginTop: '6px', color: '#fde68a', fontSize: '12px' }}>
                  Note: Automated PII detection and redaction are not an absolute privacy guarantee (e.g., handwritten notes, low-contrast scans, or opaque binary objects). Visually inspect exported files before distribution.
                </p>
                {job.verification.warnings.length > 0 && (
                  <ul style={{ margin: '8px 0 0', paddingLeft: '18px', fontSize: '12px', color: '#fde68a' }}>
                    {job.verification.warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                )}

                <div style={{ marginTop: '14px', display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
                  {job.redactedAvailable && job.verification.passed && job.verification.outputFormat !== 'txt' && (
                    <button
                      type="button"
                      className="button secondary"
                      disabled={downloadingKind !== null}
                      onClick={() => handleDownload('redacted')}
                    >
                      {downloadingKind === 'redacted'
                        ? 'Preparing file…'
                        : `⬇ Download redacted ${job.verification.outputFormat.toUpperCase()}`}
                    </button>
                  )}
                  {job.sanitizedTxtAvailable && (
                    <button
                      type="button"
                      className={`button ${job.verification.passed ? 'secondary' : 'primary'}`}
                      disabled={downloadingKind !== null}
                      onClick={() => handleDownload('sanitized_txt')}
                    >
                      {downloadingKind === 'sanitized_txt' ? 'Preparing TXT…' : '⬇ Download redacted extracted text'}
                    </button>
                  )}
                  <button
                    type="button"
                    className="button secondary"
                    disabled={downloadingKind !== null}
                    onClick={() => handleDownload('report')}
                  >
                    {downloadingKind === 'report' ? 'Preparing JSON…' : '⬇ Download audit report (JSON)'}
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  )
}
