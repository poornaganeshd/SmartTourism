import { useEffect, useRef, useState } from 'react'
import { getToken } from './api'

/**
 * Subscribes to the server's monitoring WebSocket and hands each event to
 * `onEvent`. Reconnects with backoff so a restarted API does not leave the
 * dashboard silently stale.
 */
export function useLiveFeed(onEvent) {
  const [status, setStatus] = useState('connecting')
  const handlerRef = useRef(onEvent)
  handlerRef.current = onEvent

  useEffect(() => {
    const token = getToken()
    if (!token) return undefined

    let socket
    let heartbeat
    let retryTimer
    let attempt = 0
    let closed = false

    const connect = () => {
      if (closed) return
      const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
      socket = new WebSocket(
        `${scheme}://${window.location.host}/api/ws?token=${encodeURIComponent(token)}`,
      )

      socket.onopen = () => {
        attempt = 0
        setStatus('live')
        heartbeat = setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) socket.send('ping')
        }, 25000)
      }

      socket.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data)
          if (payload.event !== 'pong') handlerRef.current?.(payload)
        } catch {
          /* ignore malformed frames */
        }
      }

      socket.onclose = () => {
        clearInterval(heartbeat)
        if (closed) return
        setStatus('reconnecting')
        attempt += 1
        retryTimer = setTimeout(connect, Math.min(1000 * 2 ** attempt, 15000))
      }

      socket.onerror = () => socket.close()
    }

    connect()

    return () => {
      closed = true
      clearInterval(heartbeat)
      clearTimeout(retryTimer)
      socket?.close()
    }
  }, [])

  return status
}
