import { useRef, useState } from 'react'

export type LocalFile = { id: string; file: File }
const formatBytes = (bytes: number) => bytes < 1024 * 1024 ? `${Math.ceil(bytes / 1024)} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`

export function FileQueue({ title, accept, files, onChange, multiple = true, maxMb = 20, hint, disabled = false }: { title: string; accept: string[]; files: LocalFile[]; onChange: (files: LocalFile[]) => void; multiple?: boolean; maxMb?: number; hint: string; disabled?: boolean }) {
  const input = useRef<HTMLInputElement>(null), [error, setError] = useState<string>(), [dragging, setDragging] = useState(false)
  const add = (list: FileList | null) => { if (!list) return; const incoming = Array.from(list), next: LocalFile[] = []; for (const file of incoming) { const extension = `.${file.name.split('.').pop()?.toLowerCase()}`; if (!accept.includes(extension)) { setError(`${file.name} is not a supported file type.`); continue } if (file.size > maxMb * 1024 * 1024) { setError(`${file.name} exceeds the ${maxMb} MB limit.`); continue } if (files.some((item) => item.file.name === file.name && item.file.size === file.size) || next.some((item) => item.file.name === file.name && item.file.size === file.size)) { setError(`${file.name} is already selected.`); continue } next.push({ id: `${file.name}-${file.size}-${file.lastModified}`, file }) } if (next.length) { setError(undefined); onChange(multiple ? [...files, ...next] : [next[0]]) } }
  return (
    <section className={`file-queue ${dragging ? 'is-dragging' : ''}`}>
      <input ref={input} className="visually-hidden" tabIndex={-1} aria-label={title} type="file"
        accept={accept.join(',')} multiple={multiple} disabled={disabled}
        onChange={(event) => { add(event.target.files); event.target.value = '' }} />
      <div className="queue-dropzone" role="button" tabIndex={disabled ? -1 : 0} aria-disabled={disabled}
        onClick={() => { if (!disabled) input.current?.click() }}
        onKeyDown={(event) => {
          if (!disabled && (event.key === 'Enter' || event.key === ' ')) {
            event.preventDefault()
            input.current?.click()
          }
        }}
        onDragOver={(event) => { event.preventDefault(); if (!disabled) setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => { event.preventDefault(); setDragging(false); if (!disabled) add(event.dataTransfer.files) }}>
        <b>{title}</b><span>{hint}</span><span className="queue-action">Choose files or drag them here</span>
      </div>
      {error && <p className="upload-error" role="alert">{error}</p>}
      {files.length ? (
        <ul className="file-list" aria-label={`${title} selected files`}>
          {files.map(({ id, file }) => (
            <li key={id}>
              <span><b>{file.name}</b><small>{file.type || file.name.split('.').pop()?.toUpperCase()} · {formatBytes(file.size)} · Selected locally</small></span>
              <button className="icon-button" type="button" disabled={disabled} aria-label={`Remove ${file.name}`}
                onClick={() => onChange(files.filter((item) => item.id !== id))}>×</button>
            </li>
          ))}
        </ul>
      ) : <p className="queue-empty">No files selected.</p>}
    </section>
  )
}
