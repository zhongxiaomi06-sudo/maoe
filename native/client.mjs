// DSH's Web client loads the ./client export as a classic combo script.
// Use its module loader and existing React runtime, with no separate build.
window.__ModuleLoader__.load({
  id: 'maoe-dsh',
  factory(require) {
    const { createElement: h, useEffect, useRef, useState } = require('react')
    const panel = 'maoe'
    const destination = '/maoe/#delivery'
    const handoff = 'maoe.handoff.v1'

    function Icon({ size = 16 }) {
      return h('svg', {
        viewBox: '0 0 24 24', width: size, height: size, fill: 'none',
        stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round',
        'aria-hidden': true,
      },
      h('path', { d: 'M5 16V8m2 0 4 5m2 0 4-5m2 0v8' }),
      h('circle', { cx: 5, cy: 6, r: 2 }),
      h('circle', { cx: 19, cy: 6, r: 2 }),
      h('circle', { cx: 12, cy: 15, r: 2 }),
      h('path', { d: 'M3 19h4m10 0h4' }))
    }

    function OpenDelivery({ open }) {
      const entered = useRef(false)
      useEffect(() => {
        if (entered.current) return
        entered.current = true
        open()
      }, [open])
      return h('a', { href: destination }, '打开 MAOE 自动交付')
    }

    function ReplyAction({ messageId, readReply }) {
      const [error, setError] = useState('')
      function transfer() {
        try {
          const reply = readReply(messageId)
          if (!reply) return setError('此回复没有可带入的正文')
          if (reply.length > 2400 && !window.confirm('这条回复超过目标长度限制。只带入开头 2,400 字供你修改吗？')) return
          const text = reply.slice(0, 2400).toWellFormed()
          window.sessionStorage.setItem(handoff, JSON.stringify({ text, at: Date.now() }))
          window.location.assign(destination)
        } catch {
          setError('无法带入，请复制正文并从侧栏打开 MAOE')
        }
      }
      return h('button', {
        type: 'button', onClick: transfer, title: '将这条回复带入 MAOE 草稿，确认前不调用模型',
        'aria-label': '带入 MAOE 自动交付',
        style: { display: 'inline-flex', alignItems: 'center', gap: 4, padding: '3px 6px',
          cursor: 'pointer', color: 'inherit', fontSize: 12, background: 'transparent', border: 0 },
      }, h(Icon, { size: 14 }), error ? h('span', { role: 'status' }, error) : 'MAOE')
    }

    return {
      inject: ['slots', 'layout', 'sessions', 'uiConversation'],
      apply(ctx) {
        ctx.slots.inject('main', () => ctx.slots.register({
          name: 'main', key: panel,
          inject: () => ({
            open() {
              // Back navigation should restore the conversation, not redirect again.
              ctx.layout.selectPanel(null)
              try { window.sessionStorage.removeItem(handoff) } catch {}
              window.location.assign(destination)
            },
          }),
        }, OpenDelivery))
        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
          name: 'sidebar.panellist', id: panel, order: 10, label: 'MAOE · 自动交付',
        }, Icon))
        const replies = 'conversation.chat.assistant-actions'
        ctx.slots.inject(replies, () => ctx.slots.register({
          name: replies, id: 'maoe-handoff', order: 20,
          inject: sessionId => ({
            // Read only on a user's click. Mirror DSH's Copy action: a settled
            // turn's visible text blocks, never reasoning, tool calls or history.
            readReply(messageId) {
              const binding = ctx.sessions.binding(sessionId)
              if (!binding || messageId == null) return ''
              const chat = ctx.uiConversation.binding(binding).target('chat').getSnapshot()
              const tail = chat?.nodes.values().find(node =>
                node.kind === 'turn-tail' && node.data.closing?.finalNode.messageId === messageId)
              return tail?.data.closing.blocks.filter(b => b.kind === 'text')
                .map(b => b.text).join('').trim() || ''
            },
          }),
        }, ReplyAction))
      },
    }
  },
});
