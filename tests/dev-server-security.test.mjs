import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { writeFile, unlink } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

test('development serving blocks private files through URL and filesystem routes', { timeout: 30_000 }, async () => {
  const root = dirname(dirname(fileURLToPath(import.meta.url)))
  const identity = randomUUID()
  const backendName = `.synora-dev-canary-${identity}.txt`
  const envName = `.env.synora-security-${identity}`
  const backendFile = join(root, 'backend', backendName)
  const envFile = join(root, envName)
  const canary = `SYNORA_PRIVATE_CANARY_${identity}`
  let server
  await writeFile(backendFile, canary)
  try {
    await writeFile(envFile, canary)
    server = await createServer({
      root,
      logLevel: 'silent',
      server: { host: '127.0.0.1', port: 0, strictPort: false, watch: null },
    })
    await server.listen()
    const address = server.httpServer.address()
    assert(address && typeof address === 'object')
    const origin = `http://127.0.0.1:${address.port}`
    const entry = await fetch(origin)
    assert.equal(entry.status, 200)
    assert.match(await entry.text(), /id="root"/)
    const paths = [
      `/backend/${backendName}`,
      `/@fs/${backendFile.replaceAll('\\', '/')}`,
      `/${envName}`,
    ]
    if (process.platform === 'win32') paths.push(`/BACKEND/${backendName}`)
    for (const path of paths) {
      const response = await fetch(origin + path)
      assert.equal(response.status, 403, path)
      assert.equal((await response.text()).includes(canary), false, path)
    }
  } finally {
    await server?.close()
    await Promise.all([unlink(backendFile), unlink(envFile).catch(error => {
      if (error.code !== 'ENOENT') throw error
    })])
  }
})
