import { useEffect, useRef, useState } from 'react'
import {
  uploadFiles,
  createCollection,
  askQuestion,
  resetConversation,
  type ProcessingMode,
  type Collection,
  type QuestionResponse,
} from '../../api'
import { FileQueue, type LocalFile } from '../../components/FileQueue'
import { AiControls, ProcessingNotice } from '../../components/AiControls'

export function RagWorkspace() {
  const documentTypes = ['.pdf', '.docx', '.txt']
  const [ragFiles, setRagFiles] = useState<LocalFile[]>([])
  const [collectionName, setCollectionName] = useState('Institutional Policy Collection')
  const [question, setQuestion] = useState('')
  const [collection, setCollection] = useState<Collection | null>(null)
  const [result, setResult] = useState<QuestionResponse | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [mode, setMode] = useState<ProcessingMode>('standard')
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [history, setHistory] = useState<Array<{ question: string; response: QuestionResponse }>>([])
  const requestId = useRef(0)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => { requestId.current++; controller.current?.abort() }, [])

  const handleAsk = async (reindex = false) => {
    if (controller.current) return
    if (!ragFiles.length) {
      setError('Please add at least one document to the collection.')
      return
    }
    if (!question.trim()) {
      setError('Please enter a question to ask the collection.')
      return
    }

    setError(null)
    setIsLoading(true)
    const currentRequest = ++requestId.current
    const active = new AbortController()
    controller.current = active

    try {
      let currentCollection = reindex ? null : collection
      if (!currentCollection) {
        setStatusMessage('Uploading documents to secure local storage...')
        const uploaded = await uploadFiles(ragFiles.map((f) => f.file), 'rag')
        if (active.signal.aborted) return

        setStatusMessage('Extracting text and indexing vector embeddings...')
        const fileIds = uploaded.map((u) => u.id)
        currentCollection = await createCollection(collectionName || 'Default Collection', fileIds)
        if (active.signal.aborted) return
        setCollection(currentCollection)
        setConversationId(null)
        setHistory([])
      }

      setStatusMessage('Retrieving evidence and formulating answer...')
      const response = await askQuestion(currentCollection.id, question, {
        processingMode: mode, conversationId: reindex ? null : conversationId,
      }, active.signal)
      if (currentRequest !== requestId.current) return
      setResult(response)
      setConversationId(response.conversationId || null)
      setHistory((previous) => [...(reindex ? [] : previous), { question, response }].slice(-6))
      setStatusMessage(null)
    } catch (err: unknown) {
      if (active.signal.aborted || currentRequest !== requestId.current) return
      setError(err instanceof Error ? err.message : 'An unexpected error occurred during RAG processing.')
      setStatusMessage(null)
    } finally {
      if (currentRequest === requestId.current) {
        controller.current = null
        setIsLoading(false)
      }
    }
  }

  return (
    <div className="workspace-flow">
      <AiControls mode={mode} onChange={(value) => {
        setMode(value); setConversationId(null); setHistory([]); setResult(null)
      }} busy={isLoading} />
      <label className="field">
        Collection name
        <input
          value={collectionName}
          disabled={isLoading}
          onChange={(e) => {
            setCollectionName(e.target.value)
            setCollection(null)
            setResult(null)
            setConversationId(null)
            setHistory([])
          }}
          placeholder="e.g. Admissions policies"
        />
      </label>
      <FileQueue
        title="Add documents to start a collection"
        accept={documentTypes}
        files={ragFiles}
        disabled={isLoading}
        onChange={(files) => {
          setRagFiles(files)
          setCollection(null)
          setResult(null)
          setConversationId(null)
          setHistory([])
        }}
        hint="PDF, DOCX, or TXT · up to 20 MB each"
      />
      <p className="integration-state">
        {collection
          ? `Indexed collection '${collection.name}' (${collection.chunkCount} passages, provider: ${collection.embeddingProvider || 'local'}${collection.embeddingDim ? `, ${collection.embeddingDim}-dim` : ''}).`
          : ragFiles.length
          ? `${ragFiles.length} document(s) queued. Clicking 'Ask collection' will upload and index them in the private vector store.`
          : 'Select documents before a collection can be indexed.'}
      </p>
      <label className="field">
        Question
        <textarea
          value={question}
          disabled={isLoading}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask a question grounded in your collection…"
        />
      </label>
      {error && (
        <div className="status-banner error" role="alert">
          {error}
          {error.includes('mismatch') && (
            <div style={{ marginTop: '8px' }}>
              <button
                type="button"
                className="button secondary"
                style={{ fontSize: '12px', padding: '4px 10px' }}
                onClick={() => void handleAsk(true)}
              >
                Re-index collection with active provider
              </button>
            </div>
          )}
        </div>
      )}
      {statusMessage && (
        <div className="status-indicator" role="status">
          {isLoading && <div className="spinner" />}
          <span>{statusMessage}</span>
        </div>
      )}
      <button
        className="button primary"
        disabled={!ragFiles.length || !question.trim() || isLoading}
        onClick={() => void handleAsk()}
      >
        {isLoading ? 'Processing…' : 'Ask collection'}
      </button>
      {isLoading && <button type="button" className="button secondary" onClick={() => {
        controller.current?.abort(); controller.current = null; requestId.current++
        setIsLoading(false); setStatusMessage('Request cancelled.'); setError(null)
      }}>Cancel request</button>}
      {conversationId && collection && <button type="button" className="button secondary" disabled={isLoading}
        onClick={() => {
            const currentRequest = ++requestId.current
            setIsLoading(true)
          void resetConversation(collection.id, conversationId).then(() => {
              if (currentRequest !== requestId.current) return
            setConversationId(null); setHistory([]); setResult(null)
            }).catch((cause: unknown) => {
              if (currentRequest === requestId.current) setError(cause instanceof Error ? cause.message : 'Conversation reset failed.')
            }).finally(() => {
              if (currentRequest === requestId.current) setIsLoading(false)
            })
        }}>Reset conversation</button>}

      {history.length > 1 && <details><summary>Previous conversation turns ({history.length - 1})</summary>
        {history.slice(0, -1).map((turn, index) => <section key={index}>
          <b>{turn.question}</b><p>{turn.response.answer}</p><ProcessingNotice value={turn.response.processing} />
        </section>)}
      </details>}

      <section className="evidence-panel">
        <b>Grounded answer & evidence</b>
        {!result && !isLoading && (
          <p>No answer is available until the selected documents have been securely indexed and retrieved.</p>
        )}
        {result && (
          <div>
            <ProcessingNotice value={result.processing} />
            {result.uncertainties?.map((value, index) => <p key={index}>{value}</p>)}
            <div className="answer-box">
              {result.answer}
            </div>
            {result.evidenceFound && result.citations.length > 0 && (
              <div style={{ marginTop: '16px' }}>
                <b style={{ fontSize: '12px', textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--sub)' }}>
                  Inspectable Evidence ({result.citations.length} citation{result.citations.length > 1 ? 's' : ''})
                </b>
                <ul className="citations-list">
                  {result.citations.map((c, i) => (
                    <li key={i} className="citation-card">
                      <div className="citation-header">
                        <span style={{ fontWeight: 600 }}>{i + 1}. {c.name}</span>
                        <span className="citation-badge">
                          {c.page ? `Page ${c.page}` : c.section || 'General'}
                        </span>
                      </div>
                      <div className="citation-excerpt">"{c.excerpt}"</div>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {!result.evidenceFound && (
              <div className="status-banner warning" style={{ marginTop: '14px' }}>
                No citations available. The system identified insufficient evidence in the collection and declined to fabricate an answer.
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  )
}
