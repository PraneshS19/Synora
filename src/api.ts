export type ProcessingMode = 'standard' | 'enhanced'
export type SourceEvidence = { evidenceId: string; quote: string; timestamp?: string }
export type ProcessingInfo = {
  requestedMode: ProcessingMode
  actualMode: ProcessingMode
  provider: string
  model: string | null
  revision: string | null
  fallback: boolean
  fallbackReason: string | null
  warnings: string[]
}
export type LocalModel = {
  key: string
  id: string
  runtime: 'ollama' | 'openai_compatible'
  revision: string | null
  compatible: boolean
  verifiable: boolean
  capabilities: string[]
  reason: string | null
  loaded: boolean
}
export type ModelInventory = {
  models: LocalModel[]
  selectedKey: string | null
  ready: boolean
  busy: boolean
  message: string
}

export type UploadedFile = {
  id: string
  name: string
  mimeType: string
  size: number
  status: string
  module?: string
}

export type HealthResponse = {
  status: string
  version: string
  modules: string[]
  providers: Record<string, string>
  capabilities?: Record<string, boolean>
}

export type Collection = {
  id: string
  name: string
  status: 'uploading' | 'extracting' | 'indexing' | 'ready' | 'failed'
  fileCount: number
  chunkCount: number
  embeddingProvider?: string
  embeddingDim?: number
  error?: string
}

export type Citation = {
  fileId: string
  name: string
  page?: number
  section?: string
  excerpt: string
}

export type QuestionResponse = {
  answer: string
  citations: Citation[]
  evidenceFound: boolean
  providerUsed?: string
  processing?: ProcessingInfo
  conversationId?: string | null
  uncertainties?: string[]
}

export type DiffToken = {
  type: 'equal' | 'added' | 'removed'
  text: string
}

export type ChangeItem = {
  id: string
  changeType: 'unchanged' | 'added' | 'removed' | 'modified' | 'moved'
  originalText?: string | null
  revisedText?: string | null
  originalLocation?: string | null
  revisedLocation?: string | null
  blockType: string
  tokens: DiffToken[]
  similarity: number
}

export type ChangeSummary = {
  totalBlocksOriginal: number
  totalBlocksRevised: number
  unchangedCount: number
  addedCount: number
  removedCount: number
  modifiedCount: number
  movedCount: number
  wordsAdded: number
  wordsRemoved: number
  similarityPercent: number
}

export type ChangeJob = {
  id: string
  status: 'completed' | 'failed'
  originalFileId: string
  revisedFileId: string
  originalFileName: string
  revisedFileName: string
  ignoreWhitespace: boolean
  detectMoves: boolean
  summary?: ChangeSummary | null
  items: ChangeItem[]
  limitations: string[]
  error?: string
  createdAt?: string
}

export type CustomPatternRule = {
  name: string
  pattern: string
  riskLevel?: 'high' | 'medium' | 'low'
}

export type ShieldFinding = {
  id: string
  category: string
  categoryLabel: string
  maskedPreview: string
  contextSnippet: string
  location: string
  page?: number | null
  blockIndex: number
  startOffset: number
  endOffset: number
  detectionMethod: string
  validationStatus: string
  riskLevel: 'high' | 'medium' | 'low'
  selected: boolean
  note?: string | null
}

export type ShieldCategorySummary = {
  category: string
  label: string
  count: number
  highRiskCount: number
}

export type ShieldVerificationReport = {
  passed: boolean
  selectedCount: number
  redactedCount: number
  unmappedCount: number
  residualSelectedMatches: string[]
  residualPatternDetections: number
  metadataCleared: boolean
  outputFormat: string
  warnings: string[]
  summary: string
}

export type ShieldJob = {
  id: string
  status: 'scanned' | 'redacted' | 'failed'
  fileId: string
  fileName: string
  fileExt: string
  findings: ShieldFinding[]
  categorySummary: ShieldCategorySummary[]
  totalFindings: number
  nerActive: boolean
  nerProvider: string
  ocrUsed: boolean
  ocrProvider: string
  unsupportedStructures: string[]
  limitations: string[]
  redactionApplied: boolean
  redactedAvailable: boolean
  sanitizedTxtAvailable: boolean
  verification?: ShieldVerificationReport | null
  error?: string
  createdAt?: string
}

export type ShieldRedactResponse = {
  job: ShieldJob
  verification: ShieldVerificationReport
}

export type TranslationSegment = {
  id: string
  source: string
  translated: string
  reviewFlag: 'unreviewed' | 'approved' | 'edited' | 'no_model'
  confidence: number | null
  blockType?: string
  blockLevel?: number
  styleName?: string
  tableIndex?: number
  rowIndex?: number
  cellIndex?: number
  numRows?: number
  numCols?: number
  blockOrder?: number
}

export type TranslationJob = {
  id: string
  status: 'queued' | 'processing' | 'completed' | 'failed'
  sourceLanguage: string
  targetLanguage: string
  segments: TranslationSegment[]
  limitations: string[]
  error?: string
  providerUsed?: string
  sourceFileName?: string
  sourceFileExt?: string
}

export type DiscussionTopic = {
  topic: string
  points: string[]
  timestamp?: string
  sourceEvidence?: SourceEvidence[]
}

export type MeetingDecision = {
  decision: string
  status: 'agreed' | 'pending'
  evidence?: string
  sourceEvidence?: SourceEvidence[]
}

export type ActionItem = {
  task: string
  owner?: string | null
  dueDate?: string | null
  uncertain: boolean
  sourceEvidence?: SourceEvidence[]
}

export type MeetingDraft = {
  title: string
  summary: string
  discussions: DiscussionTopic[]
  decisions: MeetingDecision[]
  actionItems: ActionItem[]
  uncertainties: string[]
  summaryEvidence?: SourceEvidence[]
}

export type MeetingJob = {
  id: string
  status: 'queued' | 'processing' | 'completed' | 'failed'
  source: 'transcript' | 'audio' | 'hybrid'
  draft?: MeetingDraft
  transcript?: string
  audioFileName?: string
  createdAt?: string
  updatedAt?: string
  limitations: string[]
  error?: string
  providerUsed?: string
  processing?: ProcessingInfo
}

export type TranscribeAudioResponse = {
  transcript: string
  audioFileName: string
  providerUsed: string
}

const API_BASE = (import.meta.env.VITE_API_URL || '/api').replace(/\/$/, '')

async function safeFetch(url: string, options?: RequestInit): Promise<Response> {
  try {
    return await fetch(url, options)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new Error(
      `Unable to reach the backend API. Please ensure the FastAPI backend is running on http://127.0.0.1:8000 (open a separate PowerShell window and run 'python run.py' inside the backend directory).`
    )
  }
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message = `API request failed with status ${res.status}`
    try {
      const errData = await res.json()
      if (errData && errData.detail) {
        message = typeof errData.detail === 'string' ? errData.detail : JSON.stringify(errData.detail)
      }
    } catch {
      if (res.status === 502 || res.status === 503 || res.status === 504) {
        message = `Backend service is unreachable (502 Bad Gateway). Please verify that the FastAPI backend server is running at http://127.0.0.1:8000 (open a separate PowerShell window, run 'cd backend', then 'python run.py').`
      } else {
        message = res.statusText || message
      }
    }
    throw new Error(message)
  }
  return res.json()
}

async function downloadBlobFromEndpoint(url: string, fallbackFilename: string): Promise<{ blob: Blob; filename: string }> {
  const res = await safeFetch(url)
  if (!res.ok) {
    let message = `Download failed with status ${res.status}`
    try {
      const errData = await res.json()
      if (errData?.detail) message = typeof errData.detail === 'string' ? errData.detail : JSON.stringify(errData.detail)
    } catch {}
    throw new Error(message)
  }
  const blob = await res.blob()
  const contentDisposition = res.headers.get('Content-Disposition') || ''
  const match = contentDisposition.match(/filename="([^"]+)"/)
  const filename = match ? match[1] : fallbackFilename
  return { blob, filename }
}

export async function checkBackendHealth(): Promise<HealthResponse> {
  const res = await safeFetch(`${API_BASE}/health`)
  return handleResponse<HealthResponse>(res)
}

export async function uploadFiles(files: File[], moduleName: string): Promise<UploadedFile[]> {
  const formData = new FormData()
  formData.append('module', moduleName)
  for (const file of files) {
    formData.append('files', file)
  }

  const res = await safeFetch(`${API_BASE}/uploads`, {
    method: 'POST',
    body: formData,
  })
  const data = await handleResponse<{ files: UploadedFile[] }>(res)
  return data.files
}

// ==========================================
// Tool 1: ChangeLens API
// ==========================================

export async function compareDocuments(params: {
  originalFileId: string
  revisedFileId: string
  ignoreWhitespace?: boolean
  detectMoves?: boolean
}): Promise<ChangeJob> {
  const res = await safeFetch(`${API_BASE}/change/compare`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  return handleResponse<ChangeJob>(res)
}

export async function getChangeJob(jobId: string): Promise<ChangeJob> {
  const res = await safeFetch(`${API_BASE}/change/jobs/${jobId}`)
  return handleResponse<ChangeJob>(res)
}

export async function downloadChangeReport(
  jobId: string,
  format: 'docx' | 'json' | 'txt' = 'docx'
): Promise<{ blob: Blob; filename: string }> {
  return downloadBlobFromEndpoint(
    `${API_BASE}/change/jobs/${jobId}/download?format=${format}`,
    `changelens-report-${jobId}.${format}`
  )
}

export async function deleteChangeJob(jobId: string): Promise<void> {
  const res = await safeFetch(`${API_BASE}/change/jobs/${jobId}`, { method: 'DELETE' })
  await handleResponse(res)
}

// ==========================================
// Tool 2: Institutional RAG API
// ==========================================

export async function createCollection(name: string, fileIds: string[]): Promise<Collection> {
  const res = await safeFetch(`${API_BASE}/rag/collections`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, fileIds }),
  })
  return handleResponse<Collection>(res)
}

export async function askQuestion(collectionId: string, question: string,
  options: { processingMode?: ProcessingMode; conversationId?: string | null } = {},
  signal?: AbortSignal): Promise<QuestionResponse> {
  const res = await safeFetch(`${API_BASE}/rag/collections/${collectionId}/questions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, ...options }),
    signal,
  })
  return handleResponse<QuestionResponse>(res)
}

export async function listLocalModels(refresh = false, signal?: AbortSignal): Promise<ModelInventory> {
  return handleResponse<ModelInventory>(await safeFetch(`${API_BASE}/ai/models?refresh=${refresh}`, { signal }))
}

export async function selectLocalModel(key: string): Promise<ModelInventory> {
  return handleResponse<ModelInventory>(await safeFetch(`${API_BASE}/ai/model`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ key }),
  }))
}

export async function resetConversation(collectionId: string, conversationId: string): Promise<void> {
  await handleResponse(await safeFetch(`${API_BASE}/rag/collections/${collectionId}/conversations/${conversationId}`, { method: 'DELETE' }))
}

// ==========================================
// Tool 3: IndicShield API
// ==========================================

export async function scanShieldDocument(params: {
  fileId: string
  categories?: string[]
  customPatterns?: CustomPatternRule[]
}): Promise<ShieldJob> {
  const res = await safeFetch(`${API_BASE}/shield/scan`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  return handleResponse<ShieldJob>(res)
}

export async function getShieldJob(jobId: string): Promise<ShieldJob> {
  const res = await safeFetch(`${API_BASE}/shield/jobs/${jobId}`)
  return handleResponse<ShieldJob>(res)
}

export async function redactShieldJob(
  jobId: string,
  params: {
    selectedFindingIds: string[]
    manualTerms?: string[]
    outputFormat?: 'auto' | 'txt'
  }
): Promise<ShieldRedactResponse> {
  const res = await safeFetch(`${API_BASE}/shield/jobs/${jobId}/redact`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  return handleResponse<ShieldRedactResponse>(res)
}

export async function getShieldVerification(jobId: string): Promise<ShieldVerificationReport> {
  const res = await safeFetch(`${API_BASE}/shield/jobs/${jobId}/verification`)
  return handleResponse<ShieldVerificationReport>(res)
}

export async function downloadShieldOutput(
  jobId: string,
  kind: 'redacted' | 'sanitized_txt' | 'report' = 'redacted'
): Promise<{ blob: Blob; filename: string }> {
  const fallbackExt = kind === 'report' ? 'json' : kind === 'sanitized_txt' ? 'txt' : 'bin'
  return downloadBlobFromEndpoint(
    `${API_BASE}/shield/jobs/${jobId}/download?kind=${kind}`,
    `indicshield-${kind}-${jobId}.${fallbackExt}`
  )
}

export async function deleteShieldJob(jobId: string): Promise<void> {
  const res = await safeFetch(`${API_BASE}/shield/jobs/${jobId}`, { method: 'DELETE' })
  await handleResponse(res)
}

// ==========================================
// Tool 4: IndicTranslate API
// ==========================================

export async function createTranslationJob(params: {
  fileIds?: string[]
  sourceText?: string
  sourceLanguage: string
  targetLanguage: string
}): Promise<TranslationJob> {
  const res = await safeFetch(`${API_BASE}/translate/jobs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  return handleResponse<TranslationJob>(res)
}

export async function getTranslationJob(jobId: string): Promise<TranslationJob> {
  const res = await safeFetch(`${API_BASE}/translate/jobs/${jobId}`)
  return handleResponse<TranslationJob>(res)
}

export async function updateTranslationSegment(
  jobId: string,
  segmentId: string,
  translated: string,
  reviewFlag: string = 'edited'
): Promise<TranslationJob> {
  const res = await safeFetch(`${API_BASE}/translate/jobs/${jobId}/segments/${segmentId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ translated, reviewFlag }),
  })
  return handleResponse<TranslationJob>(res)
}

export async function downloadTranslatedDocument(jobId: string, format: string = 'auto'): Promise<{ blob: Blob; filename: string }> {
  return downloadBlobFromEndpoint(
    `${API_BASE}/translate/jobs/${jobId}/download?format=${format}`,
    `translation-${jobId}.txt`
  )
}

// ==========================================
// Tool 5: ForumNotes API
// ==========================================

export async function transcribeMeetingAudio(audioFileId: string): Promise<TranscribeAudioResponse> {
  const res = await safeFetch(`${API_BASE}/meetings/transcribe`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ audioFileId }),
  })
  return handleResponse<TranscribeAudioResponse>(res)
}

export async function createMeetingJob(params: {
  transcriptFileIds?: string[]
  audioFileIds?: string[]
  meetingTitle?: string
  rawTranscriptText?: string
  processingMode?: ProcessingMode
}, signal?: AbortSignal): Promise<MeetingJob> {
  const res = await safeFetch(`${API_BASE}/meetings/jobs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
    signal,
  })
  return handleResponse<MeetingJob>(res)
}

export async function getMeetingJob(jobId: string): Promise<MeetingJob> {
  const res = await safeFetch(`${API_BASE}/meetings/jobs/${jobId}`)
  return handleResponse<MeetingJob>(res)
}

export async function getLatestMeetingJob(): Promise<MeetingJob | null> {
  try {
    const res = await safeFetch(`${API_BASE}/meetings/jobs/latest`)
    if (res.status === 404) return null
    return handleResponse<MeetingJob>(res)
  } catch {
    return null
  }
}

export async function listMeetingJobs(): Promise<MeetingJob[]> {
  const res = await safeFetch(`${API_BASE}/meetings/jobs`)
  return handleResponse<MeetingJob[]>(res)
}

export async function downloadMeetingDocx(jobId: string): Promise<{ blob: Blob; filename: string }> {
  return downloadBlobFromEndpoint(
    `${API_BASE}/meetings/jobs/${jobId}/download`,
    `meeting-minutes-${jobId}.docx`
  )
}

export async function updateMeetingDraft(jobId: string, draft: MeetingDraft): Promise<MeetingJob> {
  const res = await safeFetch(`${API_BASE}/meetings/jobs/${jobId}/draft`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ draft }),
  })
  return handleResponse<MeetingJob>(res)
}
