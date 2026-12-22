// Usage: preview < spec.json | run SHA256 < spec.json | status SHA256 | stop SHA256
const [action,approval,...extra] = process.argv.slice(2)
const stop = new AbortController()
process.on('SIGINT',() => stop.abort())
process.on('SIGTERM',() => stop.abort())
// delegate already persists receipts. Keep stdout strictly one JSON document.
console.log = () => {}
try {
  if (extra.length || !['preview','run','status','stop'].includes(action) ||
      (action === 'preview' ? approval !== undefined : !approval)) throw Error()
  let input
  if (['preview','run'].includes(action)) {
    let raw = ''
    for await (const chunk of process.stdin.setEncoding('utf8')) {
      raw += chunk
      if (Buffer.byteLength(raw) > 32768) throw Error()
    }
    input = JSON.parse(raw)
  }
  const {taskOrder} = await import('../web/task-order.mjs')
  const result = await taskOrder({action,input,approval,signal:stop.signal})
  process.stdout.write(JSON.stringify(result)+'\n')
  if (action === 'run' && result.status !== 'needs_review') process.exitCode = 1
} catch (e) {
  const code = /^[A-Z_]{2,40}$/.test(e?.code) ? e.code : 'INPUT'
  process.stdout.write(JSON.stringify({status:'error',code})+'\n')
  process.exitCode = 1
}
