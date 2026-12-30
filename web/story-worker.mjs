import {parentPort,workerData} from 'node:worker_threads'
import {auditStories} from './story-audit.mjs'

try {
  parentPort.postMessage({ok:true,audit:auditStories(workerData)})
} catch {
  // Suppress diagnostics from parsers that can contain source fragments.
  parentPort.postMessage({ok:false})
}
