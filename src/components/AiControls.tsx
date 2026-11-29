import { useEffect, useRef, useState } from 'react'
import { listLocalModels, selectLocalModel, type ModelInventory, type ProcessingInfo, type ProcessingMode } from '../api'

export function AiControls({ mode, onChange, busy = false }: {
  mode: ProcessingMode; onChange: (mode: ProcessingMode) => void; busy?: boolean
}) {
  const [inventory, setInventory] = useState<ModelInventory | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const mounted = useRef(true)
  const sequence = useRef(0)

  useEffect(() => {
    mounted.current = true
    const controller = new AbortController()
    const request = ++sequence.current
    void listLocalModels(false, controller.signal).then((value) => {
      if (mounted.current && request === sequence.current) setInventory(value)
    }).catch((cause: unknown) => {
      if (mounted.current && request === sequence.current && !controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Model discovery failed.')
    })
    return () => { mounted.current = false; controller.abort() }
  }, [])

  const refresh = async (key?: string) => {
    const request = ++sequence.current
    setLoading(true)
    setError(null)
    try {
      const value = key ? await selectLocalModel(key) : await listLocalModels(true)
      if (mounted.current && request === sequence.current) setInventory(value)
    } catch (cause: unknown) {
      if (mounted.current && request === sequence.current) setError(cause instanceof Error ? cause.message : 'Model discovery failed.')
    } finally {
      if (mounted.current && request === sequence.current) setLoading(false)
    }
  }
  const selected = inventory?.models.find((model) => model.key === inventory.selectedKey)
  return <section aria-label="Local AI processing" className="ai-controls">
    <div className="two-up">
      <label className="field">Processing mode
        <select value={mode} disabled={busy || loading} onChange={(event) => onChange(event.target.value as ProcessingMode)}>
          <option value="standard">Standard · deterministic</option>
          <option value="enhanced">Enhanced · local AI</option>
        </select>
      </label>
      <label className="field">Local generative model
        <select value={inventory?.selectedKey || ''} disabled={busy || loading || inventory?.busy || !inventory?.models.some((model) => model.compatible || model.verifiable)}
          onChange={(event) => void refresh(event.target.value)}>
          <option value="" disabled>No compatible model selected</option>
          {inventory?.models.filter((model) => model.compatible || model.verifiable).map((model) =>
            <option value={model.key} key={model.key}>{model.id} · {model.runtime}{model.compatible ? '' : ' · verify on selection'}</option>)}
        </select>
      </label>
    </div>
    <div className="ai-status" role="status">
      <span>{selected ? `${selected.runtime} available · ${selected.id} · loaded by its runtime when requested.` : inventory?.message || 'Checking local runtimes…'}</span>
      <button className="button secondary" type="button" disabled={busy || loading} onClick={() => void refresh()}>
        {loading ? 'Checking…' : 'Refresh models'}
      </button>
    </div>
    {mode === 'enhanced' && !inventory?.ready && <p className="status-banner warning">Enhanced generation is unavailable. A request will explicitly fall back to Standard mode.</p>}
    {error && <p role="alert" className="status-banner error">{error}</p>}
  </section>
}

export function ProcessingNotice({ value }: { value?: ProcessingInfo }) {
  if (!value) return null
  return <div className={`status-banner ${value.fallback ? 'warning' : ''}`} role="status">
    <b>{value.actualMode === 'enhanced' ? `Enhanced · ${value.provider} · ${value.model}` : 'Standard · deterministic processing'}</b>
    {value.fallback && <p>Enhanced request fell back: {value.fallbackReason}</p>}
    {value.warnings.map((warning, index) => <p key={index}>{warning}</p>)}
  </div>
}
