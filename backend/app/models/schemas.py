from typing import Optional
from pydantic import BaseModel, Field
from typing import Literal
from app.models.ai import ProcessingInfo

# ==========================================
# Shared Health & Upload Schemas
# ==========================================

class HealthResponse(BaseModel):
    status: str = "ok"
    version: str = "2.0.0"
    modules: list[str] = ["change", "rag", "shield", "translate", "meeting"]
    providers: dict[str, str]
    capabilities: dict[str, bool] = {}
    readiness: dict[str, str] = Field(default_factory=dict)

class UploadedFileResponse(BaseModel):
    id: str
    name: str
    mimeType: str
    size: int
    status: str = "ready"
    module: Optional[str] = None

class UploadResponse(BaseModel):
    files: list[UploadedFileResponse]


# ==========================================
# Tool 2: Institutional RAG Schemas
# ==========================================

class CreateCollectionRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    fileIds: list[str] = Field(..., min_length=1)

class CollectionResponse(BaseModel):
    id: str
    name: str
    status: str # "uploading" | "extracting" | "indexing" | "ready" | "failed"
    fileCount: int = 0
    chunkCount: int = 0
    embeddingProvider: Optional[str] = None
    embeddingDim: Optional[int] = None
    error: Optional[str] = None

class QuestionRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    processingMode: Literal["standard", "enhanced"] = "standard"
    conversationId: str | None = Field(default=None, max_length=64)
    retrievalMode: Literal["hybrid", "dense"] = "hybrid"

class Citation(BaseModel):
    fileId: str
    name: str
    page: Optional[int] = None
    section: Optional[str] = None
    excerpt: str
    evidenceId: str | None = None

class QuestionResponse(BaseModel):
    answer: str
    citations: list[Citation] = []
    evidenceFound: bool = True
    providerUsed: Optional[str] = None
    processing: ProcessingInfo = Field(default_factory=ProcessingInfo)
    conversationId: str | None = None
    uncertainties: list[str] = Field(default_factory=list)


# ==========================================
# Tool 4: IndicTranslate Schemas
# ==========================================

class CreateTranslationJobRequest(BaseModel):
    fileIds: list[str] = []
    sourceText: Optional[str] = None
    sourceLanguage: str
    targetLanguage: str

class TranslationSegment(BaseModel):
    id: str
    source: str
    translated: str
    reviewFlag: str = "unreviewed" # "unreviewed" | "approved" | "edited" | "no_model"
    confidence: Optional[float] = None
    blockType: Optional[str] = None
    blockLevel: Optional[int] = None
    styleName: Optional[str] = None
    tableIndex: Optional[int] = None
    rowIndex: Optional[int] = None
    cellIndex: Optional[int] = None
    numRows: Optional[int] = None
    numCols: Optional[int] = None
    blockOrder: Optional[int] = None

class TranslationJobResponse(BaseModel):
    id: str
    status: str # "queued" | "processing" | "completed" | "failed"
    sourceLanguage: str
    targetLanguage: str
    segments: list[TranslationSegment] = []
    limitations: list[str] = [
        "Machine translation draft. Human review required before institutional publication."
    ]
    error: Optional[str] = None
    providerUsed: Optional[str] = None
    sourceFileName: Optional[str] = None
    sourceFileExt: Optional[str] = None

class UpdateSegmentRequest(BaseModel):
    translated: str
    reviewFlag: str = "edited"


# ==========================================
# Tool 5: Meeting Minutes Schemas
# ==========================================

class TranscribeAudioRequest(BaseModel):
    audioFileId: str

class TranscribeAudioResponse(BaseModel):
    transcript: str
    audioFileName: str
    providerUsed: str

class CreateMeetingJobRequest(BaseModel):
    transcriptFileIds: list[str] = []
    audioFileIds: list[str] = []
    meetingTitle: Optional[str] = None
    rawTranscriptText: Optional[str] = None
    processingMode: Literal["standard", "enhanced"] = "standard"

class DiscussionTopic(BaseModel):
    topic: str
    points: list[str] = []
    timestamp: Optional[str] = None
    sourceEvidence: list[dict[str, str]] = Field(default_factory=list)

class MeetingDecision(BaseModel):
    decision: str
    status: str = "agreed" # "agreed" | "pending"
    evidence: Optional[str] = None
    sourceEvidence: list[dict[str, str]] = Field(default_factory=list)

class ActionItem(BaseModel):
    task: str
    owner: Optional[str] = None
    dueDate: Optional[str] = None
    uncertain: bool = False
    sourceEvidence: list[dict[str, str]] = Field(default_factory=list)

class MeetingDraft(BaseModel):
    title: str = "Meeting Record · Draft"
    summary: str
    discussions: list[DiscussionTopic] = []
    decisions: list[MeetingDecision] = []
    actionItems: list[ActionItem] = []
    uncertainties: list[str] = []
    summaryEvidence: list[dict[str, str]] = Field(default_factory=list)

class MeetingJobResponse(BaseModel):
    id: str
    status: str # "queued" | "processing" | "completed" | "failed"
    source: str = "transcript" # "transcript" | "audio" | "hybrid"
    draft: Optional[MeetingDraft] = None
    transcript: Optional[str] = None
    audioFileName: Optional[str] = None
    createdAt: Optional[str] = None
    updatedAt: Optional[str] = None
    limitations: list[str] = [
        "Generated draft requires human review. Action owners and deadlines are included only when explicitly stated in source."
    ]
    error: Optional[str] = None
    providerUsed: Optional[str] = None
    processing: ProcessingInfo = Field(default_factory=ProcessingInfo)

class UpdateMeetingDraftRequest(BaseModel):
    draft: MeetingDraft


# ==========================================
# Tool 1: ChangeLens Schemas
# ==========================================

class ChangeCompareRequest(BaseModel):
    originalFileId: str
    revisedFileId: str
    ignoreWhitespace: bool = True
    detectMoves: bool = True

class DiffToken(BaseModel):
    type: str  # "equal" | "added" | "removed"
    text: str

class ChangeItem(BaseModel):
    id: str
    changeType: str  # "unchanged" | "added" | "removed" | "modified" | "moved"
    originalText: Optional[str] = None
    revisedText: Optional[str] = None
    originalLocation: Optional[str] = None
    revisedLocation: Optional[str] = None
    blockType: str = "paragraph"
    tokens: list[DiffToken] = []
    similarity: float = 1.0

class ChangeSummary(BaseModel):
    totalBlocksOriginal: int
    totalBlocksRevised: int
    unchangedCount: int
    addedCount: int
    removedCount: int
    modifiedCount: int
    movedCount: int
    wordsAdded: int
    wordsRemoved: int
    similarityPercent: float

class ChangeJobResponse(BaseModel):
    id: str
    status: str  # "completed" | "failed"
    originalFileId: str
    revisedFileId: str
    originalFileName: str
    revisedFileName: str
    ignoreWhitespace: bool = True
    detectMoves: bool = True
    summary: Optional[ChangeSummary] = None
    items: list[ChangeItem] = []
    limitations: list[str] = []
    error: Optional[str] = None
    createdAt: Optional[str] = None


# ==========================================
# Tool 3: IndicShield Schemas
# ==========================================

class CustomPatternRule(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    pattern: str = Field(..., min_length=1, max_length=300)
    riskLevel: str = "medium"

class ShieldScanRequest(BaseModel):
    fileId: str
    categories: Optional[list[str]] = None
    customPatterns: list[CustomPatternRule] = []

class ShieldFinding(BaseModel):
    id: str
    category: str
    categoryLabel: str
    maskedPreview: str
    contextSnippet: str
    location: str
    page: Optional[int] = None
    blockIndex: int = 0
    startOffset: int
    endOffset: int
    detectionMethod: str
    validationStatus: str
    riskLevel: str
    selected: bool = True
    note: Optional[str] = None

class ShieldCategorySummary(BaseModel):
    category: str
    label: str
    count: int
    highRiskCount: int

class ShieldVerificationReport(BaseModel):
    passed: bool
    selectedCount: int
    redactedCount: int
    unmappedCount: int = 0
    residualSelectedMatches: list[str] = []
    residualPatternDetections: int = 0
    metadataCleared: bool = False
    outputFormat: str
    warnings: list[str] = []
    summary: str

class ShieldJobResponse(BaseModel):
    id: str
    status: str  # "scanned" | "redacted" | "failed"
    fileId: str
    fileName: str
    fileExt: str
    findings: list[ShieldFinding] = []
    categorySummary: list[ShieldCategorySummary] = []
    totalFindings: int = 0
    nerActive: bool = False
    nerProvider: str = "none"
    ocrUsed: bool = False
    ocrProvider: str = "none"
    unsupportedStructures: list[str] = []
    limitations: list[str] = []
    redactionApplied: bool = False
    redactedAvailable: bool = False
    sanitizedTxtAvailable: bool = False
    verification: Optional[ShieldVerificationReport] = None
    error: Optional[str] = None
    createdAt: Optional[str] = None

class ShieldRedactRequest(BaseModel):
    selectedFindingIds: list[str] = []
    manualTerms: list[str] = []
    outputFormat: str = "auto"  # "auto" | "txt"

class ShieldRedactResponse(BaseModel):
    job: ShieldJobResponse
    verification: ShieldVerificationReport
